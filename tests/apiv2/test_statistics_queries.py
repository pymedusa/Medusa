"""Statistics aggregate in SQLite without changing status/date contracts."""
import sqlite3
from datetime import date
from types import SimpleNamespace

from medusa import app, db
from medusa.common import ARCHIVED, DOWNLOADED, FAILED, SKIPPED, SNATCHED, SNATCHED_BEST, SNATCHED_PROPER, UNAIRED, WANTED
from medusa.server.api.v2.stats import per_show_stats
from medusa.show import show as show_module

import pytest


@pytest.fixture
def statistics_database(monkeypatch):
    """Use real SQL with isolated rows and capture hydrated result sizes."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER, '
                       'airdate INTEGER, status INTEGER, file_size INTEGER)')
    connection.execute('CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, airs TEXT, network TEXT)')
    calls = []

    def select(sql, args=None):
        rows = [dict(row) for row in connection.execute(sql, args or [])]
        calls.append((sql, len(rows)))
        return rows

    database = SimpleNamespace(select=select, connection=connection, calls=calls)
    monkeypatch.setattr(db, 'DBConnection', lambda: database)
    monkeypatch.setattr(show_module, 'DBConnection', lambda: database)
    monkeypatch.setattr(app, 'showList', [
        SimpleNamespace(paused=0, status='Continuing'),
        SimpleNamespace(paused=1, status='Continuing'),
        SimpleNamespace(paused=0, status='Ended'),
    ])
    monkeypatch.setattr('medusa.server.api.v2.stats.parse_date_time', lambda airdate, airs, network: (airdate, airs, network))
    yield database
    connection.close()


def test_overall_counts_all_statuses_date_boundaries_and_empty_library(statistics_database):
    """Overall excludes failed episodes and specials, but includes future downloads."""
    database = statistics_database
    assert show_module.Show.overall_stats()['episodes'] == {'downloaded': 0, 'snatched': 0, 'total': 0}
    today = date.today().toordinal()
    episodes = [(3, 83, season, episode, airdate, status, 100)
                for season, episode in ((0, 1), (1, 0), (1, 1))
                for airdate in (1, today - 1, today, today + 1)
                for status in range(14)]
    database.connection.executemany('INSERT INTO tv_episodes VALUES (?,?,?,?,?,?,?)', episodes)
    valid = [row for row in episodes if row[2] > 0 and row[3] > 0 and row[4] > 1]
    downloaded = (DOWNLOADED, ARCHIVED)
    snatched = (SNATCHED, SNATCHED_PROPER, SNATCHED_BEST)
    expected = {'downloaded': sum(row[5] in downloaded for row in valid),
                'snatched': sum(row[5] in snatched for row in valid),
                'total': sum(row[5] in downloaded + snatched
                             or (row[4] <= today and row[5] in (SKIPPED, WANTED)) for row in valid)}
    assert show_module.Show.overall_stats() == {'episodes': expected, 'shows': {'active': 1, 'total': 3}}
    assert [count for _, count in database.calls] == [1, 1]


def test_per_show_counts_metadata_and_legacy_dates(statistics_database):
    """Keep grouped status/date semantics and isolate colliding indexer IDs."""
    database = statistics_database
    today = date.today().toordinal()
    all_episodes = []
    for indexer, first_status in ((1, WANTED), (3, DOWNLOADED), (4, UNAIRED)):
        database.connection.execute('INSERT INTO tv_shows VALUES (?,?,?,?)', (indexer, 83, '20:00', f'Network {indexer}'))
        episodes = [(indexer, 83, 1, 1, today + indexer, first_status, 11)]
        episodes += [(indexer, 83, season, episode, airdate, status, 100)
                     for season, episode in ((0, 1), (1, 0), (1, 1))
                     for airdate in (1, today - 1, today, today + 10)
                     for status in range(14)]
        all_episodes.extend(episodes)
        database.connection.executemany('INSERT INTO tv_episodes VALUES (?,?,?,?,?,?,?)', episodes)
    database.connection.execute('INSERT INTO tv_episodes VALUES (3,999,1,1,?,4,100)', (today,))
    result = per_show_stats()
    assert result['maxDownloadCount'] == 100000
    assert len(result['stats']) == 3
    for row, (indexer, first_status) in zip(result['stats'], ((1, WANTED), (3, DOWNLOADED), (4, UNAIRED))):
        episodes = [episode for episode in all_episodes if episode[0] == indexer]
        valid = [episode for episode in episodes if episode[2] > 0 and episode[3] > 0 and episode[4] > 1]
        snatched = (SNATCHED, SNATCHED_PROPER, SNATCHED_BEST)
        downloaded = (DOWNLOADED, ARCHIVED)
        assert row['indexerId'] == indexer
        assert row['seriesId'] == 83
        assert row['epSnatched'] == sum(episode[5] in snatched for episode in valid)
        assert row['epDownloaded'] == sum(episode[5] in downloaded for episode in valid)
        assert row['epTotal'] == sum(episode[5] in snatched + downloaded
                                     or (episode[4] <= today and episode[5] in (SKIPPED, WANTED, FAILED)) for episode in valid)
        assert row['seriesSize'] == sum(episode[6] for episode in episodes)
        assert row['epAirsNext'] == ((today, '20:00', f'Network {indexer}') if first_status in (UNAIRED, WANTED) else None)
        assert row['epAirsPrev'] == ((today + 10, '20:00', f'Network {indexer}') if first_status != UNAIRED else None)
    assert database.calls[0][1] == 3


def test_per_show_empty_and_large_count(statistics_database):
    """Preserve empty output and scaling beyond the minimum chart count."""
    assert per_show_stats() == {'stats': [], 'maxDownloadCount': 100000}
    today = date.today().toordinal()
    statistics_database.connection.execute("INSERT INTO tv_shows VALUES (3,83,'20:00','Network')")
    statistics_database.connection.executemany(
        'INSERT INTO tv_episodes VALUES (3,83,1,?,?,4,0)',
        [(episode, today) for episode in range(1, 1002)],
    )
    assert per_show_stats()['maxDownloadCount'] == 100100


def test_per_show_preserves_duplicate_metadata_aggregation(statistics_database):
    """Legacy duplicate show identities still produce one aggregate entry."""
    database = statistics_database
    database.connection.executemany('INSERT INTO tv_shows VALUES (3,83,?,?)', [('20:00', 'Network')] * 2)
    database.connection.execute('INSERT INTO tv_episodes VALUES (3,83,1,1,?,4,100)', (date.today().toordinal(),))
    result = per_show_stats()
    assert len(result['stats']) == 1
    assert result['stats'][0]['epDownloaded'] == 2
    assert result['stats'][0]['epTotal'] == 2
    assert result['stats'][0]['seriesSize'] == 200
