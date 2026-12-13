"""Select and unpack the installed package's pinned GitHub attestation verifier."""

import platform
import shutil
import tarfile
import zipfile
from pathlib import Path

from medusa.updater.release_package import file_digest


def verifier_archive(root):
    """Locate a verifier for this host without searching PATH or downloading code."""
    system = {'Linux': 'linux', 'Windows': 'windows', 'Darwin': 'macOS'}.get(platform.system())
    machine = platform.machine().lower()
    architecture = {
        'amd64': 'amd64', 'x86_64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64',
        'armv6l': 'armv6', 'armv7l': 'armv6', 'i386': '386', 'i686': '386', 'x86': '386',
    }.get(machine)
    suffix = '_{0}_{1}.{2}'.format(system, architecture, 'tar.gz' if system == 'linux' else 'zip')
    pins = (root / 'medusa/updater/gh-checksums.txt').read_text(encoding='ascii')
    for line in pins.splitlines():
        digest, name = line.split()
        if name.endswith(suffix) and Path(name).name == name:
            archive = root / 'lib/verification' / name
            if file_digest(archive) != digest:
                raise ValueError('Bundled verifier checksum mismatch')
            return archive
    raise ValueError('No bundled update verifier for this platform')


def extract_verifier(root, destination):
    """Copy only the expected executable to the private update staging directory."""
    archive = verifier_archive(root)
    executable = destination / ('gh.exe' if '_windows_' in archive.name else 'gh')
    with executable.open('xb') as output:
        if archive.suffix == '.zip':
            name = 'bin/gh.exe' if '_windows_' in archive.name else archive.stem + '/bin/gh'
            with zipfile.ZipFile(archive) as package, package.open(name) as source:
                shutil.copyfileobj(source, output)
        else:
            with tarfile.open(archive, 'r:gz') as package, package.extractfile(archive.name[:-7] + '/bin/gh') as source:
                shutil.copyfileobj(source, output)
    executable.chmod(0o700)
    return executable
