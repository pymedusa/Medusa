"""Isolated migration and multi-indexer correctness regressions."""
import sqlite3

from medusa import app, db
from medusa.databases import main_db
import pytest


@pytest.fixture
def database(tmp_path, monkeypatch):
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
    database.mass_action([
        ['INSERT INTO tv_shows VALUES (1, 1, 83)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid) VALUES (1,1,83)'],
        ['INSERT INTO tv_episodes (episode_id,indexer,showid) VALUES (2,3,83)'],
    ])
    main_db.MainSanityCheck(database).fix_orphan_episodes()
    assert database.select('SELECT episode_id FROM tv_episodes') == [{'episode_id': 1}]
