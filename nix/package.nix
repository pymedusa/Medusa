{ lib, stdenvNoCC, python311, makeWrapper, ffmpeg, mediainfo, p7zip }:
stdenvNoCC.mkDerivation {
  pname = "pymedusa";
  version = (builtins.fromTOML (builtins.readFile ../pyproject.toml)).project.version;
  src = lib.cleanSource ../.;
  nativeBuildInputs = [ makeWrapper ];
  dontBuild = true;
  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/medusa $out/bin
    cp -r medusa ext lib themes start.py COPYING.txt $out/share/medusa/
    makeWrapper ${python311}/bin/python $out/bin/medusa \
      --add-flags "$out/share/medusa/start.py" \
      --set PYTHONDONTWRITEBYTECODE 1 \
      --prefix PATH : ${lib.makeBinPath [ ffmpeg mediainfo p7zip ]}
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    # Medusa exits with status 1 when printing its help string.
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
