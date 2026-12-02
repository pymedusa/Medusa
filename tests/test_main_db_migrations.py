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
         'season INTEGER, episode INTEGER, airdate INTEGER, location TEXT, scene_season INTEGER, scene_episode INTEGER)'],
        ['CREATE TABLE history (date INTEGER, indexer_id INTEGER, showid INTEGER, season INTEGER, episode INTEGER, '
         'info_hash TEXT, resource TEXT)'],
        ['CREATE TABLE xem_refresh (xem_refresh_id INTEGER PRIMARY KEY, indexer INTEGER, indexer_id INTEGER, last_refreshed INTEGER)'],
        ['CREATE TABLE search_templates (search_template_id INTEGER PRIMARY KEY, indexer INTEGER, series_id INTEGER, title TEXT)'],
        ['CREATE TABLE scene_exceptions (exception_id INTEGER PRIMARY KEY, indexer INTEGER, series_id INTEGER, title TEXT)'],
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
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,airdate,location) VALUES (1,1,83,1,1,700000,?)', ['episode.mkv']],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,airdate,location) VALUES (2,3,83,1,1,700000,?)', ['episode.mkv']],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,airdate,location) VALUES (3,3,83,1,1,700000,?)', ['episode.mkv']],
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
    assert database.version == (44, 24)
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


def test_history_indexes_preserve_events_and_cover_pages_and_identity(database):
    """Keep duplicate/null events intact and avoid sorts/scans on common reads."""
    database.mass_action([
        ['UPDATE db_version SET db_minor_version = 21'],
        ['INSERT INTO history VALUES (700000,3,83,1,1,?,?)', ['hash', 'release']],
        ['INSERT INTO history VALUES (700000,3,83,1,1,?,?)', ['hash', 'release']],
        ['INSERT INTO history VALUES (700001,1,83,1,1,NULL,?)', ['other']],
        ['INSERT INTO history VALUES (NULL,NULL,NULL,NULL,NULL,NULL,NULL)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,scene_season,scene_episode) VALUES (1,3,83,1,1,0,0)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,scene_season,scene_episode) VALUES (2,3,83,1,2,2,3)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,scene_season,scene_episode) VALUES (3,3,83,1,3,NULL,4)'],
    ])
    before = database.select('SELECT rowid,* FROM history ORDER BY rowid')
    migration = main_db.AddHistoryAndSceneProjectionIndexes(database)
    assert not migration.test()
    migration.execute()
    assert migration.test()
    assert database.version == (44, 22)
    assert database.select('SELECT rowid,* FROM history ORDER BY rowid') == before
    date_page = query_plan(database, 'SELECT rowid,* FROM history ORDER BY date DESC,rowid ASC LIMIT 50', [])
    assert 'idx_history_date' in date_page
    assert 'TEMP B-TREE' not in date_page
    episode = query_plan(database, 'SELECT rowid,* FROM history WHERE indexer_id=? AND showid=? '
                         'AND season=? AND episode=? ORDER BY date DESC', [3, 83, 1, 1])
    assert 'idx_history_episode (indexer_id=? AND showid=? AND season=? AND episode=?)' in episode
    assert 'TEMP B-TREE' not in episode
    assert 'COVERING INDEX idx_history_info_hash (info_hash=?)' in query_plan(
        database, 'SELECT info_hash FROM history WHERE info_hash=?', ['hash'],
    )
    assert 'COVERING INDEX idx_history_episode (indexer_id=? AND showid=?)' in query_plan(
        database, 'SELECT COUNT(*) FROM history WHERE indexer_id=? AND showid=?', [3, 83],
    )
    scene_query = ('SELECT indexer,showid,season,episode,scene_season,scene_episode FROM tv_episodes '
                   'WHERE indexer=? AND showid IN (?,?) AND (scene_season or scene_episode) != 0 ORDER BY season,episode')
    assert 'COVERING INDEX idx_episode_scene_mapping' in query_plan(database, scene_query, [3, 83, 84])
    assert [row['episode'] for row in database.select(scene_query, [3, 83, 84])] == [2, 3]
    assert len(database.select('SELECT * FROM tv_episodes')) == 3
    # Running the idempotent migration again does not rebuild or alter events.
    migration.execute()
    assert database.select('SELECT rowid,* FROM history ORDER BY rowid') == before


def test_history_index_failure_rolls_back_indexes_and_version(database, monkeypatch):
    """A failed final index leaves the previous version and no partial indexes."""
    database.action('UPDATE db_version SET db_minor_version = 21')
    original = database._execute

    def fail_final_index(query, args=None, **kwargs):
        if query.startswith('CREATE INDEX IF NOT EXISTS idx_episode_scene_mapping'):
            raise sqlite3.OperationalError('injected migration failure')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_final_index)
    with pytest.raises(sqlite3.OperationalError, match='injected migration failure'):
        main_db.AddHistoryAndSceneProjectionIndexes(database).execute()
    assert database.version == (44, 21)
    assert database.select("SELECT name FROM sqlite_master WHERE name LIKE 'idx_history_%'") == []


def test_template_indexes_preserve_rows_and_cover_show_and_alias_lookups(database):
    """Keep duplicate/custom/nullable records while avoiding whole-table scans."""
    database.mass_action([
        ['UPDATE db_version SET db_minor_version = 22'],
        ['INSERT INTO search_templates VALUES (1,1,83,?)', ['Alias']],
        ['INSERT INTO search_templates VALUES (2,1,83,?)', ['Alias']],
        ['INSERT INTO search_templates VALUES (3,3,83,NULL)'],
        ['INSERT INTO scene_exceptions VALUES (1,1,83,?)', ['Alias']],
        ['INSERT INTO scene_exceptions VALUES (2,1,83,?)', ['Alias']],
        ['INSERT INTO scene_exceptions VALUES (3,3,83,NULL)'],
    ])
    tables = ('search_templates', 'scene_exceptions')
    before = {table: database.select('SELECT * FROM ' + table) for table in tables}
    migration = main_db.AddSearchTemplateLookupIndexes(database)
    assert not migration.test()
    migration.execute()
    assert migration.test()
    assert database.version == (44, 23)
    assert 'idx_search_template_identity (indexer=? AND series_id=?)' in query_plan(
        database, 'SELECT * FROM search_templates WHERE indexer=? AND series_id=?', [1, 83])
    assert 'COVERING INDEX idx_scene_exception_identity (indexer=? AND series_id=?)' in query_plan(
        database, 'SELECT title FROM scene_exceptions WHERE indexer=? AND series_id=?', [1, 83])
    migration.execute()
    for table in tables:
        assert database.select('SELECT * FROM ' + table) == before[table]


def test_template_index_failure_rolls_back_schema_and_version(database, monkeypatch):
    """Do not leave a partial migration when either index cannot be created."""
    database.action('UPDATE db_version SET db_minor_version = 22')
    original = database._execute

    def fail_alias_index(query, args=None, **kwargs):
        if query.startswith('CREATE INDEX IF NOT EXISTS idx_scene_exception_identity'):
            raise sqlite3.OperationalError('injected migration failure')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_alias_index)
    with pytest.raises(sqlite3.OperationalError, match='injected migration failure'):
        main_db.AddSearchTemplateLookupIndexes(database).execute()
    assert database.version == (44, 22)
    assert database.select("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'") == []


def test_schedule_index_preserves_rows_and_seeks_dates(database):
    """Keep duplicates/specials while making global non-special date windows seekable."""
    database.mass_action([
        ['UPDATE db_version SET db_minor_version = 23'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,airdate) VALUES (1,3,83,1,1,700000)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,airdate) VALUES (2,3,83,1,1,700000)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid,season,episode,airdate) VALUES (3,3,83,0,1,700000)'],
    ])
    before = database.select('SELECT * FROM tv_episodes ORDER BY episode_id')
    migration = main_db.AddScheduleDateIndex(database)
    migration.execute()
    assert migration.test()
    assert database.version == (44, 24)
    assert 'idx_schedule_airdate (airdate>? AND airdate<?)' in query_plan(
        database, 'SELECT * FROM tv_episodes WHERE season != 0 AND airdate >= ? AND airdate < ?', [700000, 700002])
    migration.execute()
    assert database.select('SELECT * FROM tv_episodes ORDER BY episode_id') == before


def test_schedule_index_failure_rolls_back_schema_and_version(database, monkeypatch):
    """A version-update failure must also undo the newly created index."""
    database.action('UPDATE db_version SET db_minor_version = 23')
    original = database._execute

    def fail_version(query, args=None, **kwargs):
        if query == 'UPDATE db_version SET db_minor_version = 24':
            raise sqlite3.OperationalError('injected migration failure')
        return original(query, args, **kwargs)

    monkeypatch.setattr(database, '_execute', fail_version)
    with pytest.raises(sqlite3.OperationalError, match='injected migration failure'):
        main_db.AddScheduleDateIndex(database).execute()
    assert database.version == (44, 23)
    assert database.select("SELECT name FROM sqlite_master WHERE name='idx_schedule_airdate'") == []
