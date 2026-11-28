"""Exercise restart reuse against real isolated SQLite databases."""
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from benchmark_library import MARKER, ROOT, STATE


class BenchmarkReuseTests(unittest.TestCase):
    """Reuse must preserve library rows and keep the benchmark offline and inert."""

    @classmethod
    def setUpClass(cls):
        """Seed a small library once using the actual CLI and application schemas."""
        cls.temporary = tempfile.TemporaryDirectory(prefix='medusa-reuse-tests-')
        cls.root = Path(cls.temporary.name)
        cls.original = cls.root / 'original'
        result = cls.run_cli(cls.original)
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.initial = json.loads(result.stdout.splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        """Remove only the test-owned directories."""
        cls.temporary.cleanup()

    def setUp(self):
        """Give each test its own saved database and startup state."""
        self.directory = self.root / self._testMethodName
        shutil.copytree(self.original, self.directory)

    @staticmethod
    def run_cli(directory, *args):
        """Run without a server or any schedulers; network is blocked by the helper."""
        return subprocess.run([sys.executable, str(ROOT / 'scripts/benchmark_library.py'),
                               '--data-dir', str(directory), '--shows', '2', '--episodes-per-show', '2',
                               '--seed-only', *args], cwd=ROOT, text=True, capture_output=True, timeout=45)

    def rows(self):
        """Read every persisted show/episode value in a deterministic order."""
        with sqlite3.connect(self.directory / 'main.db') as database:
            return [database.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()
                    for table in ('tv_shows', 'tv_episodes')]

    def test_restart_preserves_rows_and_does_not_reseed(self):
        """A local metadata change must survive restarting the completed benchmark."""
        self.assertEqual(self.initial['startupMode'], 'seeded')
        with sqlite3.connect(self.directory / 'main.db') as database:
            database.execute("UPDATE tv_shows SET status = 'To Be Determined'")
            database.execute("UPDATE tv_episodes SET description = 'Preserve this metadata', airdate = ?",
                             [(date.today() + timedelta(days=365)).toordinal()])
        before = self.rows()
        result = self.run_cli(self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(report['startupMode'], 'reused')
        self.assertEqual(report['shows'], report['pausedShows'])
        self.assertEqual(report['episodes'], report['skippedEpisodes'])
        self.assertEqual(report['queuedJobs'], 0)
        self.assertEqual(report['schedulerThreadsStarted'], 0)
        self.assertEqual(report['externalNetwork'], 'blocked')
        self.assertEqual(before, self.rows())

    def test_changed_seed_requires_explicit_reseed(self):
        """Do not silently serve the old shape or overwrite it for changed options."""
        before = self.rows()
        result = self.run_cli(self.directory, '--shows', '3')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--reseed', result.stderr)
        self.assertEqual(before, self.rows())
        result = self.run_cli(self.directory, '--shows', '3', '--reseed')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual((report['startupMode'], report['shows'], report['episodes']), ('seeded', 3, 6))

    def test_cached_catalogue_metadata_never_opens_seed_files(self):
        """A completed snapshot needs only SQLite and its lightweight startup state."""
        path = self.directory / 'unavailable-catalogue.json'
        state = json.loads((self.directory / STATE).read_text())
        state['source'] = {'catalogue': str(path)}
        state['networkTimezones'] = {'Benchmark Network 2': 'America/New_York'}
        (self.directory / STATE).write_text(json.dumps(state))
        result = self.run_cli(self.directory, '--catalogue', str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        restored = json.loads((self.directory / STATE).read_text())
        self.assertEqual(restored['networkTimezones'], state['networkTimezones'])

    def test_legacy_snapshot_upgrades_without_reseeding(self):
        """Older benchmark directories gain lightweight metadata on first reuse."""
        (self.directory / STATE).unlink()
        before = self.rows()
        result = self.run_cli(self.directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout.splitlines()[-1])['startupMode'], 'reused')
        self.assertTrue((self.directory / STATE).is_file())
        self.assertEqual(before, self.rows())

    def test_unsafe_or_incomplete_libraries_are_rejected(self):
        """Never start with wanted episodes, unpaused shows or partial episode data."""
        for mutation, error in [
            ('UPDATE tv_shows SET paused = 0', 'unpaused'),
            ('UPDATE tv_episodes SET status = 999', 'not skipped'),
            ('DELETE FROM tv_episodes WHERE rowid = 1', 'incomplete'),
        ]:
            with self.subTest(mutation=mutation):
                shutil.copyfile(self.original / 'main.db', self.directory / 'main.db')
                with sqlite3.connect(self.directory / 'main.db') as database:
                    database.execute(mutation)
                result = self.run_cli(self.directory)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)

    def test_foreign_marker_and_missing_database_are_rejected(self):
        """Check ownership and completeness before application initialization."""
        original_marker = (self.directory / MARKER).read_text()
        (self.directory / MARKER).write_text(json.dumps({'repository': '/another/repository', 'isolatedBenchmarkOnly': True}))
        result = self.run_cli(self.directory)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('foreign benchmark', result.stderr)
        (self.directory / MARKER).write_text(original_marker)
        (self.directory / 'main.db').unlink()
        result = self.run_cli(self.directory)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('database is missing', result.stderr)
        self.assertFalse((self.directory / 'main.db').exists())


if __name__ == '__main__':
    unittest.main()
