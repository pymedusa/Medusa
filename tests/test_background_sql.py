"""Background SQL behavior against an isolated SQLite database, without workers."""
import datetime
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import common
from medusa.search import core
from medusa.schedulers import episode_updater
import pytest


class Database:
    def __init__(self):
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        self.reads = []
        self.connection.executescript('''
            CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, paused INTEGER, airdate_offset INTEGER);
            CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER,
                airdate INTEGER, status INTEGER, quality INTEGER, manually_searched INTEGER);
        ''')

    def select(self, sql, args=()):
        rows = [dict(row) for row in self.connection.execute(sql, args)]
        self.reads.append((sql, args, rows))
        return rows


@pytest.fixture
def database():
    database = Database()
    yield database
    database.connection.close()


def test_daily_search_filters_only_ineligible_statuses_in_sql(database, monkeypatch):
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
    database.connection.execute('INSERT INTO tv_shows VALUES (3,42,1,0)')
    database.connection.executemany('INSERT INTO tv_episodes VALUES(?,?,1,1,100,?,0,0)',
                                    [(3,42,common.UNAIRED), (3,43,common.UNAIRED)])
    monkeypatch.setattr(episode_updater, 'DBConnection', lambda: database)
    monkeypatch.setattr(episode_updater, 'network_dict', {'fixture': 'UTC'})
    find = Mock(side_effect=AssertionError('Paused/orphaned shows must not hydrate or refresh caches'))
    monkeypatch.setattr(episode_updater.Show, 'find_by_id', find)
    episode_updater.EpisodeUpdater().run()
    assert database.reads[-1][2] == []
    find.assert_not_called()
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
