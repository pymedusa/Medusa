"""Exercise dated nightly discovery with GitHub bodies and transport failures."""

from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

spec = importlib.util.spec_from_file_location('nightly', Path(__file__).with_name('nightly-release.py'))
nightly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nightly)


class NightlyReleaseTests(unittest.TestCase):
    def setUp(self):
        self.commit = 'a' * 40
        self.now = datetime(2026, 12, 10, 2, 17, tzinfo=timezone.utc)
        self.tag = 'v1.2.3-nightly.20261210'
        self.previous = self.release('v1.2.3-nightly.20261209')
        self.responses = {
            'releases/tags/' + self.tag: HTTPError('url', 404, 'missing', {}, None),
            'releases?per_page=100&page=1': [self.previous],
            'commits/' + self.previous['tag_name']: {'sha': self.commit},
        }
        self.paths = []

    def release(self, tag):
        return {
            'tag_name': tag, 'draft': False, 'prerelease': True,
            'assets': [{'name': name, 'state': 'uploaded'} for name in (
                'medusa-' + tag + '.tar.gz', 'medusa-' + tag + '.zip', 'SHA256SUMS', 'attestation.jsonl')],
        }

    def fetch(self, request, **kwargs):
        path = request.full_url.split('/repos/pymedusa/Medusa/')[1]
        self.paths.append(path)
        response = self.responses[path]
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(json.dumps(response).encode())

    def check(self):
        with patch.object(nightly, 'urlopen', side_effect=self.fetch):
            return nightly.select_nightly('pymedusa/Medusa', self.commit, '1.2.3', self.now, 'test-token')

    def test_unchanged_commit_on_next_date_is_skipped(self):
        self.assertEqual(self.check(), (self.tag, False))

    def test_changed_commit_is_built(self):
        self.commit = 'b' * 40
        self.assertEqual(self.check(), (self.tag, True))

    def test_first_nightly_is_built(self):
        self.responses['releases?per_page=100&page=1'] = []
        self.assertEqual(self.check(), (self.tag, True))

    def test_same_day_published_release_is_never_overwritten(self):
        self.responses['releases/tags/' + self.tag] = self.release(self.tag)
        self.commit = 'b' * 40
        self.assertEqual(self.check(), (self.tag, False))
        self.assertEqual(self.paths, ['releases/tags/' + self.tag])

    def test_failed_draft_is_retried_then_published_commit_is_skipped(self):
        self.commit = 'b' * 40
        draft = dict(self.release(self.tag), draft=True, assets=[])
        self.responses['releases/tags/' + self.tag] = draft
        self.responses['releases?per_page=100&page=1'] = [draft, self.previous]
        self.assertEqual(self.check(), (self.tag, True))
        self.responses['releases/tags/' + self.tag] = self.release(self.tag)
        self.assertEqual(self.check(), (self.tag, False))

    def test_api_errors_do_not_trigger_builds(self):
        for status in (401, 403, 429, 500):
            with self.subTest(status=status):
                self.responses['releases/tags/' + self.tag] = HTTPError('url', status, 'failure', {}, None)
                with self.assertRaises(HTTPError):
                    self.check()

    def test_missing_previous_tag_is_an_error(self):
        self.responses['commits/' + self.previous['tag_name']] = HTTPError('url', 404, 'missing', {}, None)
        with self.assertRaises(HTTPError):
            self.check()

    def test_incomplete_published_release_is_not_overwritten(self):
        self.responses['releases/tags/' + self.tag] = dict(self.release(self.tag), assets=[])
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.check()

    def test_stable_releases_are_skipped_and_previous_nightly_can_be_off_page(self):
        self.responses['releases?per_page=100&page=1'] = [dict(self.release('v1.2.2'), prerelease=False)] * 100
        self.responses['releases?per_page=100&page=2'] = [self.previous]
        self.assertEqual(self.check(), (self.tag, False))
        self.assertIn('releases?per_page=100&page=2', self.paths)

    def test_date_uses_utc_across_year_boundary(self):
        self.now = datetime(2027, 1, 1, 0, 15, tzinfo=timezone(timedelta(hours=1)))
        expected = 'v1.2.3-nightly.20261231'
        self.responses['releases/tags/' + expected] = HTTPError('url', 404, 'missing', {}, None)
        self.responses['releases?per_page=100&page=1'] = []
        self.assertEqual(self.check(), (expected, True))

    def test_missing_timezone_is_rejected(self):
        self.now = self.now.replace(tzinfo=None)
        with self.assertRaises(ValueError):
            self.check()
