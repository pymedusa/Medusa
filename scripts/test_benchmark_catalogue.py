"""Verify real catalogue identity, artwork and completion guards without network or application startup."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from benchmark_catalogue import ROOT, isolated_directory, load_catalogue, validate_record


class RealCatalogueTests(unittest.TestCase):
    """Keep real catalogue imports complete, correctly attributed and isolated."""

    def setUp(self):
        """Prepare a minimal marked catalogue with actual-shaped source records."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        isolated_directory(self.directory, create=True)
        content = b'fixture image bytes'
        (self.directory / 'poster.jpg').write_bytes(content)
        self.record = {
            'sourceTvmazeId': 83, 'sourceShowTitle': 'The Simpsons',
            'show': {'id': 83, 'name': 'The Simpsons'},
            'episodes': [{'id': 1, 'season': 1, 'number': 1}],
            'artwork': {'poster': {'type': 'poster', 'file': 'poster.jpg', 'width': 210, 'height': 295,
                                   'sha256': hashlib.sha256(content).hexdigest()}},
        }
        self.catalogue = {'version': 1, 'complete': True, 'shows': 1,
                          'entries': [{'tvmazeId': 83, 'file': 'show.json'}]}

    def load(self):
        """Write current fixture inputs, then run real loader validation."""
        (self.directory / 'show.json').write_text(json.dumps(self.record))
        path = self.directory / 'catalogue.json'
        path.write_text(json.dumps(self.catalogue))
        return load_catalogue(path)

    def test_real_identity_and_episodes_are_preserved_without_a_fake_banner(self):
        """Missing gallery banners remain absent instead of copying a poster."""
        rows = self.load()
        self.assertEqual(rows[0]['show']['id'], 83)
        self.assertEqual(rows[0]['episodeNumbers'], [(1, 1)])
        self.assertNotIn('banner', rows[0]['artwork'])
        self.record['show']['id'] = 900000083
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            self.load()

    def test_incomplete_duplicate_and_empty_catalogues_are_rejected(self):
        """A partial fetch cannot silently replace the running library."""
        self.catalogue['complete'] = False
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.load()
        self.catalogue['complete'] = True
        self.catalogue['entries'] *= 2
        self.catalogue['shows'] = 2
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.load()
        self.catalogue.update(entries=[], shows=0)
        with self.assertRaisesRegex(ValueError, 'count mismatch'):
            self.load()

    def test_banner_type_and_artwork_checksum_must_match(self):
        """Reject portrait images presented as banners and changed cached artwork."""
        self.record['artwork']['banner'] = dict(self.record['artwork']['poster'], type='banner')
        with self.assertRaisesRegex(ValueError, 'landscape'):
            validate_record(self.record, self.directory)
        self.record['artwork'].pop('banner')
        (self.directory / 'poster.jpg').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            validate_record(self.record, self.directory)

    def test_primary_unmarked_or_repository_directories_are_rejected(self):
        """Only explicit benchmark markers authorize catalogue writes."""
        with self.assertRaisesRegex(ValueError, 'outside'):
            isolated_directory(ROOT, create=True)
        (self.directory / '.medusa-ui-benchmark.json').unlink()
        with self.assertRaises(FileNotFoundError):
            isolated_directory(self.directory, create=True)


if __name__ == '__main__':
    unittest.main()
