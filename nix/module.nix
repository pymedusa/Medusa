{ config, lib, pkgs, ... }:
let
  cfg = config.services.medusa;
  medusaPackage = pkgs.callPackage ./package.nix { };
  scalar = with lib.types; oneOf [ str bool int float ];
  secretRef = lib.types.submodule {
    options._secret = lib.mkOption {
      type = lib.types.str;
      description = "Absolute path to a runtime secret file, such as a sops-nix secret path.";
    };
  };
  value = lib.types.oneOf [ scalar (lib.types.listOf (lib.types.oneOf [ scalar secretRef ])) (lib.types.attrsOf value) ];
  collectSecrets = value:
    if builtins.isAttrs value then
      if value ? _secret then
        if builtins.attrNames value == [ "_secret" ] && builtins.isString value._secret && lib.hasPrefix "/" value._secret
        then [ value._secret ]
        else throw "Medusa secret references must contain only _secret with an absolute string path."
      else lib.concatMap collectSecrets (builtins.attrValues value)
    else if builtins.isList value then lib.concatMap collectSecrets value
    else [ ];
  secretPaths = lib.unique (collectSecrets cfg.settings);
  settingsFile = pkgs.writeText "medusa-settings.json" (builtins.toJSON cfg.settings);
  configure = pkgs.writeShellScript "medusa-configure" ''
    export PYTHONPATH=${medusaPackage}/share/medusa
    exec ${pkgs.python311}/bin/python ${./config.py} \
      ${lib.escapeShellArg "${cfg.dataDir}/config.ini"} ${settingsFile} \
      ${lib.optionalString (cfg.secretsFile != null) ''"$CREDENTIALS_DIRECTORY/settings"''}
  '';
in {
  options.services.medusa = {
    enable = lib.mkEnableOption "Medusa";
    package = lib.mkOption {
      type = lib.types.package;
      default = medusaPackage;
      description = "Medusa package to run.";
    };
    dataDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/medusa";
      description = "Absolute path for writable configuration, databases and cache.";
    };
    user = lib.mkOption { type = lib.types.str; default = "medusa"; description = "Service user."; };
    group = lib.mkOption { type = lib.types.str; default = "medusa"; description = "Service group; use a media group to share library access."; };
    settings = lib.mkOption {
      type = lib.types.attrsOf (lib.types.attrsOf value);
      default = { };
      example = { General = { web_port = 8081; launch_browser = false; }; };
      description = ''
        All config.ini sections and keys, using their original case. Supports
        arbitrary provider sections, nested sections, strings, numbers, booleans
        (written as 0/1) and lists. Declared keys override persisted values at each
        startup; undeclared keys remain writable through the UI. Values enter the
        world-readable Nix store; use { _secret = "/run/secrets/name"; } for
        individual values (including list items), or secretsFile for a whole INI.
        Secret references are resolved through systemd credentials at startup;
        one trailing newline is removed from each value.
        General.root_dirs takes a list of path strings; the first directory is
        the default and its index is inserted automatically. An empty list clears roots.
      '';
    };
    secretsFile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Absolute runtime path to a ConfigObj INI file merged after settings, delivered via systemd credentials. Do not use a Nix path literal.";
    };
    extraArgs = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Additional Medusa command-line arguments.";
    };
  };
  config = lib.mkIf cfg.enable {
    assertions = [
      { assertion = lib.hasPrefix "/" cfg.dataDir; message = "services.medusa.dataDir must be absolute."; }
      { assertion = cfg.secretsFile == null || lib.hasPrefix "/" cfg.secretsFile; message = "services.medusa.secretsFile must be absolute."; }
      {
        assertion = !(cfg.settings.General ? root_dirs) ||
          (builtins.isList cfg.settings.General.root_dirs &&
            builtins.all builtins.isString cfg.settings.General.root_dirs);
        message = "services.medusa.settings.General.root_dirs must be a list of path strings.";
      }
    ];
    services.medusa.settings.General = {
      auto_update = lib.mkDefault false;
      launch_browser = lib.mkDefault false;
    };
    users.users = lib.mkIf (cfg.user == "medusa") {
      medusa = { isSystemUser = true; group = cfg.group; home = cfg.dataDir; };
    };
    users.groups = lib.mkIf (cfg.group == "medusa") { medusa = { }; };
    systemd.tmpfiles.settings.medusa.${cfg.dataDir}.d = {
      mode = "0750"; user = cfg.user; group = cfg.group;
    };
    systemd.services.medusa = {
      description = "Medusa video library manager";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [ "network-online.target" "sops-install-secrets.service" ];
      restartTriggers = [ settingsFile ];
      serviceConfig = {
        User = cfg.user;
        Group = cfg.group;
        WorkingDirectory = cfg.dataDir;
        ExecStartPre = "${configure}";
        ExecStart = lib.escapeShellArgs ([ (lib.getExe cfg.package) "--nolaunch" "--datadir=${cfg.dataDir}" "--config=${cfg.dataDir}/config.ini" ] ++ cfg.extraArgs);
        Restart = "on-failure";
        UMask = "0077";
        NoNewPrivileges = true;
        LoadCredential = (map (path: "secret-${builtins.hashString "sha256" path}:${path}") secretPaths)
          ++ lib.optional (cfg.secretsFile != null) "settings:${cfg.secretsFile}";
      };
    };
  };
}
