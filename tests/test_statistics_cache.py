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
    show_module.overall_statistics.close()
    stats.per_show_statistics.close()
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


def test_isolated_aggregate_does_not_hold_writer_lock(library):
    """A real long-running SQLite SELECT must not stall normal or filtered reads."""
    entered, release = Event(), Event()
    cache = StatisticsCache()

    def load(reader):
        def blocked(value):
            entered.set()
            assert release.wait(5)
            return value

        reader.connection.create_function('blocked_status', 1, blocked)
        return reader.select('SELECT SUM(blocked_status(status)) AS total FROM tv_episodes')

    with ThreadPoolExecutor(max_workers=3) as pool:
        aggregate = pool.submit(cache.get_isolated, library.database, lambda: (), load)
        try:
            assert entered.wait(5)
            ordinary = pool.submit(library.database.select, 'SELECT COUNT(*) AS count FROM tv_episodes')
            assert ordinary.result(timeout=2) == [{'count': 2}]
            filtered = pool.submit(stats.per_show_stats, 'tvmaze83')
            assert filtered.result(timeout=2)['stats'][0]['seriesId'] == 83
        finally:
            release.set()
        assert aggregate.result(timeout=5) == [{'total': 6}]
    cache.close()


def test_isolated_cache_observes_commit_after_uncommitted_fill(library):
    """A writer's COMMIT changes reader data_version, not writer total_changes."""
    cache = StatisticsCache()
    calls = []

    def read():
        return cache.get_isolated(library.database, lambda: (), lambda reader: calls.append(True) or
                                  reader.select('SELECT status FROM tv_episodes ORDER BY episode'))

    try:
        assert read()[0]['status'] == 3
        library.database.connection.execute('UPDATE tv_episodes SET status=4')
        # The separate reader sees committed rows, even after the writer has
        # changed total_changes. That old snapshot must expire on COMMIT.
        assert read()[0]['status'] == 3
        library.database.connection.commit()
        assert read()[0]['status'] == 4
        assert read()[0]['status'] == 4
        assert len(calls) == 3
        library.database.connection.execute('UPDATE tv_episodes SET status=5')
        assert read()[0]['status'] == 4
        library.database.connection.rollback()
        assert read()[0]['status'] == 4
    finally:
        cache.close()


def test_isolated_fill_does_not_cache_a_concurrent_commit(library):
    """A commit after fetching rows invalidates the fill's original token."""
    cache = StatisticsCache()
    calls = []

    def load(reader):
        calls.append(True)
        rows = reader.select('SELECT status FROM tv_episodes ORDER BY episode')
        if len(calls) == 1:
            library.database.action('UPDATE tv_episodes SET status=4')
        return rows

    try:
        assert cache.get_isolated(library.database, lambda: (), load)[0]['status'] == 3
        assert cache.get_isolated(library.database, lambda: (), load)[0]['status'] == 4
        assert cache.get_isolated(library.database, lambda: (), load)[0]['status'] == 4
        assert len(calls) == 2
    finally:
        cache.close()


def test_isolated_reader_is_read_only_bounded_and_reopens_after_close(library):
    """Readers cannot write; closing their SQLite cache also invalidates snapshots."""
    cache = StatisticsCache()
    readers = []

    def load(reader):
        readers.append(reader)
        return reader.select('SELECT status FROM tv_episodes ORDER BY episode')

    try:
        first = cache.get_isolated(library.database, lambda: (), load)
        reader = readers[0]
        connection = reader.connection
        assert reader.select('PRAGMA cache_size') == [{'cache_size': -2048}]
        with pytest.raises(sqlite3.OperationalError, match='readonly|read-only'):
            reader.action('UPDATE tv_episodes SET status=4')
        db.close_readers(library.database.path)
        assert reader.connection is None
        assert cache.get_isolated(library.database, lambda: (), load) == first
        assert readers == [reader, reader]
        assert reader.connection is not connection
        assert len(db.db_cons) == 1  # Reader connections never enter the writer registry.
    finally:
        cache.close()


def test_isolated_reader_replaces_source_and_schema(library):
    """A reopened writer and a DDL commit cannot reuse an old result token."""
    cache = StatisticsCache()
    calls = []

    def read(database):
        return cache.get_isolated(database, lambda: (), lambda reader: calls.append(reader) or
                                  reader.select('SELECT status FROM tv_episodes ORDER BY episode'))

    try:
        original = read(library.database)
        old_reader = calls[0]
        library.database.action('CREATE TABLE isolated_schema_change (value INTEGER)')
        assert read(library.database) == original
        assert len(calls) == 2
        library.database.connection.close()
        db.db_cons.pop(library.database.path)
        replacement = db.DBConnection()
        assert read(replacement) == original
        assert old_reader.connection is None
        assert calls[-1] is not old_reader
    finally:
        cache.close()


def test_isolated_reader_reopens_after_atomic_file_replacement(library, tmp_path):
    """A file replaced at the same path must not leave a reader on the old inode."""
    import os

    if os.name == 'nt':
        pytest.skip('Windows forbids replacing the open writer file; restore closes readers explicitly')
    cache = StatisticsCache()

    def read():
        return cache.get_isolated(library.database, lambda: (), lambda reader:
                                  reader.select('SELECT status FROM tv_episodes ORDER BY episode'))

    try:
        assert read()[0]['status'] == 3
        old_connection = cache._reader.connection
        replacement_path = tmp_path / 'replacement.db'
        with sqlite3.connect(replacement_path) as replacement:
            replacement.execute('CREATE TABLE tv_episodes (status INTEGER, episode INTEGER)')
            replacement.execute('INSERT INTO tv_episodes VALUES (9, 1)')
        os.replace(replacement_path, library.database.path)
        assert read() == [{'status': 9}]
        assert cache._reader.connection is not old_connection
    finally:
        cache.close()


def test_isolated_cache_closes_displaced_database_reader(library):
    """Changing paths retains one reader per cache instead of growing a pool."""
    cache = StatisticsCache()
    other = db.DBConnection('other-stats.db')
    other.action('CREATE TABLE tv_episodes (status INTEGER)')
    other.action('INSERT INTO tv_episodes VALUES (9)')

    def read(database):
        return cache.get_isolated(database, lambda: (), lambda reader: reader.select('SELECT status FROM tv_episodes'))

    try:
        assert read(library.database)[0]['status'] == 3
        first = cache._reader
        assert read(other) == [{'status': 9}]
        second = cache._reader
        assert first.connection is None
        assert read(library.database)[0]['status'] == 3
        assert second.connection is None
    finally:
        cache.close()


def test_migration_closes_reader_before_changing_schema(library, monkeypatch):
    """The migration entry point drains readers before backup/schema operations."""
    reader = db.ReadOnlyDBConnection(library.database)
    reader.select('SELECT status FROM tv_episodes')
    calls = []

    def migrate(connection, schema):
        assert reader.connection is None
        calls.append(connection)

    monkeypatch.setattr(db, '_processUpgrade', migrate)
    db.upgradeDatabase(library.database, object)
    assert calls == [library.database]
