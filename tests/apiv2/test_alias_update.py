# coding=utf-8
"""Alias updates must count their own changes on the shared database connection."""
import json
import sqlite3
from types import SimpleNamespace

from medusa.server.api.v2 import alias

import pytest


@pytest.mark.gen_test
@pytest.mark.parametrize('exists', [True, False])
@pytest.mark.parametrize('other_write', [True, False])
async def test_alias_update_ignores_unrelated_database_writes(
        monkeypatch, http_client, create_url, auth_headers, exists, other_write):
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.execute('CREATE TABLE scene_exceptions (exception_id INTEGER PRIMARY KEY, indexer, series_id, title, season, custom)')
    connection.execute('CREATE TABLE unrelated (value INTEGER)')
    if exists:
        connection.execute("INSERT INTO scene_exceptions VALUES (42, 1, 301824, 'Old', -1, 1)")

    def action(query, args):
        cursor = connection.execute(query, args)
        # A scheduler can write through the shared connection after this UPDATE.
        if other_write:
            connection.execute('INSERT INTO unrelated VALUES (1)')
        return cursor

    monkeypatch.setattr(alias.db, 'DBConnection', lambda: SimpleNamespace(connection=connection, action=action))
    try:
        response = await http_client.fetch(create_url('/alias/42'), method='PUT', raise_error=False,
                                           body=json.dumps({'id': 42, 'series': 'tvdb301824', 'name': 'New', 'type': 'local'}),
                                           **auth_headers)
        assert response.code == (204 if exists else 404)
        assert connection.execute('SELECT title FROM scene_exceptions').fetchall() == ([('New',)] if exists else [])
    finally:
        connection.close()
