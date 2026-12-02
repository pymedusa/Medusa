"""Real temporary SQLite regressions for transaction failures and retries."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from medusa import app, db

import pytest


pytestmark = pytest.mark.usefixtures('real_database_classes')


@pytest.fixture
def database(tmp_path, monkeypatch):
    """Create a temporary database and close every isolated connection."""
    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    monkeypatch.setattr(db.time, 'sleep', lambda _: None)
    connection = db.DBConnection('transactions.db')
    connection.action('CREATE TABLE records (id INTEGER PRIMARY KEY, value TEXT)')
    yield connection
    for connection in db.db_cons.values():
        connection.close()


def test_batch_replays_generator_after_partial_failure(database, monkeypatch):
    """Batch replays generator after partial failure."""
    original = database._execute
    failed = False

    def fail_second_once(query, args=None, **kwargs):
        nonlocal failed
        if args == [2, 'second'] and not failed:
            failed = True
            raise sqlite3.OperationalError('database is locked')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_second_once)
    database.mass_action((['INSERT INTO records VALUES (?, ?)', [number, value]]
                          for number, value in [(1, 'first'), (2, 'second')]))
    assert database.select('SELECT * FROM records ORDER BY id') == [
        {'id': 1, 'value': 'first'}, {'id': 2, 'value': 'second'}]


@pytest.mark.parametrize('message', ['database is locked', 'unable to open database file',
                                     'database or disk is full'])
def test_operational_errors_propagate_without_false_success(database, monkeypatch, message):
    """Operational errors propagate without false success."""
    class BrokenConnection:
        def cursor(self):
            raise sqlite3.OperationalError(message)

        def rollback(self):
            pass

    monkeypatch.setattr(database, 'connection', BrokenConnection())
    with pytest.raises(sqlite3.OperationalError, match=message):
        database.select('SELECT * FROM records')


def test_batch_integrity_error_rolls_back_all_changes(database):
    """Batch integrity error rolls back all changes."""
    with pytest.raises(sqlite3.IntegrityError):
        database.mass_action([
            ['INSERT INTO records VALUES (?, ?)', [1, 'first']],
            ['INSERT INTO records VALUES (?, ?)', [1, 'duplicate']],
        ])
    assert database.select('SELECT * FROM records') == []
    assert not database.connection.in_transaction


def test_failed_schema_batch_rolls_back_ddl(database):
    """Failed schema batch rolls back ddl."""
    with pytest.raises(sqlite3.OperationalError):
        database.mass_action([
            ['CREATE TABLE temporary_migration (id INTEGER)'],
            ['INSERT INTO missing_table VALUES (1)'],
        ])
    assert not database.hasTable('temporary_migration')


def test_commit_retry_rolls_back_before_reexecuting_write(database, monkeypatch):
    """Commit retry rolls back before reexecuting write."""
    original = database.connection

    class FailCommitOnce:
        failed = False

        def __getattr__(self, name):
            return getattr(original, name)

        def commit(self):
            if not self.failed:
                self.failed = True
                raise sqlite3.OperationalError('database is locked')
            return original.commit()

    monkeypatch.setattr(database, 'connection', FailCommitOnce())
    database.action('INSERT INTO records VALUES (?, ?)', [1, 'one'])
    assert database.select('SELECT * FROM records') == [{'id': 1, 'value': 'one'}]


def test_concurrent_upserts_do_not_duplicate_unconstrained_keys(database):
    """Concurrent upserts do not duplicate unconstrained keys."""
    database.action('CREATE TABLE legacy (series INTEGER, value INTEGER)')
    with ThreadPoolExecutor(max_workers=8) as workers:
        list(workers.map(lambda value: database.upsert('legacy', {'value': value}, {'series': 83}), range(100)))
    rows = database.select('SELECT * FROM legacy')
    assert len(rows) == 1
    assert rows[0]['series'] == 83
    assert rows[0]['value'] in range(100)


def test_upsert_uses_one_commit_and_preserves_existing_row(database):
    """Upsert uses one commit and preserves existing row."""
    statements = []
    database.connection.set_trace_callback(statements.append)
    database.upsert('records', {'value': 'inserted'}, {'id': 1})
    assert statements.count('COMMIT') == 1
    statements.clear()
    database.upsert('records', {'value': 'updated'}, {'id': 1})
    assert statements.count('COMMIT') == 1
    assert not any(statement.startswith('INSERT') for statement in statements)
    assert database.select('SELECT * FROM records') == [{'id': 1, 'value': 'updated'}]


def test_upsert_retries_whole_operation_after_insert_failure(database, monkeypatch):
    """Upsert retries whole operation after insert failure."""
    original = database._execute
    failed = False

    def fail_insert_once(query, args=None, **kwargs):
        nonlocal failed
        if query.startswith('INSERT') and not failed:
            failed = True
            raise sqlite3.OperationalError('database is locked')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_insert_once)
    database.upsert('records', {'value': 'inserted'}, {'id': 1})
    assert database.select('SELECT * FROM records') == [{'id': 1, 'value': 'inserted'}]


def test_connection_identity_includes_suffix_and_directory(database, tmp_path, monkeypatch):
    """Connection identity includes suffix and directory."""
    suffixed = db.DBConnection('transactions.db', suffix='backup')
    assert not suffixed.hasTable('records')
    other_directory = tmp_path / 'other'
    other_directory.mkdir()
    monkeypatch.setattr(app, 'DATA_DIR', str(other_directory))
    different = db.DBConnection('transactions.db')
    assert not different.hasTable('records')
    assert database.hasTable('records')
    assert database.path == str(tmp_path / 'transactions.db')
    assert len(db.db_cons) == 3


def test_concurrent_first_use_shares_one_connection_and_lock(database):
    """Concurrent first use shares one connection and lock."""
    with ThreadPoolExecutor(max_workers=8) as workers:
        connections = list(workers.map(lambda _: db.DBConnection('new.db'), range(32)))
    assert len({id(connection.connection) for connection in connections}) == 1
    assert len({id(db.db_locks[connection._db_key]) for connection in connections}) == 1
    assert len(db.db_cons) == 2


def test_connection_failure_is_not_cached(database, monkeypatch):
    """Connection failure is not cached."""
    def fail_connect(*args, **kwargs):
        raise sqlite3.OperationalError('unable to open database file')

    monkeypatch.setattr(db.sqlite3, 'connect', fail_connect)
    with pytest.raises(sqlite3.OperationalError):
        db.DBConnection('unavailable.db')
    assert len(db.db_cons) == len(db.db_locks) == 1
