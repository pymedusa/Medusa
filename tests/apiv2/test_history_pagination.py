"""History pagination bounds Python hydration while retaining complete groups."""
import json
import sqlite3
from collections import OrderedDict
from types import SimpleNamespace

from medusa import db
from medusa.server.api.v2.history import read_history_page
from medusa.tv.series import Series

import pytest


@pytest.fixture
def history_database(monkeypatch):
    """Provide real SQLite events, including ties, invalid group keys and qualities."""
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE history (date INTEGER, action INTEGER, quality INTEGER, provider TEXT, '
                       'version INTEGER, resource TEXT, size INTEGER, proper_tags TEXT, indexer_id INTEGER, '
                       'showid INTEGER, season INTEGER, episode INTEGER, manually_searched INTEGER, '
                       'info_hash TEXT, provider_type TEXT, client_status INTEGER, part_of_batch INTEGER)')
    records = []
    for number in range(180):
        # Repeated/interleaved episodes ensure a page of groups is not a page of events.
        records.append((20261128000000 + number // 2, 4, 1 if number % 5 else 4, 'release-group',
                        -1, f'/releases/release-{number}.mkv', number * 1024 ** 2, '',
                        3 if number % 11 else 1, 83, 1 if number % 17 else 0, number % 3 + 1,
                        0, '', 'torrent', None, 0))
    connection.executemany('INSERT INTO history VALUES (' + ','.join('?' for _ in records[0]) + ')', records)
    calls = []

    def select(sql, args=None):
        result = [dict(row) for row in connection.execute(sql, args or [])]
        calls.append((sql, args, len(result)))
        return result

    def mass_action(statements, fetchall=False):
        with connection:
            return [select(sql, args) for sql, args in statements]

    database = SimpleNamespace(select=select, mass_action=mass_action, connection=connection, calls=calls)
    monkeypatch.setattr(db, 'DBConnection', lambda *args, **kwargs: database)
    monkeypatch.setattr(Series, 'find_by_identifier', lambda identifier: SimpleNamespace(title='Fixture show'))
    yield database
    connection.close()


def reference_page(database, sql_from, args, ordering, page, limit, compact, cap):
    """Model the previous materialize/group/slice contract for differential checks."""
    sql = 'SELECT rowid, *' + sql_from + ' ORDER BY ' + ordering
    if cap not in (None, ''):
        sql += ' LIMIT ?'
        args = args + [cap]
    items = [dict(row) for row in database.connection.execute(sql, args)]
    start = (page - 1) * limit
    if not compact:
        return items[start:start + limit], len(items)
    grouped = OrderedDict()
    for item in items:
        if all(item[key] for key in ('indexer_id', 'showid', 'season', 'episode')):
            key = tuple(item[key] for key in ('indexer_id', 'showid', 'season', 'episode', 'quality'))
            grouped.setdefault(key, []).append(item)
    return [item for group in list(grouped.values())[start:start + limit] for item in group], len(grouped)


@pytest.mark.parametrize('compact', [False, True])
@pytest.mark.parametrize('ordering', ['rowid ASC', 'date DESC, rowid ASC', 'quality ASC, rowid ASC', 'size DESC, rowid ASC'])
@pytest.mark.parametrize('cap', [None, '', 0, 11, -1])
def test_history_sql_pages_match_original_groups_and_order(history_database, compact, ordering, cap):
    """Keep total caps, first-event group order, ties and every selected event."""
    for page in (1, 2, 99):
        args = [3]
        sql_from = ' FROM history WHERE indexer_id = ?'
        expected = reference_page(history_database, sql_from, args, ordering, page, 2, compact, cap)
        actual = read_history_page(history_database, sql_from, args, ordering, page, 2, compact, cap)
        assert actual == expected
        assert history_database.calls[-1][2] <= max(1, len(expected[0]))


@pytest.mark.gen_test
async def test_detailed_history_hydrates_only_requested_events(history_database, perf_client, create_url, auth_headers):
    """Keep API fields/filtering/headers while loading one count and one page."""
    filters = {'columnFilters': {'statusName': 4, 'resource': 'release-1', 'size': '> 100'}}
    response = await perf_client.get(create_url('/history'), params={
        'page': 2, 'limit': 3, 'sort': json.dumps([{'field': 'actionDate', 'type': 'desc'}]),
        'filter': json.dumps(filters),
    }, **auth_headers)
    assert response.status_code == 200
    expected = history_database.connection.execute(
        'SELECT rowid FROM history WHERE action=4 AND resource LIKE ? AND size>? ORDER BY date DESC,rowid ASC LIMIT 3 OFFSET 3',
        ['%release-1%', 100 * 1024 ** 2],
    ).fetchall()
    assert [row['id'] for row in response.json()] == [row[0] for row in expected]
    assert [call[2] for call in history_database.calls] == [1, 3]
    assert response.headers['X-Pagination-Page'] == '2'
    assert response.headers['X-Pagination-Limit'] == '3'
    assert response.headers['X-Pagination-Count'] == '79'
    assert 'rel="next"' in response.headers['Link']
    assert response.json()[0]['showTitle'] == 'Fixture show'


@pytest.mark.gen_test
async def test_compact_history_does_not_truncate_group_events(history_database, perf_client, create_url, auth_headers):
    """A two-group page contains all matching events in those two groups."""
    response = await perf_client.get(create_url('/history', compact='true', page=2, limit=2), **auth_headers)
    assert response.status_code == 200
    expected, count = reference_page(history_database, ' FROM history', [], 'rowid ASC', 2, 2, True, None)
    assert len(response.json()) == 2
    assert [row['id'] for group in response.json() for row in group['rows']] == [item['rowid'] for item in expected]
    assert sum(len(group['rows']) for group in response.json()) > 2
    assert response.headers['X-Pagination-Count'] == str(count)
    assert [call[2] for call in history_database.calls] == [1, len(expected)]


@pytest.mark.gen_test
async def test_history_show_filter_empty_and_last_contract(history_database, perf_client, create_url, auth_headers):
    """Keep show filtering, last-event lookup and empty response behavior."""
    response = await perf_client.get(create_url('/history/tvmaze999', limit=5), **auth_headers)
    assert response.status_code == 200
    assert response.json() == []
    assert response.headers['X-Pagination-Count'] == '0'
    assert len(history_database.calls) == 2
    response = await perf_client.get(create_url('/history', last='true'), **auth_headers)
    assert response.status_code == 200
    assert response.json()['date'] == 20261128000089


@pytest.mark.parametrize('key', ['indexer_id', 'showid', 'season', 'episode'])
def test_compact_history_excludes_empty_identity_fields(history_database, key):
    """Skip empty strings in numeric-affinity columns before grouping and paging."""
    history_database.connection.execute(f"UPDATE history SET {key} = '' WHERE rowid = 2")
    expected = reference_page(history_database, ' FROM history', [], 'rowid ASC', 1, 1, True, None)
    actual = read_history_page(history_database, ' FROM history', [], 'rowid ASC', 1, 1, True)
    assert actual == expected


@pytest.mark.parametrize('compact', [False, True])
def test_history_count_and_rows_share_a_snapshot(tmp_path, monkeypatch, real_database_classes, compact):
    """A concurrent deletion cannot split the count from the returned page."""
    from medusa import app
    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    database = db.DBConnection('history-snapshot.db')
    database.select('PRAGMA journal_mode=WAL')
    database.action('CREATE TABLE history (indexer_id NUMERIC, showid NUMERIC, season NUMERIC, episode NUMERIC, quality NUMERIC)')
    database.action('INSERT INTO history VALUES (3,83,1,2,1)')
    writer = sqlite3.connect(database.path)
    original = database._execute

    def delete_after_count(sql, *args, **kwargs):
        result = original(sql, *args, **kwargs)
        if 'COUNT(*) AS total' in sql:
            writer.execute('DELETE FROM history')
            writer.commit()
        return result

    monkeypatch.setattr(database, '_execute', delete_after_count)
    try:
        rows, count = read_history_page(database, ' FROM history', [], 'rowid ASC', 1, 1, compact)
        assert count == 1
        assert len(rows) == 1
        assert rows[0]['episode'] == 2
        assert database.select('SELECT * FROM history') == []
    finally:
        writer.close()
        database.connection.close()
