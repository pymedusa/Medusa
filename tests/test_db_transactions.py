"""Real temporary SQLite regressions for transaction failures and retries."""
import sqlite3

from medusa import app, db
import pytest


@pytest.fixture
def database(tmp_path, monkeypatch):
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
    class BrokenConnection:
        def cursor(self):
            raise sqlite3.OperationalError(message)

        def rollback(self):
            pass

    monkeypatch.setattr(database, 'connection', BrokenConnection())
    with pytest.raises(sqlite3.OperationalError, match=message):
        database.select('SELECT * FROM records')


def test_batch_integrity_error_rolls_back_all_changes(database):
    with pytest.raises(sqlite3.IntegrityError):
        database.mass_action([
            ['INSERT INTO records VALUES (?, ?)', [1, 'first']],
            ['INSERT INTO records VALUES (?, ?)', [1, 'duplicate']],
        ])
    assert database.select('SELECT * FROM records') == []
    assert not database.connection.in_transaction


def test_failed_schema_batch_rolls_back_ddl(database):
    with pytest.raises(sqlite3.OperationalError):
        database.mass_action([
            ['CREATE TABLE temporary_migration (id INTEGER)'],
            ['INSERT INTO missing_table VALUES (1)'],
        ])
    assert not database.hasTable('temporary_migration')


def test_commit_retry_rolls_back_before_reexecuting_write(database, monkeypatch):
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
