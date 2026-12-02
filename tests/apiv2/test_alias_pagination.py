"""Alias identity pages load bounded rows without changing filters or fallbacks."""
import sqlite3
from types import SimpleNamespace

from medusa import db

import pytest


@pytest.fixture
def alias_database(monkeypatch):
    """Provide real aliases across indexers and custom/season variants."""
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE scene_exceptions (exception_id INTEGER PRIMARY KEY, indexer INTEGER, '
                       'series_id INTEGER, title TEXT, season INTEGER, custom INTEGER)')
    connection.executemany('INSERT INTO scene_exceptions VALUES (?,?,?,?,?,?)',
                           [(number, 1 if number % 3 else 3, 83, f'Name {100 - number:03}', number % 3 - 1, number % 2)
                            for number in range(1, 101)])
    calls = []

    def select(sql, args=None):
        rows = [dict(row) for row in connection.execute(sql, args or [])]
        calls.append((sql, len(rows)))
        return rows

    database = SimpleNamespace(select=select, calls=calls)
    monkeypatch.setattr(db, 'DBConnection', lambda: database)
    yield database
    connection.close()


@pytest.mark.gen_test
@pytest.mark.parametrize('sort,expected', [
    ('id', list(range(8, 15))), ('-id', list(range(93, 86, -1))), ('name', list(range(93, 86, -1))),
])
async def test_alias_pagination_and_computed_sort_fallback(alias_database, perf_client, create_url, auth_headers, sort, expected):
    """ID pages hydrate seven rows; unsupported sorts preserve Python ordering."""
    response = await perf_client.get(create_url('/alias', sort=sort, page=2, limit=7), **auth_headers)
    assert response.status_code == 200
    assert [row['id'] for row in response.json()] == expected
    assert response.headers['X-Pagination-Count'] == '100'
    assert response.headers['X-Pagination-Total'] == '15'
    assert 'rel="previous"' in response.headers['Link']
    assert [count for _, count in alias_database.calls] == ([100] if sort == 'name' else [1, 7])


@pytest.mark.gen_test
async def test_alias_filters_empty_pages_and_identifier_paths(alias_database, perf_client, create_url, auth_headers):
    """Apply series/season/custom filters before count and retain scalar paths."""
    response = await perf_client.get(create_url('/alias', series='tvdb83', season=0, type='local', limit=2), **auth_headers)
    assert response.status_code == 200
    assert [row['id'] for row in response.json()] == [1, 7]
    assert response.headers['X-Pagination-Count'] == '17'
    assert [count for _, count in alias_database.calls] == [1, 2]
    response = await perf_client.get(create_url('/alias', series='tvmaze999', page=2), **auth_headers)
    assert response.status_code == 200
    assert response.json() == []
    assert response.headers['X-Pagination-Count'] == '0'
    response = await perf_client.get(create_url('/alias/1/name'), **auth_headers)
    assert response.status_code == 200
    assert response.json() == 'Name 099'
    response = await perf_client.get(create_url('/alias/999'), **auth_headers)
    assert response.status_code == 404
