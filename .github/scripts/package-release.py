"""Package committed source and freshly built themes using only the standard library."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile


def git(source, *args):
    return subprocess.check_output(['git', '-C', str(source), *args])


def require_file(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('Missing or empty package file: {0}'.format(path))


def package(source, themes, output, version, release=False, channel='stable'):
    if channel not in ('stable', 'nightly') or (release and channel != 'stable'):
        raise ValueError('Invalid release channel')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', version):
        raise ValueError('Version must be a safe archive filename component')

    # Building themes changes tracked files. Other tracked changes would make
    # the frontend and archived Python source describe different revisions.
    git(source, 'diff', '--exit-code', 'HEAD', '--', '.', ':(exclude)themes')
    commit = git(source, 'rev-parse', 'HEAD').decode().strip()
    output.mkdir(parents=True, exist_ok=True)
    name = 'medusa-{0}'.format(version)

    with tempfile.TemporaryDirectory(prefix='medusa-release-') as temporary:
        temporary = Path(temporary)
        source_tar = temporary / 'source.tar'
        git(source, 'archive', '--format=tar', '--output={0}'.format(source_tar), 'HEAD')
        root = temporary / 'medusa'
        root.mkdir()
        with tarfile.open(source_tar) as archive:
            archive.extractall(root, filter='data')

        common = (root / 'medusa/common.py').read_text(encoding='utf-8')
        app_version = re.search(r"^VERSION = ['\"]([^'\"]+)['\"]", common, re.MULTILINE).group(1)
        if release and version != 'v' + app_version:
            raise ValueError('Release tag must match medusa.common.VERSION: v{0}'.format(app_version))

        if channel == 'nightly':
            expected = r'v' + re.escape(app_version) + r'-nightly\.([0-9]{8})'
            nightly = re.fullmatch(expected, version)
            if not nightly:
                raise ValueError('Nightly tag must match the application version and UTC date')
            datetime.strptime(nightly.group(1), '%Y%m%d')

        # Never let committed bundles fill gaps in an incomplete build.
        shutil.rmtree(root / 'themes', ignore_errors=True)
        frontend = root / 'themes-default/slim'
        config = json.loads((frontend / 'package.json').read_text(encoding='utf-8'))
        for theme in config['config']['cssThemes']:
            theme_name = theme['name']
            if not re.fullmatch(r'[a-z0-9_-]+', theme_name):
                raise ValueError('Invalid theme name: {0}'.format(theme_name))
            built = themes / theme_name
            for required in (
                'package.json', 'index.html', 'templates/index.mako',
                'assets/css/vendors.css', 'assets/css/themed.css',
                'assets/js/app.js', 'assets/js/index.js', 'assets/js/vendors.js',
                'assets/js/vendors~date-fns.js', 'assets/js/medusa-runtime.js',
            ):
                require_file(built / required)
            if not any((built / 'assets/fonts').glob('*')):
                raise ValueError('Missing built fonts for {0}'.format(theme_name))
            destination = root / 'themes' / theme_name
            shutil.copytree(built, destination)
            # Images are already distributable. Copy the originals rather than
            # requiring the optional native image optimizers during packaging.
            shutil.rmtree(destination / 'assets/img', ignore_errors=True)
            shutil.copytree(frontend / 'static/images', destination / 'assets/img')
            require_file(destination / 'assets/img/ico/favicon.ico')

        for required in ('start.py', 'SickBeard.py', 'COPYING.txt',
                         'medusa/__main__.py', 'ext/requests/__init__.py'):
            require_file(root / required)
        pins = (root / 'medusa/updater/gh-checksums.txt').read_text(encoding='ascii').splitlines()
        if not pins:
            raise ValueError('Missing update verifier checksums')
        verification = root / 'lib/verification'
        verification.mkdir()
        for line in pins:
            digest, filename = line.split()
            if Path(filename).name != filename:
                raise ValueError('Invalid verifier filename')
            target = verification / filename
            shutil.copyfile(source / 'dist/verifiers' / filename, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError('Incorrect verifier checksum: {0}'.format(filename))
        project = (root / 'pyproject.toml').read_text(encoding='utf-8')
        requires_python = re.search(r'^requires-python = "([^"]+)"', project, re.MULTILINE).group(1)
        database = (root / 'medusa/databases/main_db.py').read_text(encoding='utf-8')
        database_version = int(re.search(r'^MAX_DB_VERSION = (\d+)', database, re.MULTILINE).group(1))
        minimum_database = int(re.search(r'^MIN_DB_VERSION = (\d+)', database, re.MULTILINE).group(1))
        files = {}
        for path in sorted(root.rglob('*')):
            if path.is_file():
                files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        (root / 'release.json').write_text(json.dumps({
            'update_format': 1,
            'channel': channel,
            'version': version,
            'application_version': app_version,
            'commit': commit,
            'requires_python': requires_python,
            'database_version': database_version,
            'minimum_database_version': minimum_database,
            'files': files,
        }, indent=2) + '\n', encoding='utf-8')

        archives = [Path(shutil.make_archive(str(output / name), kind, temporary, root.name))
                    for kind in ('gztar', 'zip')]
        checksums = []
        for archive in archives:
            digest = hashlib.sha256()
            with archive.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            checksums.append('{0}  {1}\n'.format(digest.hexdigest(), archive.name))
        (output / 'SHA256SUMS').write_text(''.join(checksums), encoding='utf-8')
        return archives


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path.cwd())
    parser.add_argument('--themes', type=Path, help='Defaults to SOURCE/themes')
    parser.add_argument('--output', type=Path, default=Path('dist/release'))
    parser.add_argument('--version', required=True)
    parser.add_argument('--release', action='store_true', help='Require a tag matching the application version')
    parser.add_argument('--channel', choices=('stable', 'nightly'), default='stable')
    args = parser.parse_args()
    for archive in package(args.source.resolve(), (args.themes or args.source / 'themes').resolve(),
                           args.output.resolve(), args.version, args.release, args.channel):
        print(archive)
