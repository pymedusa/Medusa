"""Background SQL behavior against an isolated SQLite database, without workers."""
import datetime
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import common
from medusa.schedulers import episode_updater
from medusa.search import core

import pytest


class Database:
    """Isolated SQLite fixture with query and transaction tracking."""

    def __init__(self):
        """Create an isolated database fixture."""
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        self.reads = []
        self.connection.executescript("""
            CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, paused INTEGER, airdate_offset INTEGER);
            CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER,
                airdate INTEGER, status INTEGER, quality INTEGER, manually_searched INTEGER);
        """)

    def select(self, sql, args=()):
        """Read rows and record the query."""
        rows = [dict(row) for row in self.connection.execute(sql, args)]
        self.reads.append((sql, args, rows))
        return rows


@pytest.fixture
def database():
    """Provide database."""
    database = Database()
    yield database
    database.connection.close()


def test_daily_search_filters_only_ineligible_statuses_in_sql(database, monkeypatch):
    """Verify daily search filters only ineligible statuses in sql."""
    statuses = [common.WANTED, common.DOWNLOADED, common.SNATCHED,
                common.SNATCHED_PROPER, common.SNATCHED_BEST,
                common.SKIPPED, common.IGNORED, common.ARCHIVED, common.UNAIRED, common.FAILED]
    show = SimpleNamespace(indexer=3, series_id=42, name='Fixture',
                           current_qualities=([common.Quality.SDTV], [common.Quality.HDTV]),
                           get_episode=Mock(side_effect=lambda season, episode: SimpleNamespace(episode=episode)))
    for number, status in enumerate(statuses, 1):
        database.connection.execute('INSERT INTO tv_episodes VALUES(3,42,1,?,100,?,?,0)',
                                    (number, status, common.Quality.SDTV))
    # NULL manual flag is legacy false; explicit manual finality must be retained.
    database.connection.execute('INSERT INTO tv_episodes VALUES(3,42,1,20,100,?,0,NULL)', (common.WANTED,))
    database.connection.execute('INSERT INTO tv_episodes VALUES(3,42,1,21,100,?,0,1)', (common.WANTED,))
    monkeypatch.setattr(core.db, 'DBConnection', lambda: database)
    results = core.wanted_episodes(show, datetime.date.fromordinal(1))
    assert {episode.episode for episode in results} == {1, 2, 3, 4, 5, 20}
    assert len(database.reads) == 1
    assert len(database.reads[0][2]) == 6  # Rejected statuses never materialize in Python.


def test_episode_scheduler_excludes_paused_or_orphaned_rows_before_hydration(database, monkeypatch):
    """Verify episode scheduler excludes paused or orphaned rows before hydration."""
    database.connection.execute('INSERT INTO tv_shows VALUES (3,42,1,0)')
    database.connection.executemany('INSERT INTO tv_episodes VALUES(?,?,1,1,100,?,0,0)',
                                    [(3, 42, common.UNAIRED), (3, 43, common.UNAIRED)])
    monkeypatch.setattr(episode_updater, 'DBConnection', lambda: database)
    monkeypatch.setattr(episode_updater, 'network_dict', {'fixture': 'UTC'})
    find = Mock(side_effect=AssertionError('Paused/orphaned shows must not hydrate or refresh caches'))
    monkeypatch.setattr(episode_updater.Show, 'find_by_id', find)
    episode_updater.EpisodeUpdater().run()
    assert database.reads[-1][2] == []
    find.assert_not_called()


@pytest.fixture
def history_database(database, monkeypatch):
    """Provide history database."""
    database.connection.execute("""CREATE TABLE history (indexer_id INTEGER, showid INTEGER,
        season INTEGER, episode INTEGER, action INTEGER, quality INTEGER,
        info_hash TEXT, resource TEXT, date TEXT)""")
    monkeypatch.setattr(core.db, 'DBConnection', lambda: database)
    return database


def test_already_processed_reads_only_latest_matching_download(history_database):
    """Verify already processed reads only latest matching download."""
    from medusa.process_tv import ProcessResult
    database = history_database
    database.connection.executemany('INSERT INTO history VALUES(3,42,1,?, ?,0,NULL,?,?)', [
        (1, common.DOWNLOADED, '/old/episode.mkv', '20200101'),
        (2, common.DOWNLOADED, '/new/episode.mkv', '20220101'),
    ])
    # Only the latest match was manually re-snatched, so reprocessing is allowed.
    database.connection.execute('INSERT INTO tv_episodes VALUES(3,42,1,2,100,?,0,1)', (common.SNATCHED,))
    result = ProcessResult('/fixture/downloads', process_method='copy')
    assert not result.already_postprocessed('episode.mkv')
    assert len(database.reads[0][2]) == 1
    assert database.reads[0][2][0]['episode'] == 2


@pytest.mark.parametrize('latest_download,expected', [('episode.mkv', False), ('different.mkv', True)])
def test_priority_uses_latest_snatch_and_download_only(history_database, latest_download, expected):
    """Verify priority uses latest snatch and download only."""
    from medusa.post_processor import PostProcessor
    database = history_database
    database.connection.execute('INSERT INTO tv_episodes VALUES(3,42,1,1,100,?,?,1)',
                                (common.SNATCHED, common.Quality.HDTV))
    database.connection.executemany('INSERT INTO history VALUES(3,42,1,1,?,?,?,?,?)', [
        (common.SNATCHED, common.Quality.SDTV, 'old', 'old', '20200101'),
        (common.SNATCHED, common.Quality.HDTV, 'latest', 'new', '20220101'),
        (common.DOWNLOADED, common.Quality.HDTV, None, 'older.mkv', '20200101'),
        (common.DOWNLOADED, common.Quality.HDTV, None, latest_download, '20220101'),
    ])
    result = PostProcessor('/fixture/episode.mkv', process_method='copy')
    result._priority_from_history(SimpleNamespace(indexer=3, series_id=42), 1, [1], common.Quality.HDTV)
    assert result.in_history is expected
    assert result.info_hash == 'latest'
    assert result.manually_searched
    assert [len(rows) for sql, args, rows in database.reads if 'FROM history' in sql] == [1, 1]


@pytest.mark.parametrize('paused', [0, None])
def test_episode_scheduler_includes_legacy_unpaused_rows(database, monkeypatch, paused):
    """A NULL pause flag is normalized to false when loading a series."""
    database.connection.execute('INSERT INTO tv_shows VALUES (3,42,?,0)', [paused])
    database.connection.execute('INSERT INTO tv_episodes VALUES(3,42,1,1,100,?,0,0)', [common.UNAIRED])
    monkeypatch.setattr(episode_updater, 'DBConnection', lambda: database)
    monkeypatch.setattr(episode_updater, 'network_dict', {'fixture': 'UTC'})
    find = Mock(return_value=None)
    monkeypatch.setattr(episode_updater.Show, 'find_by_id', find)
    episode_updater.EpisodeUpdater().run()
    assert len(database.reads[-1][2]) == 1
    find.assert_called_once()
