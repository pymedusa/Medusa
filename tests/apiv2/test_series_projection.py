"""Real SQLite series projections preserve payloads without per-show reads or writes."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db, scene_numbering
from medusa.search_templates import SearchTemplates
from medusa.server.api.v2 import series_projection
from medusa.tv.series import Series

import pytest


@pytest.fixture
def library(monkeypatch, tmp_path):
    """Use real model serialization and SQLite, isolating filesystem and scheduler IO."""
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER,
            scene_season INTEGER, scene_episode INTEGER, absolute_number INTEGER, scene_absolute_number INTEGER, file_size INTEGER);
        CREATE TABLE scene_numbering (indexer TEXT, indexer_id INTEGER, season INTEGER, episode INTEGER,
            scene_season INTEGER, scene_episode INTEGER, absolute_number INTEGER, scene_absolute_number INTEGER);
        CREATE TABLE scene_exceptions (indexer INTEGER, series_id INTEGER, title TEXT);
        CREATE TABLE search_templates (search_template_id INTEGER PRIMARY KEY, indexer INTEGER, series_id INTEGER,
            title TEXT, template TEXT, season INTEGER, enabled INTEGER, "default" INTEGER, season_search INTEGER);
        INSERT INTO tv_episodes VALUES (1,83,1,1,2,3,1,7,2),(1,83,1,2,0,0,2,0,3),(3,83,4,1,9,8,1,11,10);
        INSERT INTO scene_numbering VALUES (1,83,1,1,5,6,1,12),(3,83,4,1,7,8,1,21);
        INSERT INTO scene_exceptions VALUES (1,83,'Alias'),(3,83,NULL);
        INSERT INTO search_templates VALUES (1,1,83,'Zulu','%SN',-1,1,1,0),
            (2,1,83,'Alias','%SN',1,0,1,1),(3,1,83,'Stale','%SN',-1,1,1,0),
            (4,1,83,'Custom','%SN',-1,1,0,0),(5,3,83,'Keep nullable alias','%SN',-1,1,1,0);
    """)
    queries = []

    def select(query, args=None):
        assert query.lstrip().upper().startswith('SELECT'), 'Serialization must only read the database'
        queries.append((query, args))
        return [dict(row) for row in connection.execute(query, args or [])]

    monkeypatch.setattr(db, 'DBConnection', lambda: SimpleNamespace(select=select))
    monkeypatch.setattr(Series, '_load_from_db', lambda self: None)
    for name, value in [('prev_airdate', None), ('next_airdate', None), ('poster', ''), ('banner', ''), ('show_queue_status', [])]:
        monkeypatch.setattr(Series, name, property(lambda self, value=value: value))
    monkeypatch.setattr(app, 'showList', [])
    refresh = Mock()
    monkeypatch.setattr(scene_numbering, 'xem_refresh', refresh)
    monkeypatch.setattr(series_projection, 'xem_refresh', refresh)
    shows = []
    for indexer, name, scene in [(1, 'Zulu', 1), (3, 'Alpha', 0)]:
        show = Series(indexer, 83, quality=1, season_folders=1, enabled_subtitles=0)
        show.name = name
        show.scene = scene
        folder = tmp_path / name
        folder.mkdir()
        (folder / 'sidecar.nfo').write_bytes(b'12345')
        show._location = str(folder)
        show._search_templates = SearchTemplates(show)
        shows.append(show)
    monkeypatch.setattr(app, 'showList', shows)
    yield SimpleNamespace(shows=shows, queries=queries, connection=connection, refresh=refresh)
    connection.close()


@pytest.mark.parametrize('detailed', [False, True])
def test_batch_projection_matches_model_payload_without_mutating_worker_state(library, detailed):
    """Keep mappings, indexer collisions, templates, disk sizes, and serialization ordering."""
    expected = [show.to_json(detailed=detailed) for show in library.shows]
    manager_lists = [show._search_templates.templates for show in library.shows]
    library.queries.clear()
    library.refresh.reset_mock()
    projections = series_projection.build_series_projections(library.shows, detailed=detailed)
    actual = [show.to_json(detailed=detailed, projection=projections[(show.indexer, show.series_id)])
              for show in library.shows]
    assert actual == expected
    assert len(library.queries) == (12 if detailed else 2)  # Two indexers, bounded query count per indexer.
    assert library.refresh.call_count == int(detailed)
    for show, template_list in zip(library.shows, manager_lists):
        assert show._search_templates.templates is template_list
        assert show.episodes == {}
    if detailed:
        assert [template['id'] for template in actual[0]['config']['searchTemplates']] == [1, 2, 4]
        assert actual[0]['size'] == 5
        assert actual[1]['seasonCount'] == [{'season': 4, 'episodeCount': 1}]
        assert library.connection.execute('SELECT COUNT(*) FROM search_templates').fetchone()[0] == 5


@pytest.mark.parametrize('detailed', [False, True])
def test_thousand_show_projection_has_bounded_queries(library, detailed):
    """Parameter chunks cover all 1,000 identities instead of issuing N queries."""
    shows = [SimpleNamespace(indexer=3, series_id=identifier, name=str(identifier), is_scene=False)
             for identifier in range(1, 1001)]
    library.queries.clear()
    projected = series_projection.build_series_projections(shows, detailed=detailed)
    assert len(projected) == 1000
    assert (3, 1000) in projected
    assert len(library.queries) == (10 if detailed else 2)
    assert all(len(args) <= 501 for _, args in library.queries)


@pytest.mark.gen_test
async def test_api_batches_only_selected_show_and_keeps_single_show_contract(library, perf_client, create_url, auth_headers):
    """Pagination occurs before projection, while single-show reads keep the same JSON."""
    expected = library.shows[0].to_json(detailed=True)
    library.queries.clear()
    response = await perf_client.get(create_url('/series', detailed='true', limit=1, page=2), **auth_headers)
    assert response.status_code == 200
    assert response.json() == [expected]
    assert response.headers['X-Pagination-Count'] == '2'
    assert len(library.queries) == 7
    assert all(args[0] == 1 for _, args in library.queries)
    response = await perf_client.get(create_url('/series/tvdb83', detailed='true'), **auth_headers)
    assert response.status_code == 200
    assert response.json() == expected


@pytest.mark.parametrize('title,default,alias,show_name', [
    ('Stale', 1, 'Alias', 'Zulu'), ('Alias', 1, 'Alias', 'Zulu'),
    ('Stale', 1, None, 'Zulu'), (None, 1, 'Alias', 'Zulu'),
    ('Stale', None, 'Alias', 'Zulu'), ('Stale', 2, 'Alias', 'Zulu'),
    ('Stale', 1, 'Alias', None), ('Zulu', 1, 'Alias', 'Zulu'),
])
def test_template_filter_matches_sql_null_and_default_semantics(library, title, default, alias, show_name):
    """Batch filtering has the same three-valued semantics as the normal read query."""
    show = library.shows[0]
    show.name = show_name
    library.connection.execute('DELETE FROM scene_exceptions')
    library.connection.execute('DELETE FROM search_templates')
    library.connection.execute('INSERT INTO scene_exceptions VALUES (1,83,?)', [alias])
    library.connection.execute('INSERT INTO search_templates VALUES (1,1,83,?, ?, -1,1,?,0)', [title, '%SN', default])
    expected = show.search_templates.to_json()
    actual = series_projection.build_series_projections([show], detailed=True)[(1, 83)]['searchTemplates']
    assert actual == expected
    assert library.connection.execute('SELECT COUNT(*) FROM search_templates').fetchone()[0] == 1
