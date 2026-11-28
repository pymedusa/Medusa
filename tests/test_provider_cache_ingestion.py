"""Provider ingestion resolves duplicates atomically without per-release reads."""
import sqlite3
from types import SimpleNamespace

from medusa.tv import cache as cache_module

import pytest


@pytest.fixture
def ingestion(monkeypatch):
    """Use real SQLite uniqueness and the normal cache statement builder."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE fixture (identifier TEXT UNIQUE, name TEXT, season NUMERIC, episodes TEXT, '
                       'indexerid NUMERIC, url TEXT, time NUMERIC, quality NUMERIC, release_group TEXT, '
                       'version NUMERIC, seeders NUMERIC, leechers NUMERIC, size NUMERIC, pubdate NUMERIC, '
                       'proper_tags TEXT, date_added NUMERIC, indexer NUMERIC)')
    provider = SimpleNamespace(get_id=lambda: 'fixture', _get_identifier=lambda result: result.identifier)
    cache = cache_module.Cache(provider)
    monkeypatch.setattr(cache, 'item_in_cache', lambda _: pytest.fail('Ingestion must not query each identifier'))
    parsed = SimpleNamespace(series_name='Fixture', season_number=1, episode_numbers=[1, 2], quality=1,
                             release_group='GROUP', version=1, proper_tags=['repack'],
                             series=SimpleNamespace(indexer=3, series_id=42))
    now = [100]
    monkeypatch.setattr(cache_module, 'time', lambda: now[0])
    yield cache, connection, parsed, now
    connection.close()


def release(identifier, **values):
    """Construct a provider result without network or indexer calls."""
    return SimpleNamespace(**dict(dict(identifier=identifier, name='Fixture.S01E01', url='https://fixture/item',
                                       seeders=3, leechers=2, size=100, pubdate=99), **values))


def test_new_and_existing_release_preserve_arrival_time(ingestion):
    """Updating mutable release data must retain its original date_added."""
    cache, connection, parsed, now = ingestion
    connection.execute(*cache.add_cache_entry(release('one'), parsed))
    now[0] = 200
    connection.execute(*cache.add_cache_entry(release('one', seeders=12, size=200), parsed))
    row = dict(connection.execute('SELECT * FROM fixture').fetchone())
    assert row['date_added'] == 100
    assert row['time'] == 200
    assert row['seeders'] == 12
    assert row['size'] == 200
    assert set(row['episodes'].strip('|').split('|')) == {'1', '2'}
    assert row['proper_tags'] == 'repack'


def test_duplicates_in_one_batch_do_not_lose_updates(ingestion):
    """Resolve duplicate identifiers at execution time, not statement preparation time."""
    cache, connection, parsed, _ = ingestion
    statements = [cache.add_cache_entry(release('same', seeders=count), parsed) for count in range(50)]
    with connection:
        for statement in statements:
            connection.execute(*statement)
    assert connection.execute('SELECT COUNT(*), MAX(seeders) FROM fixture').fetchone()[:] == (1, 49)


def test_existing_null_arrival_time_and_null_identifiers_are_preserved(ingestion):
    """Keep SQLite NULL uniqueness and legacy unknown arrival timestamps unchanged."""
    cache, connection, parsed, _ = ingestion
    connection.execute("INSERT INTO fixture (identifier, date_added, url) VALUES ('one', NULL, 'old')")
    connection.execute(*cache.add_cache_entry(release('one'), parsed))
    assert connection.execute("SELECT date_added FROM fixture WHERE identifier='one'").fetchone()[0] is None
    connection.execute(*cache.add_cache_entry(release(None), parsed))
    connection.execute(*cache.add_cache_entry(release(None), parsed))
    assert connection.execute('SELECT COUNT(*) FROM fixture WHERE identifier IS NULL').fetchone()[0] == 2


def test_prepared_insert_can_refresh_a_concurrently_added_identifier(ingestion):
    """Another writer between preparation and execution cannot cause a uniqueness failure."""
    cache, connection, parsed, _ = ingestion
    statement = cache.add_cache_entry(release('race', seeders=10), parsed)
    connection.execute("INSERT INTO fixture (identifier, date_added, url) VALUES ('race', 50, 'old')")
    connection.execute(*statement)
    assert connection.execute("SELECT date_added, seeders FROM fixture WHERE identifier='race'").fetchone()[:] == (50, 10)
