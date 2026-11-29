"""Statistics reuse observes database writes, live settings and concurrent reads."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier, Event
from types import SimpleNamespace

from medusa import app, db, network_timezones
from medusa.server.api.v2 import stats
from medusa.show import show as show_module
from medusa.show.statistics_cache import StatisticsCache, copy_statistic_rows

import pytest

pytestmark = pytest.mark.usefixtures('real_database_classes')


@pytest.fixture
def library(tmp_path, monkeypatch):
    """Use a real temporary database, isolated caches and aggregate counters."""
    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    monkeypatch.setattr(show_module, 'overall_statistics', StatisticsCache())
    monkeypatch.setattr(stats, 'per_show_statistics', StatisticsCache(copy_value=copy_statistic_rows))
    show = SimpleNamespace(indexer=3, series_id=83, paused=0, status='Continuing', airs='20:00', network='Example')
    monkeypatch.setattr(app, 'showList', [show])
    monkeypatch.setattr(network_timezones, 'network_dict', {'Example': 'UTC'})
    database = db.DBConnection()
    today = date.today().toordinal()
    database.mass_action([
        ['CREATE TABLE tv_episodes (indexer INTEGER,showid INTEGER,season INTEGER,episode INTEGER, '
         'airdate INTEGER,status INTEGER,file_size INTEGER)'],
        ['CREATE TABLE tv_shows (indexer INTEGER,indexer_id INTEGER,airs TEXT,network TEXT)'],
        ["INSERT INTO tv_shows VALUES (3,83,'20:00','Example')"],
        ['INSERT INTO tv_episodes VALUES (3,83,1,1,?,3,100)', [today]],
        ['INSERT INTO tv_episodes VALUES (3,83,1,2,?,3,200)', [today + 1]],
    ])
    queries = []
    original = db.DBConnection._execute

    def tracked(self, query, *args, **kwargs):
        if 'SUM(' in query:
            queries.append(query)
        return original(self, query, *args, **kwargs)

    monkeypatch.setattr(db.DBConnection, '_execute', tracked)
    yield SimpleNamespace(database=database, queries=queries, show=show, today=today)
    for connection in db.db_cons.values():
        connection.close()


def read_both():
    """Read both cache families through their public functions."""
    return show_module.Show.overall_stats(), stats.per_show_stats()


def test_statistics_reuse_and_detached_results(library):
    """Repeated polls reuse two aggregates and cannot mutate cached dictionaries."""
    overall, shows = read_both()
    overall['episodes']['total'] = 999
    shows['stats'][0]['epTotal'] = 999
    shows['stats'].clear()
    overall, shows = read_both()
    assert overall['episodes']['total'] == 1
    assert shows['stats'][0]['epTotal'] == 1
    assert len(library.queries) == 2


@pytest.mark.parametrize('writer', ['action', 'batch', 'direct', 'external'])
def test_statistics_invalidate_after_every_write_path(library, writer):
    """Action, transaction, raw connection and external commits invalidate."""
    read_both()
    query = 'UPDATE tv_episodes SET status=4 WHERE episode=2'
    if writer == 'action':
        library.database.action(query)
    elif writer == 'batch':
        library.database.mass_action([[query]])
    elif writer == 'direct':
        library.database.connection.execute(query)
        library.database.connection.commit()
    else:
        with sqlite3.connect(library.database.path) as external:
            external.execute(query)
    overall, shows = read_both()
    assert overall['episodes']['downloaded'] == 1
    assert shows['stats'][0]['epDownloaded'] == 1
    assert len(library.queries) == 4
    read_both()
    assert len(library.queries) == 4


def test_rollback_does_not_publish_uncommitted_statistics(library):
    """A rollback may refresh a cache but must never expose failed writes."""
    before = read_both()
    with pytest.raises(sqlite3.OperationalError):
        library.database.mass_action([
            ['UPDATE tv_episodes SET status=4'],
            ['INSERT INTO nonexistent VALUES (1)'],
        ])
    assert read_both() == before
    assert len(library.queries) == 4


def test_date_rollover_and_in_memory_show_changes(library, monkeypatch):
    """Date, pause, status, air-time, network and show-list changes invalidate."""
    read_both()
    clock = [date.today()]

    class ClockDate(date):
        @classmethod
        def today(cls):
            return clock[0]

    monkeypatch.setattr(show_module, 'date', ClockDate)
    monkeypatch.setattr(stats, 'date', ClockDate)
    clock[0] += timedelta(days=1)
    overall, shows = read_both()
    assert overall['episodes']['total'] == 2
    assert shows['stats'][0]['epTotal'] == 2
    for field, value in [('paused', 1), ('status', 'Ended'), ('airs', '21:00'), ('network', 'Other')]:
        before = len(library.queries)
        setattr(library.show, field, value)
        overall, _ = read_both()
        assert overall['shows']['active'] == 0
        assert len(library.queries) == before + 2
    app.showList = []
    assert show_module.Show.overall_stats()['shows']['total'] == 0


def test_cached_dates_follow_network_timezone_changes(library, monkeypatch):
    """Raw ordinals stay cached; timezone-aware dates are freshly formatted."""
    first = stats.per_show_stats()['stats'][0]['epAirsNext']
    monkeypatch.setattr(network_timezones, 'network_dict', {'Example': 'America/New_York'})
    second = stats.per_show_stats()['stats'][0]['epAirsNext']
    assert first.utcoffset() == timedelta(0)
    assert second.utcoffset() == timedelta(hours=-5)
    assert len(library.queries) == 1
    library.database.action("UPDATE tv_shows SET airs='22:15'")
    third = stats.per_show_stats()['stats'][0]['epAirsNext']
    assert (third.hour, third.minute) == (22, 15)
    assert len(library.queries) == 2


def test_concurrent_first_poll_only_computes_each_aggregate_once(library):
    """Concurrent callers share a single fill, each receiving detached values."""
    barrier = Barrier(8)

    def read():
        barrier.wait()
        return read_both()

    with ThreadPoolExecutor(max_workers=8) as workers:
        results = list(workers.map(lambda _: read(), range(8)))
    assert all(result == results[0] for result in results)
    assert len({id(result[0]) for result in results}) == 8
    assert len({id(result[1]['stats']) for result in results}) == 8
    assert len(library.queries) == 2


def test_write_during_fill_is_not_retained(library):
    """Do not cache results if their input token changed while loading."""
    cache = StatisticsCache()
    calls = []

    def load():
        calls.append(True)
        result = library.database.select('SELECT status FROM tv_episodes ORDER BY episode')
        if len(calls) == 1:
            library.database.action('UPDATE tv_episodes SET status=4')
        return result

    assert cache.get(library.database, lambda: (), load)[0]['status'] == 3
    assert cache.get(library.database, lambda: (), load)[0]['status'] == 4
    assert cache.get(library.database, lambda: (), load)[0]['status'] == 4
    assert len(calls) == 2


def test_database_identity_schema_and_cache_capacity(library, tmp_path):
    """One cache slot cannot leak across paths/connections or schema changes."""
    cache = StatisticsCache()
    other = db.DBConnection('other.db')
    calls = []

    def read(database):
        return cache.get(database, lambda: (), lambda: calls.append(database.path) or {'path': database.path})

    assert read(library.database) != read(other)
    read(library.database)
    assert len(calls) == 3  # The other database displaced the one cached entry.
    before = library.database.change_token
    library.database.action('CREATE TABLE extra (id INTEGER)')
    assert library.database.change_token != before
    read(library.database)
    assert len(calls) == 4
    # Reopening the same path must not reuse a token from a closed connection.
    library.database.connection.close()
    db.db_cons.pop(library.database.path)
    replacement = db.DBConnection()
    assert replacement.change_token != before
    read(replacement)
    assert len(calls) == 5


def test_slow_snapshot_copy_does_not_block_new_cache_fill():
    """An old reader keeps a stable snapshot while a changed token is filled."""
    entered, release = Event(), Event()
    calls = []

    def copy_value(value):
        calls.append(value)
        if len(calls) == 2:
            entered.set()
            assert release.wait(5)
        return dict(value)

    cache = StatisticsCache(copy_value=copy_value)
    database = SimpleNamespace(change_token=1)
    cache.get(database, lambda: (), lambda: {'value': 1})
    with ThreadPoolExecutor(max_workers=2) as pool:
        old = pool.submit(cache.get, database, lambda: (), lambda: {'value': 99})
        try:
            assert entered.wait(5)
            database.change_token = 2
            new = pool.submit(cache.get, database, lambda: (), lambda: {'value': 2})
            assert new.result(timeout=2) == {'value': 2}
        finally:
            release.set()
        assert old.result(timeout=2) == {'value': 1}
    assert cache.get(database, lambda: (), lambda: {}) == {'value': 2}
