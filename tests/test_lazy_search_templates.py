"""Deferred template state preserves search/edit behavior without startup managers."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db
from medusa.search_templates import SearchTemplates
from medusa.server.api.v2.series_projection import _templates
from medusa.tv import series as series_module
from medusa.tv.series import Series

import pytest


pytestmark = pytest.mark.usefixtures('real_database_classes')


@pytest.fixture
def library(tmp_path, monkeypatch):
    """Use production SQLite locking and real template generation in isolation."""
    monkeypatch.setattr(app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'APPLICATION_DB', 'templates.db')
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    monkeypatch.setattr(Series, '_load_from_db', lambda self: None)
    monkeypatch.setattr(series_module, 'build_name_cache', Mock())
    database = db.DBConnection()
    database.action('CREATE TABLE scene_exceptions (indexer INTEGER, series_id INTEGER, title TEXT, '
                    'season INTEGER, custom INTEGER)')
    database.action('CREATE TABLE search_templates (search_template_id INTEGER PRIMARY KEY, '
                    'indexer INTEGER, series_id INTEGER, title TEXT, template TEXT, season INTEGER, '
                    'enabled INTEGER DEFAULT 1, "default" INTEGER DEFAULT 1, season_search INTEGER DEFAULT 0)')
    show = Series(3, 83, quality=1, season_folders=1, enabled_subtitles=0)
    show.name = 'Example'
    calls = []
    original = db.DBConnection._execute

    def recorded(self, query, *args, **kwargs):
        calls.append(query)
        return original(self, query, *args, **kwargs)

    monkeypatch.setattr(db.DBConnection, '_execute', recorded)
    yield SimpleNamespace(show=show, database=database, queries=calls)
    for connection in db.db_cons.values():
        connection.close()


def test_deferred_restore_loads_aliases_without_template_queries(library):
    library.database.action("INSERT INTO scene_exceptions VALUES (3,83,'Alias',2,1)")
    library.queries.clear()
    library.show.init_search_templates(database=library.database, lazy=True)
    assert library.show._search_templates is None
    assert {(alias.title, alias.season) for alias in library.show.aliases} == {('Alias', 2)}
    assert all('search_templates' not in query for query in library.queries)


def test_concurrent_first_search_generates_once(library, monkeypatch):
    show = library.show
    show.init_search_templates(database=library.database, lazy=True)
    generate = Mock(wraps=SearchTemplates.generate)

    def generated(manager):
        return generate(manager)

    monkeypatch.setattr(SearchTemplates, 'generate', generated)
    with ThreadPoolExecutor(max_workers=6) as pool:
        managers = list(pool.map(lambda _: show.search_templates, range(12)))
    assert all(manager is managers[0] for manager in managers)
    assert generate.call_count == 1
    assert library.database.select('SELECT COUNT(*) AS count FROM search_templates')[0]['count'] == 2


def test_failed_first_generation_can_retry(library, monkeypatch):
    show = library.show
    show.init_search_templates(lazy=True)
    original = SearchTemplates.generate
    attempts = []

    def generate(manager):
        attempts.append(manager)
        if len(attempts) == 1:
            raise RuntimeError('template write failed')
        return original(manager)

    monkeypatch.setattr(SearchTemplates, 'generate', generate)
    with pytest.raises(RuntimeError, match='template write failed'):
        _ = show.search_templates
    assert show._search_templates is None
    assert len(show.search_templates.templates) == 2
    assert attempts[0] is not attempts[1]


def test_alias_edit_before_first_search_generates_and_cleans_defaults(library):
    show = library.show
    show.init_search_templates(lazy=True)
    show.aliases = [{'title': 'Alternate', 'season': 2, 'custom': True}]
    assert {(row.title, row.season) for row in show.search_templates.templates} == {('Example', -1), ('Alternate', 2)}
    show.aliases = []
    assert {row.title for row in show.search_templates.templates} == {'Example'}


def test_template_edit_before_first_search_preserves_user_choices(library):
    show = library.show
    show.init_search_templates(lazy=True)
    show.search_templates = [
        {'title': 'Example', 'template': '%SN S%0SE%0E', 'season': -1, 'default': True, 'enabled': False},
        {'title': 'Custom', 'template': '%SN custom', 'season': 1, 'default': False, 'enabled': True},
    ]
    rows = show.search_templates.to_json()
    assert any(row['default'] and not row['enabled'] for row in rows)
    assert any(row['title'] == 'Custom' and not row['default'] for row in rows)
    show.name = 'Renamed'
    show.init_search_templates()
    rows = show.search_templates.to_json()
    assert not any(row['title'] == 'Example' and row['default'] for row in rows)
    assert any(row['title'] == 'Renamed' and row['default'] for row in rows)
    assert any(row['title'] == 'Custom' and not row['default'] for row in rows)


def test_existing_projection_defaults_need_no_manager_or_writes(library):
    show = library.show
    show.init_search_templates()
    library.database.action('UPDATE search_templates SET enabled=0 WHERE season_search=0')
    expected = show.search_templates.to_json()
    show.init_search_templates(lazy=True)
    changes = library.database.connection.total_changes
    library.queries.clear()
    assert _templates(library.database, [show])[(3, 83)] == expected
    assert show._search_templates is None
    assert library.database.connection.total_changes == changes
    assert len(library.queries) == 2


@pytest.mark.parametrize('damage', ['missing_episode', 'missing_season', 'changed_pattern'])
def test_projection_repairs_missing_defaults_without_losing_disabled_rows(library, damage):
    show = library.show
    show.init_search_templates()
    library.database.action('UPDATE search_templates SET enabled=0 WHERE season_search=1')
    if damage == 'changed_pattern':
        library.database.action("UPDATE search_templates SET template='old' WHERE season_search=0")
    else:
        library.database.action('DELETE FROM search_templates WHERE season_search=?', [int(damage == 'missing_season')])
    show.init_search_templates(lazy=True)
    projected = _templates(library.database, [show])[(3, 83)]
    assert len(projected) == 2
    assert any(row['template'] == '%SN S%0SE%0E' for row in projected)
    if damage != 'missing_season':
        assert any(row['seasonSearch'] and not row['enabled'] for row in projected)
    assert projected == show.search_templates.to_json()
