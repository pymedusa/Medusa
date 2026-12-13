"""Exercise the downloaded archives in an isolated Python environment."""

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import urlopen
import zipfile


def start_and_check(root):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    with subprocess.Popen([sys.executable, '-EsS', 'start.py', '--nolaunch', '--port', str(port)], cwd=root) as server:
        try:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline and server.poll() is None:
                try:
                    with urlopen(f'http://127.0.0.1:{port}/', timeout=5) as page:
                        assert b'medusa-runtime.js' in page.read()
                    with urlopen(f'http://127.0.0.1:{port}/js/medusa-runtime.js', timeout=5) as asset:
                        assert asset.read() == (root / 'themes' / 'dark/assets/js/medusa-runtime.js').read_bytes()
                    return
                except (URLError, TimeoutError):
                    time.sleep(1)
            raise RuntimeError('Packaged Medusa did not serve the web UI')
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    server.kill()


def smoke(archives, work):
    checksums = (archives / 'SHA256SUMS').read_text().splitlines()
    zip_path, = archives.glob('*.zip')
    tar_path, = archives.glob('*.tar.gz')
    for path in (zip_path, tar_path):
        assert f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}' in checksums
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(work)
    root = work / 'medusa'
    # Import the installed updater, never the workflow checkout.
    sys.path.insert(0, str(root))
    from medusa.updater.release_package import extract_package, file_digest, install_package, read_manifest
    from medusa.updater.release_verifier import extract_verifier

    verifier = extract_verifier(root, work)
    subprocess.run([str(verifier), 'attestation', 'verify', '--help'], check=True)
    source, target = extract_package(tar_path, work / 'staged')
    assert read_manifest(root / 'release.json') == target
    assert all(file_digest(root / name) == digest for name, digest in target['files'].items())
    (root / 'config.ini').write_text('[General]\nweb_host = 127.0.0.1\nversion_notify = 0\nauto_update = 0\n')
    start_and_check(root)
    data = {name: file_digest(root / name) for name in ('config.ini', 'main.db')}

    # Model a prior installation with an obsolete managed file. Fail after
    # removing it, then retry from a freshly extracted archive.
    old = read_manifest(root / 'release.json')
    obsolete = root / '000-obsolete.txt'
    obsolete.write_bytes(b'previous release')
    old['files'][obsolete.name] = file_digest(obsolete)
    launcher = root / 'start.py'
    launcher.write_bytes(launcher.read_bytes() + b'\n# prior build\n')
    old['files']['start.py'] = file_digest(launcher)
    old['version'] = 'preview-previous'
    (root / 'release.json').write_text(json.dumps(old))
    replace = os.replace

    def locked(src, dst):
        if Path(src) == source / 'start.py':
            raise PermissionError('simulated locked launcher')
        return replace(src, dst)

    with patch('os.replace', locked):
        try:
            install_package(source, root, old, target)
        except PermissionError as error:
            assert str(error) == 'simulated locked launcher'
        else:
            raise AssertionError('Expected the locked launcher to abort installation')
    assert read_manifest(root / 'release.json') == old
    assert all(file_digest(root / name) == digest for name, digest in old['files'].items())
    assert all(file_digest(root / name) == digest for name, digest in data.items())
    start_and_check(root)
    data = {name: file_digest(root / name) for name in data}
    source, target = extract_package(tar_path, work / 'retry')
    install_package(source, root, old, target)
    assert not obsolete.exists() and not list(root.glob('.medusa-update-*'))
    assert read_manifest(root / 'release.json') == target
    assert all(file_digest(root / name) == digest for name, digest in target['files'].items())
    assert all(file_digest(root / name) == digest for name, digest in data.items())
    start_and_check(root)


if __name__ == '__main__':
    if len(sys.argv) == 2:
        # The updater imports MediaInfo. On Windows its DLL stays loaded until
        # the interpreter exits, so the parent owns cleanup of the test tree.
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run([sys.executable, '-IS', __file__, sys.argv[1], temporary], check=True)
    else:
        smoke(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
