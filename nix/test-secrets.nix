{ pkgs, nixosSystem, module }:
let
  secretPath = "/run/secrets/medusa-password";
  host = nixosSystem {
    system = pkgs.stdenv.hostPlatform.system;
    modules = [ module {
      system.stateVersion = "25.11";
      services.medusa = {
        enable = true;
        dataDir = "/tmp/medusa-secret-test";
        settings = {
          General.web_password._secret = secretPath;
          General.root_dirs = [ "/srv/tv" ];
          PROVIDER.tokens = [ "public" { _secret = secretPath; } ];
        };
      };
    } ];
  };
  service = host.config.systemd.services.medusa.serviceConfig;
  credential = builtins.head service.LoadCredential;
  credentialName = builtins.head (pkgs.lib.splitString ":" credential);
in
assert builtins.length service.LoadCredential == 1;
assert pkgs.lib.hasSuffix ":${secretPath}" credential;
pkgs.runCommand "medusa-secret-integration" { nativeBuildInputs = [ host.config.services.medusa.package.pythonEnv ]; } ''
  mkdir -p /tmp/medusa-secret-test credentials
  export CREDENTIALS_DIRECTORY="$PWD/credentials"
  printf 'test-secret\n' > "$CREDENTIALS_DIRECTORY/${credentialName}"
  ${service.ExecStartPre}
  python - <<'PY'
  import os
  from configobj import ConfigObj
  path = '/tmp/medusa-secret-test/config.ini'
  config = ConfigObj(path)
  assert config['General']['web_password'] == 'test-secret'
  assert config['General']['root_dirs'] == ['0', '/srv/tv']
  assert config['PROVIDER']['tokens'] == ['public', 'test-secret']
  assert os.stat(path).st_mode & 0o777 == 0o600
  PY
  touch $out
''
