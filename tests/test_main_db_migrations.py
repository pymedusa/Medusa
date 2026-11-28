"""Isolated migration and multi-indexer correctness regressions."""
import sqlite3

from medusa import app, db
from medusa.databases import main_db

import pytest

pytestmark = pytest.mark.usefixtures('real_database_classes')


@pytest.fixture
def database(tmp_path, monkeypatch):
    """Create a temporary database and close every isolated connection."""
    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    connection = db.DBConnection('migration.db')
    connection.mass_action([
        ['CREATE TABLE db_version (db_version INTEGER, db_minor_version INTEGER)'],
        ['INSERT INTO db_version VALUES (44, 19)'],
        ['CREATE TABLE tv_shows (show_id INTEGER PRIMARY KEY, indexer INTEGER, indexer_id INTEGER)'],
        ['CREATE TABLE tv_episodes (episode_id INTEGER PRIMARY KEY, indexer INTEGER, showid INTEGER, '
         'season INTEGER, episode INTEGER, airdate INTEGER, location TEXT)'],
        ['CREATE TABLE xem_refresh (xem_refresh_id INTEGER PRIMARY KEY, indexer INTEGER, indexer_id INTEGER, last_refreshed INTEGER)'],
        ['CREATE TABLE scene_numbering (indexer TEXT, indexer_id INTEGER, season INTEGER, episode INTEGER, '
         'scene_season INTEGER, scene_episode INTEGER, absolute_number NUMERIC, scene_absolute_number NUMERIC, '
         'PRIMARY KEY(indexer_id, season, episode))'],
    ])
    monkeypatch.setattr(main_db.utils, 'backup_database', lambda path, version: None)
    yield connection
    for connection in db.db_cons.values():
        connection.close()


def test_orphan_detection_uses_both_indexer_and_series_identity(database):
    """Orphan detection uses both indexer and series identity."""
    database.mass_action([
        ['INSERT INTO tv_shows VALUES (1, 1, 83)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid) VALUES (1,1,83)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid) VALUES (2,3,83)'],
    ])
    main_db.MainSanityCheck(database).fix_orphan_episodes()
    assert database.select('SELECT episode_id FROM tv_episodes') == [{'episode_id': 1}]


def query_plan(database, query, args):
    """Describe how SQLite executes a read without running it."""
    return ' '.join(row['detail'] for row in database.select('EXPLAIN QUERY PLAN ' + query, args))


def test_lookup_indexes_preserve_duplicates_and_cover_identity_queries(database):
    """Lookup indexes preserve duplicates and cover identity queries."""
    database.mass_action([
        ['INSERT INTO tv_shows VALUES (1,1,83)'],
        ['INSERT INTO tv_shows VALUES (2,3,83)'],
        ['INSERT INTO tv_shows VALUES (3,3,83)'],
        ['INSERT INTO tv_episodes VALUES (1,1,83,1,1,700000,?)', ['episode.mkv']],
        ['INSERT INTO tv_episodes VALUES (2,3,83,1,1,700000,?)', ['episode.mkv']],
        ['INSERT INTO tv_episodes VALUES (3,3,83,1,1,700000,?)', ['episode.mkv']],
        ['INSERT INTO xem_refresh VALUES (1,3,83,1)'],
        ['INSERT INTO xem_refresh VALUES (2,3,83,2)'],
    ])
    before = {table: database.select('SELECT * FROM ' + table)
              for table in ['tv_shows', 'tv_episodes', 'xem_refresh']}
    migration = main_db.AddSeriesLookupIndexes(database)
    assert not migration.test()
    migration.execute()
    assert migration.test()
    assert database.version == (44, 20)
    for table, rows in before.items():
        assert database.select('SELECT * FROM ' + table) == rows
    identity = query_plan(database, 'SELECT * FROM tv_episodes WHERE indexer=? AND showid=? AND season=? AND episode=?', [3, 83, 1, 1])
    assert 'idx_episode_identity (indexer=? AND showid=? AND season=? AND episode=?)' in identity
    related = query_plan(database,
                         'SELECT * FROM tv_episodes WHERE indexer=? AND showid=? AND season=? AND location=? ORDER BY episode',
                         [3, 83, 1, 'episode.mkv'])
    assert 'idx_episode_file (indexer=? AND showid=? AND season=? AND location=?)' in related
    assert 'TEMP B-TREE' not in related
    page = query_plan(database, 'SELECT * FROM tv_episodes WHERE indexer=? AND showid=? ORDER BY airdate,season,episode LIMIT 50', [3, 83])
    assert 'idx_episode_airdate (indexer=? AND showid=?)' in page
    assert 'TEMP B-TREE' not in page
    assert 'idx_series_identity' in query_plan(database, 'SELECT * FROM tv_shows WHERE indexer=? AND indexer_id=?', [3, 83])
    assert 'idx_xem_refresh_identity' in query_plan(database, 'SELECT last_refreshed FROM xem_refresh WHERE indexer=? AND indexer_id=?', [3, 83])


def test_index_migration_failure_rolls_back_schema_and_version(database, monkeypatch):
    """Index migration failure rolls back schema and version."""
    original = database._execute

    def fail_last_index(query, args=None, **kwargs):
        if query.startswith('CREATE INDEX IF NOT EXISTS idx_xem_refresh_identity'):
            raise sqlite3.OperationalError('injected migration failure')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_last_index)
    with pytest.raises(sqlite3.OperationalError, match='injected migration failure'):
        main_db.AddSeriesLookupIndexes(database).execute()
    assert database.version == (44, 19)
    assert database.select("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'") == []


def insert_scene_fixture(database):
    """Seed seasonal and nullable absolute overrides without losing duplicates."""
    database.mass_action([
        ['INSERT INTO scene_numbering VALUES (1,83,1,1,2,3,1,4)'],
        ['INSERT INTO scene_numbering VALUES (1,83,NULL,NULL,NULL,NULL,5,6)'],
        ['INSERT INTO scene_numbering VALUES (3,83,NULL,NULL,NULL,NULL,5,9)'],
        ['INSERT INTO scene_numbering VALUES (3,83,NULL,NULL,NULL,NULL,5,10)'],
    ])


def test_scene_migration_preserves_absolute_rows_and_separates_indexer_collisions(database):
    """Scene migration preserves absolute rows and separates indexer collisions."""
    insert_scene_fixture(database)
    before = database.select('SELECT * FROM scene_numbering ORDER BY rowid')
    db.upgradeDatabase(database, main_db.AddSeriesLookupIndexes)
    assert database.version == (44, 21)
    assert database.select('SELECT * FROM scene_numbering ORDER BY rowid') == before
    database.action('INSERT INTO scene_numbering VALUES (3,83,1,1,8,9,1,11)')
    assert database.select('SELECT scene_episode FROM scene_numbering WHERE indexer=1 AND indexer_id=83 AND season=1 AND episode=1') == [{'scene_episode': 3}]
    assert database.select('SELECT scene_episode FROM scene_numbering WHERE indexer=3 AND indexer_id=83 AND season=1 AND episode=1') == [{'scene_episode': 9}]
    with pytest.raises(sqlite3.IntegrityError):
        database.action('INSERT INTO scene_numbering VALUES (3,83,1,1,10,11,1,12)')
    plan = query_plan(database, 'SELECT scene_absolute_number FROM scene_numbering WHERE indexer=? AND indexer_id=? AND absolute_number=?', [3, 83, 5])
    assert 'idx_scene_absolute (indexer=? AND indexer_id=? AND absolute_number=?)' in plan
    # Reopening an up-to-date database does not rebuild or discard overrides.
    db.upgradeDatabase(database, main_db.AddSeriesLookupIndexes)
    assert len(database.select('SELECT * FROM scene_numbering')) == 5


def test_scene_migration_failure_restores_table_rows_and_version(database, monkeypatch):
    """Scene migration failure restores table rows and version."""
    main_db.AddSeriesLookupIndexes(database).execute()
    insert_scene_fixture(database)
    before = database.select('SELECT * FROM scene_numbering ORDER BY rowid')
    original = database._execute

    def fail_after_copy(query, args=None, **kwargs):
        if query.startswith('CREATE INDEX idx_scene_absolute'):
            raise sqlite3.OperationalError('injected migration failure')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_after_copy)
    with pytest.raises(sqlite3.OperationalError, match='injected migration failure'):
        main_db.IncludeIndexerInSceneNumbering(database).execute()
    assert database.version == (44, 20)
    assert database.select('SELECT * FROM scene_numbering ORDER BY rowid') == before
    assert not database.hasTable('scene_numbering_before_indexer_key')
    with pytest.raises(sqlite3.IntegrityError):
        database.action('INSERT INTO scene_numbering VALUES (3,83,1,1,8,9,1,11)')
