"""Series lists serialize only the selected page without changing API contracts."""
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa.server.api.v2 import series as series_api

import pytest


@pytest.fixture
def series_library(monkeypatch):
    """Distinct field names exercise the public JSON-to-Series sort mapping."""
    shows = []
    for identifier, title, network, paused, runtime in [
        (1, 'Zulu', 'BBC', False, 10),
        (2, 'Alpha', 'NBC', True, 40),
        (3, 'Alpha', 'BBC', False, 20),
        (4, 'Beta', 'NBC', False, 30),
    ]:
        show = SimpleNamespace(
            indexer=3, series_id=identifier, title=title, name=title, network=network, paused=paused,
            indexer_name='tvmaze' if identifier % 2 else 'tvdb',
            classification='Reality' if paused else 'Scripted', status='Continuing',
            airs='20:00', lang='en' if paused else 'nl', show_type='series',
            episodes={1: {1: object()}}, dirty=True, runtime=runtime, imdb_runtime=None,
        )
        body = {
            'id': {'slug': f'tvmaze{identifier}'}, 'title': title, 'name': title,
            'indexer': show.indexer_name, 'network': network, 'type': show.classification,
            'status': show.status, 'airs': show.airs, 'language': show.lang,
            'showType': show.show_type, 'runtime': runtime,
        }

        def serialize(detailed=False, episodes=False, projection=None, body=body):
            return {**body, **({'size': 123} if detailed else {}),
                    **({'seasons': [{'season': 1, 'episodes': []}]} if episodes else {})}

        show.to_json = Mock(side_effect=serialize)
        shows.append(show)
    monkeypatch.setattr(app, 'showList', shows)
    monkeypatch.setattr(series_api, 'build_series_projections',
                        lambda selected, detailed=False: {(show.indexer, show.series_id): {} for show in selected})
    return shows


@pytest.mark.gen_test
@pytest.mark.parametrize(('sorting', 'expected'), [
    (None, [2, 3, 4, 1]), ('', [1, 2, 3, 4]), ('-title', [1, 4, 2, 3]),
    ('network,title', [3, 1, 2, 4]), ('-network,-title', [4, 2, 1, 3]),
    ('indexer', [2, 4, 1, 3]), ('type', [2, 1, 3, 4]),
    ('language', [2, 1, 3, 4]), ('showType', [1, 2, 3, 4]),
])
async def test_common_sorts_only_serialize_page(
        series_library, perf_client, create_url, auth_headers, sorting, expected):
    """Retain stable ordering and flags without serializing off-page records."""
    query = {'page': 2, 'limit': 2, 'detailed': 'true', 'episodes': 'true'}
    if sorting is not None:
        query['sort'] = sorting
    objects = list(app.showList)
    episode_objects = [show.episodes[1][1] for show in objects]
    response = await perf_client.get(create_url('/series', **query), **auth_headers)
    assert response.status_code == 200
    assert [row['id']['slug'] for row in response.json()] == [f'tvmaze{i}' for i in expected[2:]]
    assert response.headers['X-Pagination-Count'] == '4'
    assert response.headers['X-Pagination-Total'] == '2'
    assert response.headers['X-Pagination-Page'] == '2'
    assert response.headers['X-Pagination-Limit'] == '2'
    assert 'rel="previous"' in response.headers['Link']
    assert 'rel="last"' not in response.headers['Link']
    assert sum(show.to_json.call_count for show in objects) == 2
    for index, show in enumerate(objects):
        assert app.showList[index] is show  # Never sort or replace the job-owned collection.
        assert show.episodes[1][1] is episode_objects[index]
        assert show.dirty
        if show.to_json.called:
            show.to_json.assert_called_once_with(detailed=True, episodes=True, projection={})
    assert all('size' in row and 'seasons' in row for row in response.json())


@pytest.mark.gen_test
async def test_paused_filter_precedes_pagination(series_library, perf_client, create_url, auth_headers):
    """Count and page the filtered collection, not all library objects."""
    response = await perf_client.get(create_url('/series', paused='false', limit=1, page=2), **auth_headers)
    assert response.status_code == 200
    assert [row['title'] for row in response.json()] == ['Beta']
    assert response.headers['X-Pagination-Count'] == '3'
    assert response.headers['X-Pagination-Total'] == '3'
    assert series_library[3].to_json.call_count == 1
    assert sum(show.to_json.call_count for show in series_library) == 1


@pytest.mark.gen_test
@pytest.mark.parametrize('sort', ['runtime', '-runtime,title'])
async def test_computed_sorts_only_serialize_selected_page(
        series_library, perf_client, create_url, auth_headers, sort):
    """Sort derived and mixed keys without building discarded JSON objects."""
    response = await perf_client.get(create_url('/series', sort=sort, limit=1), **auth_headers)
    assert response.status_code == 200
    assert response.json()[0]['runtime'] == (40 if sort.startswith('-') else 10)
    assert sum(show.to_json.call_count for show in series_library) == 1


@pytest.mark.gen_test
@pytest.mark.parametrize('query', [{'page': 99}, {'page': 2, 'paused': 'true'}])
async def test_empty_pages_do_not_serialize_shows(series_library, perf_client, create_url, auth_headers, query):
    """Return empty results beyond the filtered collection without hydration."""
    response = await perf_client.get(create_url('/series', **query), **auth_headers)
    assert response.status_code == 200
    assert response.json() == []
    assert not any(show.to_json.called for show in series_library)


@pytest.mark.gen_test
@pytest.mark.parametrize('query', [{'sort': 'missing'}, {'page': 0}, {'limit': 1001}, {'page': 'bad'}])
async def test_invalid_list_queries_keep_400(series_library, perf_client, create_url, auth_headers, query):
    """Retain validation status and error messages for invalid queries."""
    response = await perf_client.get(create_url('/series', **query), **auth_headers)
    assert response.status_code == 400
    assert response.json()['error'] == ('Invalid sort query parameter' if 'sort' in query else
                                        'Invalid limit parameter' if 'limit' in query else
                                        'Invalid page parameter')


@pytest.mark.gen_test
async def test_empty_collection_preserves_invalid_sort_behavior(monkeypatch, perf_client, create_url, auth_headers):
    """Preserve the empty-list behavior even with an unknown sorting field."""
    monkeypatch.setattr(app, 'showList', [])
    response = await perf_client.get(create_url('/series', sort='missing'), **auth_headers)
    assert response.status_code == 200
    assert response.json() == []
    assert response.headers['X-Pagination-Count'] == '0'
    assert response.headers['X-Pagination-Total'] == '0'


@pytest.mark.gen_test
async def test_full_collection_retains_original_serialization_order(series_library, perf_client, create_url, auth_headers):
    """Avoid reordering DB reads when pagination cannot save serialization work."""
    serialized = []
    for index, show in enumerate(series_library):
        original = show.to_json.side_effect

        def tracked(index=index, original=original, **kwargs):
            serialized.append(index)
            return original(**kwargs)

        show.to_json.side_effect = tracked
    response = await perf_client.get(create_url('/series', limit=1000), **auth_headers)
    assert response.status_code == 200
    assert serialized == [0, 1, 2, 3]
    assert [row['id']['slug'] for row in response.json()] == ['tvmaze2', 'tvmaze3', 'tvmaze4', 'tvmaze1']


@pytest.mark.gen_test
async def test_tracked_library_pages_reuse_order_and_follow_live_edits(monkeypatch, perf_client, create_url, auth_headers):
    """Use real change tracking through HTTP, including pagination headers."""
    from medusa.show.library import ShowList
    from medusa.tv.series import Series

    monkeypatch.setattr(app, 'showList', ShowList())
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    monkeypatch.setattr(app, 'ADD_TITLE_WITH_YEAR', False)
    for number, name in enumerate(['Zulu', 'Alpha', 'Beta'], 1):
        show = Series(1, number, quality=1)
        show.name = name
        show.to_json = lambda show=show, **kwargs: {'name': show.name, 'title': show.title, 'id': show.series_id}
        app.showList.append(show)
    monkeypatch.setattr(series_api, 'build_series_projections',
                        lambda shows, **kwargs: {(show.indexer, show.series_id): {} for show in shows})
    first = await perf_client.get(create_url('/series', limit=1), **auth_headers)
    assert first.json()[0]['name'] == 'Alpha'
    assert first.headers['X-Pagination-Count'] == '3'
    monkeypatch.setattr(Series, 'find_series', Mock(side_effect=AssertionError('rescanned warm page')))
    second = await perf_client.get(create_url('/series', limit=1, page=2), **auth_headers)
    assert second.json()[0]['name'] == 'Beta'
    app.showList[0].name = 'Aardvark'
    edited = await perf_client.get(create_url('/series', limit=1), **auth_headers)
    assert edited.json()[0]['name'] == 'Aardvark'
    app.showList[0].paused = 1
    filtered = await perf_client.get(create_url('/series', limit=1, paused='false'), **auth_headers)
    assert filtered.json()[0]['name'] == 'Alpha'
    assert filtered.headers['X-Pagination-Count'] == '2'
    app.showList.pop(1)
    removed = await perf_client.get(create_url('/series', limit=1), **auth_headers)
    assert removed.headers['X-Pagination-Count'] == '2'


@pytest.mark.gen_test
async def test_runtime_sort_follows_in_place_imdb_edits(monkeypatch, perf_client, create_url, auth_headers):
    """Computed sorting stays fresh without adding untracked cached views."""
    from medusa.show.library import ShowList
    from medusa.tv.series import Series

    monkeypatch.setattr(app, 'showList', ShowList())
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    for number, runtime in enumerate([10, 20, 30], 1):
        show = Series(1, number, quality=1)
        show.runtime = runtime
        show.to_json = Mock(side_effect=lambda show=show, **_kwargs: {'id': show.series_id, 'runtime': show.imdb_runtime or show.runtime})
        app.showList.append(show)
    monkeypatch.setattr(series_api, 'build_series_projections',
                        lambda shows, **_kwargs: {(show.indexer, show.series_id): {} for show in shows})
    url = create_url('/series', sort='runtime', limit=1, page=2)
    assert (await perf_client.get(url, **auth_headers)).json()[0]['id'] == 2
    app.showList[0].imdb_info['runtimes'] = 25
    assert (await perf_client.get(url, **auth_headers)).json()[0]['id'] == 1
    app.showList[0].imdb_info['runtimes'] = 0
    app.showList[0].runtime = 35
    assert (await perf_client.get(url, **auth_headers)).json()[0]['id'] == 3
    assert not app.showList._ordered
    assert sum(s.to_json.call_count for s in app.showList) == 3
