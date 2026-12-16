"""Release discovery, verification, installation and Docker regression tests."""

import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from medusa import app
from medusa.init.logconfig import standard_logger
from medusa.server.api.v2.system import SystemHandler
from medusa.updater.release_package import extract_package, install_package, read_manifest
from medusa.updater.release_updater import ReleaseUpdateManager
from medusa.updater.update_manager import UpdateCheckError
from medusa.updater.version_checker import CheckVersion, _UPDATE_LOCK

import requests


def make_package(root, version, files, **metadata):
    """Create a small complete package with an ownership manifest."""
    root.mkdir(parents=True, exist_ok=True)
    for name, contents in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    manifest = {
        'update_format': 1, 'channel': 'stable', 'version': 'v' + version, 'application_version': version,
        'commit': 'a' * 40, 'requires_python': '>=3.10',
        'database_version': 44, 'minimum_database_version': 40,
        'files': {name: hashlib.sha256(contents).hexdigest() for name, contents in files.items()},
    }
    manifest.update(metadata)
    (root / 'release.json').write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


class ReleaseFixture(unittest.TestCase):
    """Build isolated installations for update tests."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.live = self.base / 'live'
        self.new = self.base / 'new'
        self.old_manifest = make_package(self.live, '1.0.0', {'start.py': b'old', 'obsolete.py': b'obsolete'})
        self.new_manifest = make_package(self.new, '2.0.0', {'start.py': b'new', 'new.py': b'added'})
        (self.live / 'config.ini').write_text('private config')
        (self.live / 'main.db').write_bytes(b'user database')

    def archive(self):
        path = self.base / 'package.tar.gz'
        with tarfile.open(path, 'w:gz') as archive:
            archive.add(self.new, arcname='medusa')
        return path


class ReleasePackageTests(ReleaseFixture):
    """Verify file ownership, safe extraction and failed-update recovery."""

    def test_install_preserves_user_files_and_removes_obsolete_owned_files(self):
        install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'new')
        self.assertEqual((self.live / 'new.py').read_bytes(), b'added')
        self.assertFalse((self.live / 'obsolete.py').exists())
        self.assertEqual((self.live / 'config.ini').read_text(), 'private config')
        self.assertEqual((self.live / 'main.db').read_bytes(), b'user database')
        self.assertEqual(read_manifest(self.live / 'release.json')['application_version'], '2.0.0')
        self.assertFalse(list(self.live.glob('.medusa-update-*')))

    def test_failed_replacement_rolls_back_new_changed_and_removed_files(self):
        replace = os.replace

        def fail(source, destination):
            if Path(source) == self.new / 'start.py':
                raise PermissionError('Simulated locked file')
            return replace(source, destination)

        with patch('medusa.updater.release_package.os.replace', side_effect=fail):
            with self.assertRaises(PermissionError):
                install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        self.assertEqual((self.live / 'obsolete.py').read_bytes(), b'obsolete')
        self.assertFalse((self.live / 'new.py').exists())
        self.assertEqual(read_manifest(self.live / 'release.json')['application_version'], '1.0.0')
        self.assertFalse(list(self.live.glob('.medusa-update-*')))

    def test_failed_journal_retirement_restores_files_and_manifest(self):
        with patch.object(Path, 'rename', side_effect=PermissionError('locked journal directory')):
            with self.assertRaises(PermissionError):
                install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual(read_manifest(self.live / 'release.json'), self.old_manifest)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        self.assertEqual((self.live / 'obsolete.py').read_bytes(), b'obsolete')
        self.assertFalse((self.live / 'new.py').exists())
        self.assertFalse(list(self.live.glob('.medusa-update-*')))

    def test_failed_rollback_keeps_recovery_files_and_blocks_replacement(self):
        replace = os.replace

        def locked(source, target):
            if Path(target) == self.live / 'start.py':
                raise PermissionError('locked during installation and rollback')
            return replace(source, target)

        with patch('os.replace', side_effect=locked):
            with self.assertRaisesRegex(OSError, 'incomplete'):
                install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        recovery, = self.live.glob('.medusa-update-*')
        saved = recovery / 'files/start.py'
        self.assertEqual(saved.read_bytes(), b'old')
        self.assertEqual((self.live / 'obsolete.py').read_bytes(), b'obsolete')
        self.assertFalse((self.live / 'new.py').exists())
        self.assertTrue((recovery / 'journal.json').is_file())
        with self.assertRaisesRegex(ValueError, 'Unfinished update'):
            install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual(saved.read_bytes(), b'old')
        self.assertEqual((self.live / 'config.ini').read_text(), 'private config')

    def test_failed_journal_write_allows_retry(self):
        with patch.object(Path, 'write_text', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertFalse(list(self.live.glob('.medusa-update-*')))
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'new')

    def test_unchanged_loaded_library_is_not_replaced(self):
        name = 'lib/native/windows/x86_64/MediaInfo.dll'
        for root, manifest in ((self.live, self.old_manifest), (self.new, self.new_manifest)):
            (root / name).parent.mkdir(parents=True)
            (root / name).write_bytes(b'library')
            manifest['files'][name] = hashlib.sha256(b'library').hexdigest()
            (root / 'release.json').write_text(json.dumps(manifest))
        original = (self.live / name).stat()
        with (self.live / name).open('rb'):
            install_package(self.new, self.live, self.old_manifest, self.new_manifest)
            self.assertTrue(os.path.samestat(original, (self.live / name).stat()))
        self.assertEqual((self.live / 'start.py').read_bytes(), b'new')

    def test_unowned_collision_aborts_before_changing_files(self):
        (self.live / 'new.py').write_bytes(b'user file')
        with self.assertRaisesRegex(ValueError, 'unowned'):
            install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        self.assertEqual((self.live / 'new.py').read_bytes(), b'user file')

    def test_protected_configuration_aborts_before_changing_files(self):
        with self.assertRaisesRegex(ValueError, 'user data'):
            install_package(self.new, self.live, self.old_manifest, self.new_manifest, protected=[self.live / 'start.py'])
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')

    def test_symlink_target_is_not_followed(self):
        (self.live / 'start.py').unlink()
        try:
            (self.live / 'start.py').symlink_to(self.live / 'config.ini')
        except OSError:
            self.skipTest('Creating symlinks is not permitted on this platform')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            install_package(self.new, self.live, self.old_manifest, self.new_manifest)
        self.assertEqual((self.live / 'config.ini').read_text(), 'private config')

    def test_extract_validates_inventory_and_hashes(self):
        root, manifest = extract_package(self.archive(), self.base / 'extracted')
        self.assertEqual(manifest, self.new_manifest)
        self.assertEqual((root / 'start.py').read_bytes(), b'new')

    def test_tampered_file_is_rejected(self):
        (self.new / 'start.py').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            extract_package(self.archive(), self.base / 'extracted')

    def test_unlisted_file_is_rejected(self):
        (self.new / 'unexpected.py').write_bytes(b'unlisted')
        with self.assertRaisesRegex(ValueError, 'contents do not match'):
            extract_package(self.archive(), self.base / 'extracted')

    def test_unsafe_archive_entries_are_rejected(self):
        for name, kind in [('medusa/../../outside', tarfile.REGTYPE),
                           ('/absolute', tarfile.REGTYPE), ('medusa/link', tarfile.SYMTYPE),
                           ('medusa/hardlink', tarfile.LNKTYPE), ('medusa/C:escape', tarfile.REGTYPE)]:
            with self.subTest(name=name):
                archive_path = self.base / 'unsafe.tar.gz'
                member = tarfile.TarInfo(name)
                member.type = kind
                member.linkname = '../../outside'
                with tarfile.open(archive_path, 'w:gz') as archive:
                    archive.addfile(member, io.BytesIO())
                with self.assertRaises(ValueError):
                    extract_package(archive_path, self.base / 'unsafe')
        self.assertFalse((self.base / 'outside').exists())


class ReleaseUpdaterTests(ReleaseFixture):
    """Exercise the existing updater interface against packaged installations."""

    def setUp(self):
        super(ReleaseUpdaterTests, self).setUp()
        self.app_patch = patch.multiple(app, PROG_DIR=str(self.live), DATA_DIR=str(self.live),
                                        CONFIG_FILE=str(self.live / 'config.ini'), WEB_ROOT='', BRANCH='master',
                                        CUR_COMMIT_HASH=None, CUR_COMMIT_BRANCH='', NEWEST_VERSION_STRING=None)
        self.app_patch.start()
        self.addCleanup(self.app_patch.stop)
        self.docker = patch.object(CheckVersion, 'runs_in_docker', return_value=False).start()
        self.addCleanup(patch.stopall)
        self.updater = ReleaseUpdateManager()
        self.addCleanup(self.updater.close)
        self.release = {'tag_name': 'v2.0.0', 'draft': False, 'prerelease': False, 'assets': [
            {'name': 'medusa-v2.0.0.tar.gz', 'state': 'uploaded', 'digest': 'sha256:' + '0' * 64},
        ]}
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.json.return_value = self.release
        self.updater.session.get = Mock(return_value=response)

    def prepare_downloads(self, target=None):
        data = self.archive().read_bytes()
        self.release['assets'][0]['digest'] = 'sha256:' + hashlib.sha256(data).hexdigest()
        response = self.updater.session.get.return_value
        response.json.return_value = [self.release] if self.release['prerelease'] else self.release
        self.assertTrue(self.updater.need_update(target=target))
        response.json.return_value = {'sha': self.new_manifest['commit']}
        response.iter_content.return_value = [data[:25], data[25:]]
        return response

    def assert_update_failed(self, reason):
        # Keep expected tracebacks out of GitHub Actions annotations.
        with self.assertLogs(standard_logger(ReleaseUpdateManager.__module__), level='ERROR') as logs:
            self.assertFalse(self.updater.update())
        self.assertEqual([record.getMessage() for record in logs.records], ['Release update failed: ' + reason])

    def test_invalid_or_ambiguous_archive_digest_blocks_discovery(self):
        asset = self.release['assets'][0].copy()
        del asset['digest']
        good = dict(asset, digest='sha256:' + 'a' * 64)
        other = dict(good, name='medusa-v2.0.0.zip')
        for invalid in ([asset], [dict(asset, digest=None)], [dict(asset, digest='sha256:bad')],
                        [dict(asset, digest='md5:' + 'a' * 64)], [dict(good, state='starter')], [good, good]):
            self.release['assets'] = [other, *invalid, {'name': 'attestation.jsonl', 'state': 'uploaded'}]
            with self.subTest(assets=invalid):
                self.assertRaises(UpdateCheckError, self.updater.need_update)
                self.assertIsNone(self.updater.release)
                self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
                self.assertFalse(list(self.live.glob('.medusa-stage-*')))

    def test_discovers_newer_complete_stable_release(self):
        self.assertTrue(self.updater.need_update())
        self.assertEqual(self.updater.newest_version, '2.0.0')

    def test_legacy_manifests_resolve_to_package_channels(self):
        for previous, expected in [('master', 'stable'), ('develop', 'nightly')]:
            self.old_manifest['channel'] = previous
            (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
            updater = CheckVersion().updater
            self.assertEqual(updater.branch, expected)
            self.assertEqual(updater.list_remote_branches(), ['stable', 'nightly'])

    def test_normal_update_retains_installed_channel_despite_saved_branch(self):
        for channel, saved in [('nightly', 'master'), ('stable', 'develop')]:
            with self.subTest(channel=channel):
                self.old_manifest['channel'] = channel
                (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
                checker = CheckVersion()
                self.addCleanup(checker.updater.close)
                app.BRANCH = saved
                response = Mock()
                response.__enter__ = Mock(return_value=response)
                response.__exit__ = Mock(return_value=False)

                def discovery(url, **kwargs):
                    response.json.return_value = (self.release if url.endswith('/latest') else [self.nightly_release()])
                    return response

                checker.updater.session.get = Mock(side_effect=discovery)
                # Stop before download; discovery and channel selection remain real.
                checker.updater.can_update = Mock(return_value=False)
                self.assertFalse(checker.update())
                self.assertEqual(checker.updater.branch, channel)
                self.assertEqual(checker.updater.release['tag_name'],
                                 'v1.0.0-nightly.20261202' if channel == 'nightly' else 'v2.0.0')
                self.assertEqual(read_manifest(self.live / 'release.json')['channel'], channel)
                self.assertEqual((self.live / 'start.py').read_bytes(), b'old')

    def nightly_release(self, identifier=2):
        tag = 'v1.0.0-nightly.202612{0:02d}'.format(identifier)
        return {'tag_name': tag, 'id': identifier, 'prerelease': True, 'draft': False, 'assets': [
            {'name': 'medusa-{0}.tar.gz'.format(tag), 'state': 'uploaded', 'digest': 'sha256:' + '0' * 64},
        ]}

    def test_nightly_finds_new_commit_without_a_version_bump(self):
        self.old_manifest.update(channel='nightly', version='v1.0.0-nightly.20261201')
        (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
        older = self.nightly_release(1)
        newer = self.nightly_release(2)
        self.updater.session.get.return_value.json.return_value = [older, newer]
        self.assertTrue(self.updater.need_update(target='latest'))
        self.assertEqual(self.updater.branch, 'nightly')
        self.assertEqual(self.updater.release, newer)
        self.updater.session.get.return_value.json.return_value = [older]
        self.assertFalse(self.updater.need_update())

    def test_missing_nightly_digest_does_not_offer_a_downgrade(self):
        self.old_manifest.update(channel='nightly', version='v1.0.0-nightly.20261202')
        (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
        incomplete = self.nightly_release(3)
        del incomplete['assets'][0]['digest']
        self.updater.session.get.return_value.json.return_value = [incomplete, self.nightly_release(1)]
        self.assertFalse(self.updater.need_update())
        self.assertIsNone(self.updater.release)
        self.assertEqual(read_manifest(self.live / 'release.json'), self.old_manifest)

    def test_nightly_ignores_stable_releases_and_incomplete_nightlies(self):
        nightly = self.nightly_release()
        incomplete = self.nightly_release(3)
        incomplete['assets'] = []
        stable = dict(self.release, id=4)
        self.updater.session.get.return_value.json.return_value = [stable, incomplete, nightly]
        self.assertTrue(self.updater.need_update(target='nightly'))
        self.assertEqual(self.updater.release, nightly)

    def test_scheduler_follows_channel_switch_before_restart(self):
        scheduler = CheckVersion()
        stable = self.release
        scheduler.updater.session.get = self.updater.session.get
        self.switch_to_nightly()
        response = scheduler.updater.session.get.return_value
        response.json.side_effect = lambda: (
            stable if scheduler.updater.session.get.call_args.args[0].endswith('/latest') else [self.release])
        self.assertFalse(scheduler.check_for_new_version(force=True))
        self.assertEqual(scheduler.get_branch(), 'nightly')
        self.assertFalse(scheduler.update(automatic=True))
        self.assertIsNone(scheduler.updater.release)
        self.assertEqual(read_manifest(self.live / 'release.json')['channel'], 'nightly')

    def test_stable_can_switch_to_nightly_at_the_same_application_version(self):
        self.switch_to_nightly()

    def switch_to_nightly(self):
        self.release = self.nightly_release()
        self.new_manifest.update(channel='nightly', commit='b' * 40, application_version='1.0.0', version=self.release['tag_name'])
        (self.new / 'release.json').write_text(json.dumps(self.new_manifest))
        self.updater.session.get.return_value.json.return_value = [self.release]
        self.assertTrue(self.updater.need_update(target='nightly'))
        self.prepare_downloads(target=self.new_manifest['channel'])
        self.assertTrue(self.updater.update())
        self.assertEqual(app.BRANCH, 'nightly')
        self.assertEqual(read_manifest(self.live / 'release.json')['channel'], 'nightly')

    def test_nightly_can_switch_to_an_older_stable_application_version(self):
        self.old_manifest.update(channel='nightly', application_version='3.0.0')
        (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
        self.assertTrue(self.updater.need_update(target='stable'))
        self.assertEqual(self.updater.branch, 'stable')
        self.prepare_downloads(target=self.new_manifest['channel'])
        self.assertTrue(self.updater.update())
        self.assertEqual(read_manifest(self.live / 'release.json')['application_version'], '2.0.0')
        self.assertEqual(app.BRANCH, 'stable')

    def test_nightly_tag_lookup_works_without_a_github_token(self):
        self.updater.release = self.nightly_release()
        self.updater.session.get.return_value.json.return_value = {'sha': 'b' * 40}
        with patch.object(app, 'GIT_TOKEN', ''):
            self.assertEqual(self.updater._nightly_commit(), 'b' * 40)
        self.assertEqual(self.updater.session.get.call_args.kwargs['headers'], {})
        self.assertTrue(self.updater.session.get.call_args.args[0].endswith('/commits/v1.0.0-nightly.20261202'))

    def test_nightly_manifest_commit_must_match_verified_tag(self):
        self.release = self.nightly_release()
        self.new_manifest.update(channel='nightly', version=self.release['tag_name'], application_version='1.0.0')
        (self.new / 'release.json').write_text(json.dumps(self.new_manifest))
        self.prepare_downloads(target='nightly')
        self.updater.session.get.return_value.json.return_value = {'sha': 'b' * 40}
        self.assert_update_failed('Nightly package does not match its verified commit')
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        self.assertEqual(read_manifest(self.live / 'release.json'), self.old_manifest)

    def test_nightly_discovery_rejects_invalid_dates_and_old_tag_format(self):
        for tag in ('v1.0.0-nightly.20260230', 'v1.0.0-nightly.20261301', 'develop-' + 'b' * 40):
            release = self.nightly_release()
            release['tag_name'] = tag
            release['assets'][0]['name'] = 'medusa-' + tag + '.tar.gz'
            self.updater.session.get.return_value.json.return_value = [release]
            with self.subTest(tag=tag):
                self.assertRaises(UpdateCheckError, self.updater.need_update, target='nightly')

    def test_invalid_nightly_commit_aborts_before_extraction(self):
        self.release = self.nightly_release()
        self.prepare_downloads(target='nightly').json.return_value = {'sha': 'nightly'}
        with self.assertRaisesRegex(ValueError, 'source commit'):
            self.updater.prepare()
        self.assertFalse(list(self.live.glob('.medusa-stage-*')))

    def test_channel_switch_rejects_database_downgrade(self):
        self.old_manifest['channel'] = 'nightly'
        (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
        self.prepare_downloads(target='stable')
        checker = CheckVersion.__new__(CheckVersion)
        checker.updater = self.updater
        with patch('medusa.updater.version_checker.db.DBConnection') as connection:
            connection.return_value.checkDBVersion.return_value = (45, 0)
            self.assertEqual(checker.getDBcompare(), 'downgrade')
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')

    def test_verified_equal_and_older_releases_are_not_updates(self):
        for tag in ('v1.0.0', 'v0.9.0'):
            self.release['tag_name'] = tag
            self.release['assets'][0]['name'] = 'medusa-{0}.tar.gz'.format(tag)
            self.assertFalse(self.updater.need_update())
            self.assertIsNone(self.updater.release)

    def test_rejects_unusable_stable_discovery_response(self):
        for changes in ({'draft': True}, {'prerelease': True}, {'assets': []}):
            original = self.release.copy()
            self.release.update(changes)
            with self.subTest(changes=changes):
                self.assertRaises(UpdateCheckError, self.updater.need_update)
                self.assertIsNone(self.updater.release)
            self.release.clear()
            self.release.update(original)

    def test_channel_preview_pins_verified_release_across_requests(self):
        self.old_manifest['channel'] = 'nightly'
        (self.live / 'release.json').write_text(json.dumps(self.old_manifest))
        data = self.archive().read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        self.release['assets'][0]['digest'] = 'sha256:' + digest
        response = self.updater.session.get.return_value
        response.iter_content.return_value = [data]

        def switch(preview):
            handler = SystemHandler.__new__(SystemHandler)
            handler.request = Mock(body=json.dumps(dict(type='CHECKOUT_BRANCH', branch='stable', preview=preview)).encode())
            handler._bad_request = lambda message: message
            handler._created = lambda: 'created'
            return handler.post('operation')

        with patch('medusa.updater.release_updater.requests.Session.get', return_value=response), \
                patch('medusa.updater.version_checker.db.DBConnection') as connection, \
                patch.object(CheckVersion, '_runbackup', return_value=True) as backup, \
                patch.multiple(app, post_processor_scheduler=Mock(), show_update_scheduler=Mock(),
                               episode_update_scheduler=Mock()):
            connection.return_value.checkDBVersion.return_value = (44, 0)
            for scheduler in (app.post_processor_scheduler, app.show_update_scheduler, app.episode_update_scheduler):
                scheduler.action.amActive = False
            result = CheckVersion().preview_update('stable')
            self.assertEqual(result['message'], 'equal')
            self.assertIsNone(app.NEWEST_VERSION_STRING)
            preview = result['preview']
            self.assertEqual(preview, dict(channel='stable', tag='v2.0.0', commit=self.new_manifest['commit'], sha256=digest))
            self.assertFalse(list(self.live.glob('.medusa-stage-*')))
            for invalid in (None, dict(preview, commit='b' * 40), dict(preview, sha256='0' * 64)):
                self.assertEqual(switch(invalid), 'Update failed')
            self.new_manifest.update(version='v3.0.0', application_version='3.0.0', database_version=45)
            (self.new / 'release.json').write_text(json.dumps(self.new_manifest))
            self.release['tag_name'] = 'v3.0.0'
            self.release['assets'][0]['name'] = 'medusa-v3.0.0.tar.gz'
            data = self.archive().read_bytes()
            self.release['assets'][0]['digest'] = 'sha256:' + hashlib.sha256(data).hexdigest()
            response.iter_content.return_value = [data]
            self.assertEqual(switch(preview), 'Update failed')
            backup.assert_not_called()
            self.assertEqual(read_manifest(self.live / 'release.json'), self.old_manifest)
            self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
            self.assertFalse(list(self.live.glob('.medusa-stage-*')))
            fresh = CheckVersion().preview_update('stable')
            self.assertEqual(fresh['message'], 'upgrade')
            response.iter_content.reset_mock()
            self.assertEqual(switch(fresh['preview']), 'created')
            response.iter_content.assert_called_once()
            backup.assert_called_once()
            self.assertEqual(read_manifest(self.live / 'release.json'), self.new_manifest)
            self.assertFalse(list(self.live.glob('.medusa-stage-*')))

    def test_network_failure_does_not_offer_an_update(self):
        self.updater.session.get.side_effect = requests.RequestException('network unavailable')
        self.assertRaises(UpdateCheckError, self.updater.need_update)

    def test_digest_mismatch_blocks_extraction_and_allows_retry(self):
        response = self.prepare_downloads()
        valid = response.iter_content.return_value
        response.iter_content.return_value = [*valid, b'tampered']
        with patch('medusa.updater.release_updater.extract_package') as extract:
            self.assert_update_failed('Release archive does not match the GitHub SHA-256 digest')
            extract.assert_not_called()
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        self.assertEqual((self.live / 'main.db').read_bytes(), b'user database')
        self.assertEqual(read_manifest(self.live / 'release.json'), self.old_manifest)
        self.assertFalse(list(self.live.glob('.medusa-stage-*')))
        response.iter_content.return_value = valid
        self.assertTrue(self.updater.update())
        self.assertEqual((self.live / 'start.py').read_bytes(), b'new')

    def test_interrupted_download_leaves_installation_untouched(self):
        self.prepare_downloads()
        self.updater.session.get.return_value.iter_content.side_effect = requests.RequestException('Connection interrupted')
        self.assert_update_failed('Connection interrupted')
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        self.assertFalse(list(self.live.glob('.medusa-stage-*')))

    def test_locked_cleanup_keeps_installed_release_and_allows_updates(self):
        self.prepare_downloads()
        with patch('shutil.rmtree', side_effect=PermissionError('locked file')):
            self.assertTrue(self.updater.update())
        self.assertEqual(read_manifest(self.live / 'release.json'), self.new_manifest)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'new')
        self.assertEqual(app.CUR_COMMIT_HASH, self.new_manifest['commit'])
        self.assertTrue(self.updater.can_update())
        self.assertFalse(list(self.live.glob('.medusa-update-*')))
        cleanup, = self.live.glob('.medusa-cleanup-*')
        self.assertEqual((cleanup / 'files/start.py').read_bytes(), b'old')

    def test_unfinished_recovery_blocks_another_update(self):
        (self.live / '.medusa-update-interrupted').mkdir()
        self.assertFalse(self.updater.can_update())

    def test_python_incompatibility_aborts_update(self):
        self.new_manifest['requires_python'] = '>=99'
        (self.new / 'release.json').write_text(json.dumps(self.new_manifest))
        self.prepare_downloads()
        self.assert_update_failed('The new release requires Python >=99')
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')

    def test_install_from_verified_download(self):
        self.release['assets'].append({'name': 'medusa-v2.0.0.zip', 'state': 'uploaded', 'digest': 'sha256:' + 'f' * 64})
        self.prepare_downloads(target=self.new_manifest['channel'])
        self.assertTrue(self.updater.update())
        self.updater.session.get.return_value.iter_content.assert_called_once()
        self.assertEqual((self.live / 'start.py').read_bytes(), b'new')
        self.assertEqual((self.live / 'main.db').read_bytes(), b'user database')

    def test_docker_blocks_manager_and_coordinator(self):
        self.docker.return_value = True
        self.assertFalse(self.updater.update())
        checker = CheckVersion.__new__(CheckVersion)
        checker.updater = Mock()
        self.assertFalse(checker.update())
        checker.updater.need_update.assert_not_called()

    def test_install_detection_preserves_docker_and_git_priority(self):
        checker = CheckVersion.__new__(CheckVersion)
        self.assertIsInstance(checker.find_install_type(), ReleaseUpdateManager)
        self.docker.return_value = True
        with patch('medusa.updater.version_checker.DockerUpdateManager') as docker:
            self.assertIs(checker.find_install_type(), docker.return_value)
        self.docker.return_value = False
        (self.live / '.git').write_text('gitdir: /some/worktree')
        with patch('medusa.updater.version_checker.GitUpdateManager') as git:
            self.assertIs(checker.find_install_type(), git.return_value)

    def test_broken_manifest_disables_updates_without_breaking_startup(self):
        manifest = self.live / 'release.json'
        manifest.write_bytes(b'{')
        checker = CheckVersion()
        self.assertIsInstance(checker.updater, ReleaseUpdateManager)
        self.assertFalse(checker.updater.can_update())
        with self.assertRaises(UpdateCheckError):
            checker.need_update()
        self.assertIsNone(checker.updater.current_version)
        self.assertIsNone(checker.updater.current_commit_hash)
        self.assertEqual((self.live / 'start.py').read_bytes(), b'old')
        manifest.write_text(json.dumps(self.old_manifest))
        self.assertTrue(checker.updater.can_update())
        self.assertEqual(checker.get_branch(), 'stable')

    def test_source_archive_without_manifest_keeps_source_updater(self):
        from medusa.updater.source_updater import SourceUpdateManager
        (self.live / 'release.json').unlink()
        self.assertIsInstance(CheckVersion().updater, SourceUpdateManager)

    def test_database_check_uses_verified_package_instead_of_branch_source(self):
        self.prepare_downloads(target='stable')
        checker = CheckVersion.__new__(CheckVersion)
        checker.updater = self.updater
        checker.session = Mock()
        with patch('medusa.updater.version_checker.db.DBConnection') as connection:
            connection.return_value.checkDBVersion.return_value = (44, 0)
            self.assertEqual(checker.getDBcompare(), 'equal')
        checker.session.get.assert_not_called()
        self.updater.session.get.return_value.iter_content.assert_called_once()

    def test_coordinator_requires_backup_and_safety_checks(self):
        checker = CheckVersion.__new__(CheckVersion)
        checker.updater = Mock()
        checker.run_backup_if_safe = Mock(return_value=False)
        self.assertFalse(checker.update())
        checker.updater.update.assert_not_called()
        checker.run_backup_if_safe.return_value = True
        checker.updater.update.return_value = True
        self.assertTrue(checker.update())
        checker.updater.update.assert_called_once()

    def test_concurrent_update_is_rejected(self):
        checker = CheckVersion.__new__(CheckVersion)
        checker.updater = Mock()
        with _UPDATE_LOCK:
            self.assertFalse(checker.update())
        checker.updater.update.assert_not_called()

    def test_api_rejects_docker_update_and_branch_switch(self):
        self.docker.return_value = True
        handler = Mock()
        for operation in ('UPDATE', 'CHECKOUT_BRANCH'):
            handler.request.body = json.dumps({'type': operation, 'branch': 'nightly'}).encode()
            SystemHandler.post(handler, 'operation')
        self.assertEqual(handler._bad_request.call_count, 2)
        handler._update.assert_not_called()
        handler._backup.assert_not_called()

    def test_docker_can_still_report_an_available_image(self):
        handler = Mock()
        handler.request.body = b'{"type": "CHECKFORUPDATE"}'
        with patch('medusa.server.api.v2.system.CheckVersion') as checker:
            checker.return_value.check_for_new_version.return_value = False
            with patch.object(app, 'NEWEST_VERSION_STRING', 'Pull a new Docker image'):
                self.assertIs(SystemHandler.post(handler, 'operation'), handler._created.return_value)
        handler._update.assert_not_called()

    def test_failed_channel_switch_restores_the_selected_channel(self):
        handler = Mock()
        handler.request.body = b'{"type": "CHECKOUT_BRANCH", "branch": "develop"}'
        handler._update.return_value = False
        SystemHandler.post(handler, 'operation')
        self.assertEqual(app.BRANCH, 'master')

    def test_api_uses_coordinator_instead_of_direct_updater(self):
        handler = Mock()
        with patch('medusa.server.api.v2.system.CheckVersion') as checker:
            checker.return_value.update.return_value = True
            self.assertTrue(SystemHandler._update(handler))
            checker.return_value.update.assert_called_once()
            checker.return_value.updater.update.assert_not_called()


if __name__ == '__main__':
    unittest.main()
