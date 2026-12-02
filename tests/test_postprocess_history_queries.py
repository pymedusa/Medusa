"""Background SQL behavior against an isolated SQLite database, without workers."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import common
from medusa.search import core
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


@pytest.fixture
def history_database(database, monkeypatch):
    database.connection.execute('''CREATE TABLE history (indexer_id INTEGER, showid INTEGER,
        season INTEGER, episode INTEGER, action INTEGER, quality INTEGER,
        info_hash TEXT, resource TEXT, date TEXT)''')
    monkeypatch.setattr(core.db, 'DBConnection', lambda: database)
    return database


def test_already_processed_reads_only_latest_matching_download(history_database):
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
