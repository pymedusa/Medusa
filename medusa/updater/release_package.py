"""Validate and install release packages without touching unowned user files."""

import hashlib
import json
import logging
import os
import re
import shutil
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from medusa.logger.adapters.style import BraceAdapter


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())
MAX_UNPACKED_SIZE = 1024 * 1024 * 1024
MAX_FILES = 50000


def release_channel(value):
    """Normalize legacy package and API names without changing Git branch selection."""
    if value in ('stable', 'master'):
        return 'stable'
    if value in ('nightly', 'develop', 'latest'):
        return 'nightly'
    raise ValueError('Invalid release channel')


def safe_path(name):
    """Require a portable relative filename, including on Windows."""
    if not isinstance(name, str) or not name or '\\' in name or ':' in name or any(ord(char) < 32 for char in name):
        raise ValueError('Invalid release path')
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ('', '.', '..') for part in name.split('/')):
        raise ValueError('Invalid release path: {0}'.format(name))
    if any(part.endswith((' ', '.')) for part in path.parts):
        raise ValueError('Invalid release path: {0}'.format(name))
    if any(re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', part.split('.')[0].upper()) for part in path.parts):
        raise ValueError('Reserved release filename: {0}'.format(name))
    return path


def read_manifest(path):
    """Read the package's ownership and compatibility metadata."""
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError('Release manifest is too large')
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(manifest, dict):
        raise ValueError('Invalid release channel')
    manifest['channel'] = release_channel(manifest.get('channel'))
    if manifest.get('update_format') != 1 or not isinstance(manifest.get('files'), dict):
        raise ValueError('Unsupported release manifest; install a complete release package')
    if not isinstance(manifest.get('commit'), str) or not re.fullmatch(r'[a-f0-9]{40}', manifest['commit']):
        raise ValueError('Invalid release commit')
    for key in ('version', 'application_version', 'requires_python'):
        if not isinstance(manifest.get(key), str) or not manifest[key]:
            raise ValueError('Invalid release metadata: {0}'.format(key))
    for key in ('database_version', 'minimum_database_version'):
        if type(manifest.get(key)) is not int or manifest[key] < 0:
            raise ValueError('Invalid release database version')
    if manifest['minimum_database_version'] > manifest['database_version']:
        raise ValueError('Invalid release database range')
    files = manifest['files']
    if not files or len(files) > MAX_FILES or 'release.json' in files:
        raise ValueError('Invalid release file inventory')
    for name, digest in files.items():
        safe_path(name)
        if not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest):
            raise ValueError('Invalid release file digest')
    return manifest


def extract_tree(archive_path, destination, root_name=None):
    """Extract a single directory of regular files, rejecting links and traversal."""
    total = 0
    seen = set()
    with tarfile.open(archive_path, 'r:gz') as archive:
        for member in archive:
            if len(seen) >= MAX_FILES:
                raise ValueError('Too many release archive entries')
            name = member.name.rstrip('/') if member.isdir() else member.name
            path = safe_path(name)
            if root_name is None:
                root_name = path.parts[0]
            if path.parts[0] != root_name or name.casefold() in seen:
                raise ValueError('Invalid or duplicate release archive entry')
            seen.add(name.casefold())
            if not member.isdir() and not member.isfile():
                raise ValueError('Links and special files are not allowed in release packages')
            total += member.size
            if total > MAX_UNPACKED_SIZE or member.size < 0:
                raise ValueError('Release archive exceeds the size limit')
            target = destination.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(member.mode & 0o777)

    if not root_name or not (destination / root_name).is_dir():
        raise ValueError('Missing archive root directory')
    return destination / root_name


def extract_package(archive_path, destination):
    """Validate the package inventory before installing any files."""
    root = extract_tree(archive_path, destination, 'medusa')
    manifest = read_manifest(root / 'release.json')
    actual = {path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_file()}
    if actual != set(manifest['files']) | {'release.json'}:
        raise ValueError('Release contents do not match the manifest')
    for name, expected in manifest['files'].items():
        if file_digest(root / name) != expected:
            raise ValueError('Release file failed its checksum: {0}'.format(name))
    return root, manifest


def file_digest(path):
    """Hash a file without buffering the entire file in memory."""
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def discard_tree(path):
    """Cleanup of disposable files must not change the outcome of an update."""
    try:
        shutil.rmtree(path)
    except OSError as error:
        log.warning('Unable to remove temporary update files at {0}: {1}', path, error)


def install_package(source, destination, old_manifest, new_manifest, protected=()):
    """Replace owned files, retaining a rollback copy until installation succeeds."""
    old_files = set(old_manifest['files']) | {'release.json'}
    digests = {**new_manifest['files'], 'release.json': None}
    install_files(source, destination, old_files, digests, protected)


def install_files(source, destination, old_files, digests, protected):
    """Apply a verified file inventory with rollback on replacement failures."""
    if any(destination.glob('.medusa-update-*')):
        raise ValueError('Unfinished update found; inspect the recovery directory before retrying')
    new_files = set(digests)
    paths = sorted(old_files | new_files, key=lambda name: (name == 'release.json', name))
    reserved = {'.git', '.venv', 'venv', 'data', 'logs', 'cache', 'restore', 'backup', 'backups'}
    protected = [Path(path).absolute() for path in protected]
    replacements = []
    for name in paths:
        path = safe_path(name)
        if path.parts[0].lower() in reserved or path.parts[0].startswith(('.medusa-update-', '.medusa-cleanup-', '.medusa-stage-')):
            raise ValueError('Release targets a protected directory: {0}'.format(name))
        target = destination.joinpath(*path.parts)
        if any(target == item or item in target.parents for item in protected):
            raise ValueError('Release targets user data: {0}'.format(name))
        if any(part.is_symlink() for part in [target, *target.parents]):
            raise ValueError('Refusing to update through a symlink: {0}'.format(name))
        if target.exists() and (name not in old_files or not target.is_file()):
            raise ValueError('Release would overwrite an unowned path: {0}'.format(name))

        # A loaded Windows DLL can be renamed but cannot be deleted. Do not
        # move identical files into rollback storage, even on a retry.
        if target.is_file() and digests.get(name) and file_digest(target) == digests[name]:
            continue
        if os.name == 'nt' and target.is_file() and target.suffix.lower() == '.dll':
            raise ValueError('Replace changed DLLs with Medusa stopped: {0}'.format(name))
        replacements.append(name)

    if not replacements:
        return

    backup = Path(tempfile.mkdtemp(prefix='.medusa-update-', dir=str(destination)))
    cleanup = backup.with_name(backup.name.replace('.medusa-update-', '.medusa-cleanup-', 1))
    changed = []
    try:
        journal = {'old_files': sorted(old_files), 'new_files': sorted(new_files)}
        (backup / 'journal.json').write_text(json.dumps(journal), encoding='utf-8')
        for name in replacements:
            target = destination / name
            saved = backup / 'files' / name
            existed = target.is_file()
            if existed:
                saved.parent.mkdir(parents=True, exist_ok=True)
                os.replace(str(target), str(saved))
            changed.append((name, existed))
            if name in new_files:
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(str(source / name), str(target))
        # Retire the journal atomically before deleting any rollback files.
        # If the rename fails the complete backup is still available for rollback.
        backup.rename(cleanup)
    except BaseException:
        failures = []
        for name, existed in reversed(changed):
            try:
                target = destination / name
                if existed:
                    os.replace(str(backup / 'files' / name), str(target))
                elif target.exists():
                    target.unlink()
            except OSError:
                failures.append(name)
        if failures:
            raise OSError('Update rollback was incomplete; recover files from {0}'.format(backup))
        discard_tree(backup)
        raise
    discard_tree(cleanup)
