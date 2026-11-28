"""Cache candidate matching uses real isolated SQL, never provider requests."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa.show.show import Show
from medusa.tv.cache import Cache

import pytest

pytestmark = pytest.mark.usefixtures('real_database_classes')


@pytest.fixture
def cached_provider(monkeypatch):
    """Provide cached provider."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE fixture (identifier TEXT, indexer INTEGER, indexerid INTEGER, season INTEGER, episodes TEXT)')
    connection.executemany('INSERT INTO fixture VALUES(?,3,42,?,?)', [
        ('single', 1, '|1|'), ('multi', 1, '|1|2|'), ('unwanted', 1, '|10|'),
        ('pack1', 1, '||'), ('season2', 2, '|1|'), ('pack2', 2, '||'),
        ('other-season', 3, '|1|'),
    ])
    connection.execute("INSERT INTO fixture VALUES('other-show',3,43,1,'|1|')")
    queries = []

    def select(sql, args=()):
        """Read rows and record the query."""
        queries.append((sql, args))
        return [dict(row) for row in connection.execute(sql, args)]

    provider = SimpleNamespace(get_id=lambda: 'fixture', anime_only=False)
    provider.get_result = Mock(side_effect=lambda series, cache: SimpleNamespace(episode_number=cache['identifier']))
    cache = Cache(provider)
    cache.provider_db = SimpleNamespace(select=select)
    monkeypatch.setattr(cache, '_set_time', lambda *args: None)
    monkeypatch.setattr(Show, 'find_by_id', lambda *args: SimpleNamespace(is_anime=False))
    yield cache, provider, queries
    connection.close()


def episode(number, season=1):
    """Provide episode."""
    return SimpleNamespace(series=SimpleNamespace(indexer=3, series_id=42), season=season, episode=number)


def test_multi_episode_candidates_are_loaded_and_constructed_once(cached_provider):
    """Verify multi episode candidates are loaded and constructed once."""
    cache, provider, queries = cached_provider
    results = cache.find_episodes([episode(1), episode(2)])
    assert set(results) == {'single', 'multi', 'pack1'}
    assert len(queries) == 1
    assert provider.get_result.call_count == 3


@pytest.mark.parametrize('requested', [episode(1), [episode(1)]])
def test_single_episode_search_does_not_include_packs_or_partial_number_matches(cached_provider, requested):
    """Verify single episode search does not include packs or partial number matches."""
    cache, _, queries = cached_provider
    assert set(cache.find_episodes(requested)) == {'single', 'multi'}
    assert len(queries) == 1


def test_groups_each_requested_season_without_cross_show_or_season_results(cached_provider):
    """Verify groups each requested season without cross show or season results."""
    cache, _, queries = cached_provider
    assert set(cache.find_episodes([episode(1), episode(2), episode(1, 2)])) == {
        'single', 'multi', 'pack1', 'season2', 'pack2',
    }
    assert len(queries) == 2


def test_empty_selection_retains_all_cache_scan_semantics(cached_provider):
    """Verify empty selection retains all cache scan semantics."""
    cache, _, queries = cached_provider
    assert len(cache.find_episodes([])) == 8
    assert len(queries) == 1


def test_cache_schema_indexes_grouped_lookups_on_new_and_existing_tables(tmp_path, monkeypatch):
    """Verify cache schema indexes grouped lookups on new and existing tables."""
    from medusa import app, db
    from medusa.tv.cache import CacheDBConnection
    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    try:
        database = CacheDBConnection('fixture')
        CacheDBConnection('fixture')  # Idempotent for an already initialized provider.
        plan = database.select('EXPLAIN QUERY PLAN SELECT * FROM fixture WHERE indexer=? AND indexerid=? AND season=?', [3, 42, 1])
        assert any('idx_show_season_fixture' in row['detail'] for row in plan)
    finally:
        for connection in db.db_cons.values():
            connection.close()
