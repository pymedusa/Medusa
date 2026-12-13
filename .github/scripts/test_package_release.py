"""Exercise release archives without Node, application dependencies, or GitHub."""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
import zipfile


spec = importlib.util.spec_from_file_location('package_release', Path(__file__).with_name('package-release.py'))
packager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packager)


class PackageReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.built = self.root / 'built'
        self.output = self.root / 'output'
        self.write('medusa/common.py', "VERSION = '1.2.3'\n")
        self.write('pyproject.toml', 'requires-python = ">=3.10"\n')
        self.write('medusa/databases/main_db.py', 'MIN_DB_VERSION = 40\nMAX_DB_VERSION = 44\n')
        for name in ('start.py', 'SickBeard.py', 'COPYING.txt',
                     'medusa/__main__.py', 'ext/requests/__init__.py', 'lib/example.py'):
            self.write(name, 'committed source\n')
        self.write('themes-default/slim/package.json', json.dumps({
            'config': {'cssThemes': [{'name': 'dark'}, {'name': 'light'}]},
        }))
        self.write('themes-default/slim/static/images/ico/favicon.ico', 'original image')
        self.write('themes/dark/assets/js/obsolete.js', 'stale committed bundle')
        for theme in ('dark', 'light'):
            for name in ('package.json', 'index.html', 'templates/index.mako',
                         'assets/css/vendors.css', 'assets/css/themed.css',
                         'assets/js/app.js', 'assets/js/index.js', 'assets/js/vendors.js',
                         'assets/js/vendors~date-fns.js', 'assets/js/medusa-runtime.js',
                         'assets/fonts/example.woff2'):
                self.write(name, 'fresh build', root=self.built / theme)
        digest = hashlib.sha256(b'verifier').hexdigest()
        self.write('medusa/updater/gh-checksums.txt', digest + '  test.zip\n')
        self.git('init', '--quiet')
        self.git('add', '.')
        self.git('-c', 'user.name=Packaging test', '-c', 'user.email=test@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'Fixture')

        self.write('dist/verifiers/test.zip', 'verifier')

    def test_verifier_checksum_mismatch_rejects_build(self):
        self.write('dist/verifiers/test.zip', 'unexpected')
        with self.assertRaisesRegex(ValueError, 'Incorrect verifier checksum'):
            self.package()
        self.assertFalse(list(self.output.iterdir()))

    def write(self, name, contents, root=None):
        path = (root or self.source) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding='utf-8')

    def git(self, *args):
        return packager.git(self.source, *args)

    def package(self, version='v1.2.3', release=True):
        return packager.package(self.source, self.built, self.output, version, release)

    def test_archives_contain_matching_source_and_fresh_assets(self):
        self.write('config.ini', 'private local configuration')
        self.write('themes-default/slim/node_modules/private.txt', 'local dependency')
        archives = self.package()
        with tarfile.open(archives[0]) as tar:
            tar_files = {member.name: tar.extractfile(member).read()
                         for member in tar.getmembers() if member.isfile()}
        with zipfile.ZipFile(archives[1]) as archive:
            self.assertIsNone(archive.testzip())
            zip_files = {name: archive.read(name) for name in archive.namelist() if not name.endswith('/')}
        self.assertEqual(tar_files, zip_files)
        self.assertEqual({name.split('/')[0] for name in tar_files}, {'medusa'})
        prefix = 'medusa/'
        self.assertEqual(tar_files[prefix + 'start.py'], b'committed source\n')
        self.assertEqual(tar_files[prefix + 'lib/verification/test.zip'], b'verifier')
        self.assertEqual(tar_files[prefix + 'lib/example.py'], b'committed source\n')
        for theme in ('dark', 'light'):
            self.assertEqual(tar_files[prefix + 'themes/' + theme + '/assets/js/app.js'], b'fresh build')
            self.assertEqual(tar_files[prefix + 'themes/' + theme + '/assets/img/ico/favicon.ico'], b'original image')
        self.assertFalse(any('obsolete.js' in name or 'node_modules/' in name or '/.git/' in name
                             or name.endswith('/config.ini') for name in tar_files))
        manifest = json.loads(tar_files[prefix + 'release.json'])
        inventory = manifest.pop('files')
        self.assertEqual(set(inventory), {name[len(prefix):] for name in tar_files} - {'release.json'})
        for name, digest in inventory.items():
            self.assertEqual(digest, hashlib.sha256(tar_files[prefix + name]).hexdigest())
        self.assertEqual(manifest, {
            'update_format': 1, 'channel': 'stable', 'requires_python': '>=3.10',
            'database_version': 44, 'minimum_database_version': 40,
            'version': 'v1.2.3', 'application_version': '1.2.3',
            'commit': self.git('rev-parse', 'HEAD').decode().strip(),
        })
        for line in (self.output / 'SHA256SUMS').read_text().splitlines():
            digest, name = line.split('  ')
            self.assertEqual(digest, hashlib.sha256((self.output / name).read_bytes()).hexdigest())

    def test_incomplete_build_cannot_fall_back_to_committed_assets(self):
        (self.built / 'light/assets/js/app.js').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing or empty package file'):
            self.package()
        self.assertFalse(list(self.output.glob('*.zip')))
        self.assertFalse(list(self.output.glob('*.tar.gz')))

    def test_nightly_archive_records_nightly_channel_and_exact_commit(self):
        commit = self.git('rev-parse', 'HEAD').decode().strip()
        archives = packager.package(self.source, self.built, self.output,
                                    'v1.2.3-nightly.20261210', channel='nightly')
        with tarfile.open(archives[0]) as archive:
            manifest = json.load(archive.extractfile('medusa/release.json'))
        self.assertEqual(manifest['channel'], 'nightly')
        self.assertEqual(manifest['version'], 'v1.2.3-nightly.20261210')
        self.assertEqual(manifest['commit'], commit)
        self.assertEqual(manifest['application_version'], '1.2.3')

    def test_release_version_must_match_source(self):
        with self.assertRaisesRegex(ValueError, 'Release tag must match'):
            self.package('v9.9.9')

    def test_preview_does_not_require_a_version_bump(self):
        self.assertEqual(len(self.package('preview-abc123', release=False)), 2)

    def test_nightly_rejects_wrong_version_or_invalid_date(self):
        for tag in ('v9.9.9-nightly.20261210', 'v1.2.3-nightly.20260230', 'v1.2.3-nightly.2026121'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                packager.package(self.source, self.built, self.output, tag, channel='nightly')
        self.assertFalse(list(self.output.glob('*.tar.gz')))

    def test_unsafe_archive_name_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'safe archive filename'):
            self.package('../../outside')

    def test_modified_source_is_rejected(self):
        self.write('medusa/common.py', "VERSION = '9.9.9'\n")
        with self.assertRaises(subprocess.CalledProcessError):
            self.package()


if __name__ == '__main__':
    unittest.main()
