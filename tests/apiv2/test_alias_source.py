# coding=utf-8
"""Exercise alias source status with empty and partial refresh history."""

import json
import sqlite3
from types import SimpleNamespace

from medusa import scene_exceptions

import pytest


@pytest.fixture
def refresh_history(monkeypatch):
    """Use the actual refresh query against an isolated SQLite table."""
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE scene_exceptions_refresh (list TEXT, last_refreshed INTEGER)')
    database = SimpleNamespace(select=lambda query, args: connection.execute(query, args).fetchall())
    monkeypatch.setattr(scene_exceptions.db, 'DBConnection', lambda *args: database)
    yield connection
    connection.close()


@pytest.mark.gen_test
@pytest.mark.parametrize('history', [
    [], [('custom_exceptions', 1700000000)],
    [('custom_exceptions', 1700000000), ('xem', 1700000100), ('anidb', 1700000200)],
])
@pytest.mark.parametrize('source', [None, 'local', 'xem', 'anidb'])
async def test_alias_sources_with_missing_refresh_history(
        refresh_history, http_client, create_url, auth_headers, history, source):
    """Return every requested source, preserving saved dates and zero for missing history."""
    refresh_history.executemany('INSERT INTO scene_exceptions_refresh VALUES (?, ?)', history)
    refresh_history.commit()
    saved = dict(history)
    expected = {
        'local': saved.get('custom_exceptions', 0), 'xem': saved.get('xem', 0), 'anidb': saved.get('anidb', 0),
    }
    path = '/alias-source' + ('/' + source if source else '')

    response = await http_client.fetch(create_url(path), raise_error=False, **auth_headers)

    assert response.code == 200
    data = json.loads(response.body)
    if source:
        assert data == {'id': source, 'lastRefresh': expected[source]}
    else:
        assert data == [{'id': key, 'lastRefresh': expected[key]} for key in sorted(expected)]
        assert response.headers['X-Pagination-Count'] == '3'
    assert refresh_history.execute('SELECT COUNT(*) FROM scene_exceptions_refresh').fetchone()[0] == len(history)


@pytest.mark.gen_test
@pytest.mark.parametrize('timestamp', [None, 0, 1700000000])
async def test_refresh_timestamp_field(refresh_history, http_client, create_url, auth_headers, timestamp):
    """The field endpoint keeps numeric timestamps, including the never-refreshed sentinel."""
    refresh_history.execute('INSERT INTO scene_exceptions_refresh VALUES (?, ?)', ('xem', timestamp))
    refresh_history.commit()
    response = await http_client.fetch(create_url('/alias-source/xem/lastRefresh'), **auth_headers)
    assert response.code == 200
    assert json.loads(response.body) == (timestamp or 0)


@pytest.mark.gen_test
@pytest.mark.parametrize('path,status', [('/alias-source/unknown', 404), ('/alias-source/local/unknown', 400)])
async def test_unknown_alias_resource(refresh_history, http_client, create_url, auth_headers, path, status):
    """Missing history must not hide errors for unknown sources or fields."""
    response = await http_client.fetch(create_url(path), raise_error=False, **auth_headers)
    assert response.code == status
