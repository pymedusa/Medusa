# coding=utf-8
"""Tests for search templates persistence and cleanup behavior."""

from __future__ import unicode_literals

import os
import sqlite3
from types import SimpleNamespace

import medusa.search_templates as search_templates_module
from medusa import app

import pytest


class SQLiteDBConnection(object):
    """Minimal DBConnection test double for SearchTemplates.

    Some legacy tests globally replace `medusa.db.DBConnection` with a custom class.
    SearchTemplates relies on a DBConnection-compatible API, so we patch it with this
    lightweight implementation to keep these tests isolated.
    """

    def __init__(self, filename=None, suffix=None, row_type='dict'):
        self.filename = filename or app.APPLICATION_DB
        self.suffix = suffix
        self.row_type = row_type
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row

    @property
    def path(self):
        filename = self.filename
        if self.suffix:
            filename = '{0}.{1}'.format(filename, self.suffix)
        return os.path.join(app.DATA_DIR, filename)

    def action(self, query, args=None, fetchall=False, fetchone=False):
        cur = self.connection.cursor()
        cur.execute(query, args or [])
        result = None
        if fetchall:
            result = [dict(row) for row in cur.fetchall()]
        elif fetchone:
            row = cur.fetchone()
            result = dict(row) if row else None
        self.connection.commit()
        return result

    def select(self, query, args=None):
        return self.action(query, args, fetchall=True) or []

    def upsert(self, table_name, value_dict, key_dict):
        def gen_params(my_dict):
            return [key + ' = ?' for key in my_dict]

        changes_before = self.connection.total_changes
        query = 'UPDATE [{0}] SET {1} WHERE {2}'.format(
            table_name,
            ', '.join(gen_params(value_dict)),
            ' AND '.join(gen_params(key_dict)),
        )
        self.action(query, list(value_dict.values()) + list(key_dict.values()))

        if self.connection.total_changes == changes_before:
            cols = list(value_dict) + list(key_dict)
            query = 'INSERT INTO [{0}] ({1}) VALUES ({2})'.format(
                table_name,
                ', '.join(cols),
                ', '.join(['?'] * len(cols)),
            )
            self.action(query, list(value_dict.values()) + list(key_dict.values()))

    def close(self):
        """Close the underlying sqlite3 connection."""
        if self.connection is not None:
            self.connection.close()
            self.connection = None


def _create_search_templates_db(db_path):
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE scene_exceptions '
            '(exception_id INTEGER PRIMARY KEY, indexer INTEGER, series_id INTEGER, title TEXT, '
            'season NUMERIC DEFAULT -1, custom NUMERIC DEFAULT 0);'
        )
        con.execute(
            'CREATE TABLE search_templates ('
            '`search_template_id` INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, '
            '`template` TEXT, '
            '`title` TEXT, '
            '`indexer` INTEGER, '
            '`series_id` INTEGER, '
            '`season` INTEGER, '
            '`enabled` INTEGER DEFAULT 1, '
            '`default` INTEGER DEFAULT 1, '
            '`season_search` INTEGER DEFAULT 0'
            ');'
        )
        con.commit()
    finally:
        con.close()


@pytest.fixture
def show_with_db(tmp_path, monkeypatch):
    connections = []

    class TrackedSQLiteDBConnection(SQLiteDBConnection):
        def __init__(self, *args, **kwargs):
            super(TrackedSQLiteDBConnection, self).__init__(*args, **kwargs)
            connections.append(self)

    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'APPLICATION_DB', 'test_main.db')
    monkeypatch.setattr(search_templates_module.db, 'DBConnection', TrackedSQLiteDBConnection)

    db_path = tmp_path / app.APPLICATION_DB
    _create_search_templates_db(db_path)

    # Keep this as a lightweight object (no Series.aliases property access / DB coupling).
    show = SimpleNamespace(
        indexer=1,
        series_id=1,
        name='Show Name',
        aliases=[],
        air_by_date=0,
        sports=0,
        anime=0,
        is_scene=False,
    )
    yield show
    for connection in connections:
        connection.close()


def test_custom_template_persists_after_update(show_with_db):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.update([{
        'template': '%SN S%0SE%0E',
        'title': 'My Custom',
        'season': -1,
        'enabled': 1,
        'default': 0,
        'seasonSearch': 0,
    }])

    st2 = search_templates_module.SearchTemplates(show_with_db)
    st2.read_from_db()

    assert any(t.title == 'My Custom' and not t.default for t in st2.templates)


def test_custom_template_survives_clean(show_with_db):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.main_db_con.action(
        'INSERT INTO search_templates (template, title, indexer, series_id, season, enabled, `default`, season_search) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        ['%SN S%0SE%0E', 'Orphan Custom', show_with_db.indexer, show_with_db.series_id, -1, 1, 0, 0]
    )

    st.read_from_db()
    assert any(t.title == 'Orphan Custom' and not t.default for t in st.templates)


def test_stale_default_is_hidden_on_read_and_removed_on_generation(show_with_db):
    """Keep reads free of writes while preserving stale-default visibility."""
    st = search_templates_module.SearchTemplates(show_with_db)
    st.main_db_con.action(
        'INSERT INTO search_templates (template, title, indexer, series_id, season, enabled, `default`, season_search) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        ['%SN S%0SE%0E', 'Old Default', show_with_db.indexer, show_with_db.series_id, -1, 1, 1, 0]
    )

    st.read_from_db()
    assert all(t.title != 'Old Default' for t in st.templates)

    remaining = st.main_db_con.select(
        'SELECT * FROM search_templates WHERE indexer = ? AND series_id = ? AND title = ?',
        [show_with_db.indexer, show_with_db.series_id, 'Old Default']
    )
    assert len(remaining) == 1  # Reads do not acquire a write transaction.
    st.generate()
    assert st.main_db_con.select(
        'SELECT * FROM search_templates WHERE title = ?', ['Old Default']) == []


def test_custom_template_without_scene_exception_is_preserved(show_with_db):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.main_db_con.action(
        'INSERT INTO search_templates (template, title, indexer, series_id, season, enabled, `default`, season_search) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        ['%SN S%0SE%0E', 'Orphan Custom 2', show_with_db.indexer, show_with_db.series_id, -1, 1, 0, 0]
    )

    st.read_from_db()

    remaining = st.main_db_con.select(
        'SELECT * FROM search_templates WHERE indexer = ? AND series_id = ? AND title = ?',
        [show_with_db.indexer, show_with_db.series_id, 'Orphan Custom 2']
    )
    assert len(remaining) == 1


def test_custom_template_survives_generate_refresh_flow(show_with_db):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.main_db_con.action(
        'INSERT INTO search_templates (template, title, indexer, series_id, season, enabled, `default`, season_search) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        ['%SN S%0SE%0E', 'Custom Persistent', show_with_db.indexer, show_with_db.series_id, -1, 1, 0, 0]
    )

    st2 = search_templates_module.SearchTemplates(show_with_db)
    st2.generate()

    assert any(t.title == 'Custom Persistent' and not t.default for t in st2.templates)


@pytest.mark.parametrize('default_val,season_val', [
    ('false', 'false'),
    ('no', 'no'),
])
def test_save_coerces_false_string_booleans(show_with_db, default_val, season_val):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.save({
        'template': '%SN S%0SE%0E',
        'title': 'False String Custom',
        'season': -1,
        'enabled': 1,
        'default': default_val,
        'seasonSearch': season_val,
    })

    rows = st.main_db_con.select(
        'SELECT `default`, season_search FROM search_templates '
        'WHERE indexer = ? AND series_id = ? AND title = ?',
        [show_with_db.indexer, show_with_db.series_id, 'False String Custom'],
    )
    assert len(rows) == 1
    assert rows[0]['default'] == 0
    assert rows[0]['season_search'] == 0


@pytest.mark.parametrize('default_val,season_val', [
    ('true', 'yes'),
    ('1', 'on'),
])
def test_save_coerces_true_string_booleans(show_with_db, default_val, season_val):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.main_db_con.action(
        'INSERT INTO scene_exceptions (indexer, series_id, title, season, custom) '
        'VALUES (?, ?, ?, ?, ?)',
        [show_with_db.indexer, show_with_db.series_id, 'True String Default', -1, 1],
    )
    st.save({
        'template': '%SN S%0S',
        'title': 'True String Default',
        'season': -1,
        'enabled': 1,
        'default': default_val,
        'seasonSearch': season_val,
    })

    rows = st.main_db_con.select(
        'SELECT `default`, season_search FROM search_templates '
        'WHERE indexer = ? AND series_id = ? AND title = ?',
        [show_with_db.indexer, show_with_db.series_id, 'True String Default'],
    )
    assert len(rows) == 1
    assert rows[0]['default'] == 1
    assert rows[0]['season_search'] == 1


def test_multiple_custom_templates_same_title_persist(show_with_db):
    st = search_templates_module.SearchTemplates(show_with_db)
    st.update([
        {
            'template': '%SN 1x%0E',
            'title': 'Scene Alias',
            'season': -1,
            'enabled': 1,
            'default': 0,
            'seasonSearch': 0,
        },
        {
            'template': '%SN %EN',
            'title': 'Scene Alias',
            'season': -1,
            'enabled': 1,
            'default': 0,
            'seasonSearch': 0,
        },
    ])

    st2 = search_templates_module.SearchTemplates(show_with_db)
    st2.read_from_db()

    customs = [t for t in st2.templates if t.title == 'Scene Alias' and not t.default]
    patterns = {t.template for t in customs}
    assert patterns == {'%SN 1x%0E', '%SN %EN'}


def test_update_coerces_false_string_booleans(show_with_db):
    st = search_templates_module.SearchTemplates(show_with_db)
    templates = st.update([{
        'template': '%SN S%0SE%0E',
        'title': 'Update False Strings',
        'season': -1,
        'enabled': 1,
        'default': 'false',
        'seasonSearch': 'no',
    }])

    assert len(templates) == 1
    assert templates[0].default is False
    assert templates[0].season_search is False


def generate_without_writes(manager):
    """Fail if an established library attempts any SQL mutation on reload."""
    writes = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE, sqlite3.SQLITE_TRANSACTION}
    connection = manager.main_db_con.connection
    connection.set_authorizer(lambda action, *_: sqlite3.SQLITE_DENY if action in writes else sqlite3.SQLITE_OK)
    try:
        return manager.generate()
    finally:
        connection.set_authorizer(None)


def test_generation_of_existing_templates_is_read_only_and_keeps_user_choices(show_with_db):
    """Loading an established show preserves IDs, disabled defaults and customs."""
    manager = search_templates_module.SearchTemplates(show_with_db)
    manager.generate()
    manager.main_db_con.action('UPDATE search_templates SET enabled=0 WHERE season_search=0')
    manager.save({'template': '%SN %EN', 'title': 'My Custom', 'season': -1,
                  'enabled': 1, 'default': 0, 'seasonSearch': 0})
    before = manager.main_db_con.select('SELECT * FROM search_templates ORDER BY search_template_id')
    reloaded = search_templates_module.SearchTemplates(show_with_db)
    result = generate_without_writes(reloaded)
    assert len(result) == 3
    assert any(not template.enabled and template.default for template in result)
    assert any(template.title == 'My Custom' and not template.default for template in result)
    assert manager.main_db_con.select('SELECT * FROM search_templates ORDER BY search_template_id') == before


def test_generation_repairs_missing_templates_and_adds_new_aliases(show_with_db):
    """An incomplete library still gets its defaults without resetting choices."""
    manager = search_templates_module.SearchTemplates(show_with_db)
    manager.generate()
    manager.main_db_con.action('DELETE FROM search_templates WHERE season_search=1')
    manager.main_db_con.action('UPDATE search_templates SET enabled=0')
    manager.main_db_con.action('INSERT INTO scene_exceptions (indexer,series_id,title,season) VALUES (1,1,?,2)', ['Alias'])
    templates = manager.generate()
    assert {(template.title, template.season, template.season_search) for template in templates} == {
        ('Show Name', -1, False), ('Show Name', -1, True), ('Alias', 2, False), ('Alias', 2, True)}
    assert not next(template for template in templates if template.title == 'Show Name' and not template.season_search).enabled
    assert generate_without_writes(manager) == templates


@pytest.mark.parametrize('setting,expected', [
    ('air_by_date', '%SN %A-D'),
    ('sports', '%SN %ADb'),
    ('is_scene', '%SN S%0XSE%0XE'),
])
def test_generation_updates_changed_search_settings_once(show_with_db, setting, expected):
    """Skip only unchanged values; configuration changes still refresh defaults."""
    manager = search_templates_module.SearchTemplates(show_with_db)
    manager.generate()
    manager.main_db_con.action('UPDATE search_templates SET enabled=0 WHERE season_search=0')
    setattr(show_with_db, setting, True)
    templates = manager.generate()
    episode = next(template for template in templates if not template.season_search)
    assert episode.template == expected
    assert not episode.enabled
    assert generate_without_writes(manager) == templates


def test_generation_after_rename_removes_stale_defaults_but_keeps_customs(show_with_db):
    """A renamed show gets new defaults and retains its custom search patterns."""
    manager = search_templates_module.SearchTemplates(show_with_db)
    manager.generate()
    manager.save({'template': '%SN %EN', 'title': 'Show Name', 'season': -1,
                  'enabled': 0, 'default': 0, 'seasonSearch': 0})
    show_with_db.name = 'New Name'
    templates = manager.generate()
    assert len(templates) == 3
    assert {template.title for template in templates if template.default} == {'New Name'}
    assert any(template.title == 'Show Name' and not template.default and not template.enabled for template in templates)
    assert generate_without_writes(manager) == templates


def test_generation_repairs_changed_duplicate_without_touching_other_indexer(show_with_db):
    """One matching row must not hide a stale duplicate or another indexer."""
    manager = search_templates_module.SearchTemplates(show_with_db)
    manager.generate()
    manager.main_db_con.action(
        'INSERT INTO search_templates (template,title,indexer,series_id,season,enabled,`default`,season_search) '
        'VALUES (?,?,1,1,-1,0,1,0), (?,?,3,1,-1,0,1,0)',
        ['old', 'Show Name', 'other indexer', 'Show Name'])
    templates = manager.generate()
    episodes = [template for template in templates if not template.season_search]
    assert len(episodes) == 2
    assert {template.template for template in episodes} == {'%SN S%0SE%0E'}
    assert {template.enabled for template in episodes} == {True, False}
    assert manager.main_db_con.select('SELECT template FROM search_templates WHERE indexer=3') == [{'template': 'other indexer'}]
    assert generate_without_writes(manager) == templates
