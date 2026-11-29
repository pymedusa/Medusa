"""Standard-library safety checks: python -m unittest discover -s scripts -p 'test_benchmark_*.py'."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from benchmark_fixture import episode_numbers, fetch, load_fixture

from benchmark_library import allows_benchmark_read, offline_only


class BenchmarkFixtureTests(unittest.TestCase):
    """Reject mismatched metadata/artwork and keep benchmark actions/network disabled."""

    def setUp(self):
        """Build a temporary fixture without downloaded data."""
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.asset = b'local test image bytes'
        self.fixture = {
            'version': 1, 'identity': {'name': 'Fixture Show', 'tvdbId': 123},
            'show': {'id': 456, 'name': 'Fixture Show', 'externals': {'thetvdb': 123}},
            'episodes': [{'id': 10, 'season': 1, 'number': 1}],
            'artwork': {kind: {'type': kind, 'file': f'{kind}.jpg',
                               'sha256': hashlib.sha256(self.asset).hexdigest()}
                        for kind in ('poster', 'banner')},
        }
        for kind in ('poster', 'banner'):
            (self.root / f'{kind}.jpg').write_bytes(self.asset)

    def load(self):
        """Validate the current fixture."""
        path = self.root / 'fixture.json'
        path.write_text(json.dumps(self.fixture))
        return load_fixture(path)

    def test_fixture_identity_is_verified_before_import(self):
        """Reject a mismatched show identity."""
        self.assertEqual(self.load()['episodeNumbers'], [(1, 1)])
        self.fixture['show']['externals']['thetvdb'] = 999
        with self.assertRaisesRegex(ValueError, 'TVDB identity'):
            self.load()

    def test_artwork_tampering_and_path_escape_are_rejected(self):
        """Constrain local artwork paths and contents."""
        (self.root / 'banner.jpg').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            self.load()
        self.fixture['artwork']['banner']['file'] = '../banner.jpg'
        with self.assertRaisesRegex(ValueError, 'stay beside'):
            self.load()

    def test_specials_keep_stable_slots_and_regular_numbering(self):
        """Keep specials deterministic without colliding with regular episodes."""
        episodes = [{'id': 30, 'season': 5, 'number': None},
                    {'id': 20, 'season': 2, 'number': None},
                    {'id': 10, 'season': 1, 'number': 1}]
        self.assertEqual(episode_numbers(episodes), [(0, 2), (0, 1), (1, 1)])
        self.assertEqual(episode_numbers(episodes[::-1]), [(1, 1), (0, 1), (0, 2)])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            episode_numbers([episodes[2], dict(episodes[2], id=11)])

    def test_writes_and_external_connections_remain_blocked(self):
        """Fixture support must not expand benchmark network/action permissions."""
        for path in ('/home/pauseShow', '/home/setStatus', '/api/key/', '/api/v1/key', '/api/v2/search'):
            self.assertFalse(allows_benchmark_read(path), path)
        self.assertTrue(allows_benchmark_read('/api/v2/series/tvmaze83/episodes'))
        for path in ('/docs', '/docs/', '/docs/oauth2-redirect', '/redoc', '/openapi.json'):
            self.assertTrue(allows_benchmark_read(path), path)
        self.assertFalse(allows_benchmark_read('/docs/other-action'))
        with self.assertRaises(OSError):
            offline_only('socket.connect', (None, ('8.8.8.8', 443)))
        offline_only('socket.connect', (None, ('127.0.0.1', 8083)))
        with self.assertRaises(ValueError):
            fetch('http://api.tvmaze.com/shows/83')
        with self.assertRaises(ValueError):
            fetch('https://unrelated.example/shows/83')


if __name__ == '__main__':
    unittest.main()
