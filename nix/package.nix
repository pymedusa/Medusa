{ lib, pkgs, stdenvNoCC, python311, makeWrapper, ffmpeg, mediainfo, p7zip, patch
, pyproject-nix, uv2nix, pyproject-build-systems }:
let
  python = python311;
  workspace = uv2nix.lib.workspace.loadWorkspace { workspaceRoot = ../.; };
  manifest = builtins.fromJSON (builtins.readFile ../medusa/patches/manifest.json);
  normalize = name: lib.toLower (builtins.replaceStrings [ "_" "." ] [ "-" "-" ] name);
  patchesByPackage = builtins.listToAttrs (map (filename: {
    name = normalize (builtins.head (lib.splitString "+" filename));
    value = ../medusa/patches + "/${filename}";
  }) (builtins.attrNames manifest));
  pythonBase = pkgs.callPackage pyproject-nix.build.packages { inherit python; };
  pythonSet = pythonBase.overrideScope (lib.composeManyExtensions [
    pyproject-build-systems.overlays.wheel
    (workspace.mkPyprojectOverlay { sourcePreference = "wheel"; })
    (final: prev:
      let
        # These dependencies are distributed only as source archives.
        sourcePackages = [ "adba" "simpleanidb" "tvdbapiv2" "pytimeparse" "trans" "rtorrent-python" "tornroutes" "sgmllib3k" "srt" ];
        withBuildSystems = lib.genAttrs sourcePackages (name: prev.${name}.overrideAttrs (old: {
          nativeBuildInputs = (old.nativeBuildInputs or []) ++ final.resolveBuildSystem {
            setuptools = [];
            wheel = [];
            pbr = [];
          };
          PBR_VERSION = "0.1.0";
        }));
        patched = lib.mapAttrs (name: patchFile:
          (withBuildSystems.${name} or prev.${name}).overrideAttrs (old: {
            nativeBuildInputs = (old.nativeBuildInputs or []) ++ [ patch ];
            postInstall = (old.postInstall or "") + ''
              # Apply the same reviewed patch-package diff to the installed package.
              (cd "$out/${python.sitePackages}" && patch --batch --forward -p1 -i ${patchFile})
            '';
          })
        ) patchesByPackage;
      in withBuildSystems // patched // {
        medusa = prev.medusa.overrideAttrs (old: {
          nativeBuildInputs = (old.nativeBuildInputs or []) ++ final.resolveBuildSystem { setuptools = []; };
        });
      })
  ]);
  pythonEnv = pythonSet.mkVirtualEnv "medusa-python-env" workspace.deps.default;
in stdenvNoCC.mkDerivation {
  pname = "pymedusa";
  version = (builtins.fromTOML (builtins.readFile ../pyproject.toml)).project.version;
  src = lib.cleanSource ../.;
  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;
  passthru = { inherit pythonEnv; };
  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/medusa $out/bin
    cp -r medusa themes start.py COPYING.txt $out/share/medusa/
    makeWrapper ${pythonEnv}/bin/python $out/bin/medusa \
      --add-flags "$out/share/medusa/start.py" \
      --set PYTHONDONTWRITEBYTECODE 1 \
      --prefix PATH : ${lib.makeBinPath [ ffmpeg mediainfo p7zip ]}
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    status=0
    $out/bin/medusa --help > help.txt 2>&1 || status=$?
    test "$status" = 1
    grep -q "Usage: python -m medusa" help.txt
    ! grep -q "Traceback" help.txt
  '';
  meta = {
    description = "Automatic video library manager for TV shows";
    homepage = "https://pymedusa.com";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
    mainProgram = "medusa";
  };
}
