"""SQL episode sorting matches serialized Python keys and preserves worker state."""
from datetime import date, datetime
from weakref import WeakValueDictionary

from medusa.server.api.v2.episode_ordering import episode_order_by
from medusa.tv.episode import Episode

import pytest

from tests.apiv2 import test_episode_memory

episode_library = test_episode_memory.episode_library


@pytest.mark.gen_test
@pytest.mark.parametrize('ordering', [
    'title', '-title', 'quality', '-quality', '-season,episode', 'watched', '-watched',
    'description', '-airDate,title', 'quality,-title', '',
])
async def test_custom_sql_pages_match_serialized_sort_and_bound_hydration(
        episode_library, perf_client, create_url, auth_headers, monkeypatch, ordering):
    """Preserve null normalization, unicode order, ties and multi-column sorting."""
    library = episode_library
    library.connection.execute('UPDATE tv_episodes SET name=NULL,description=NULL,quality=NULL,watched=NULL WHERE season=1 AND episode=1')
    library.connection.execute("UPDATE tv_episodes SET name='éclair',description='Same',quality=8,watched=1 WHERE episode=2")
    library.connection.execute("UPDATE tv_episodes SET name='東京',description='Same',quality=8,watched=1 WHERE episode=3")
    library.connection.execute("UPDATE tv_episodes SET name='éclair',description='Z',quality=1,watched=0 WHERE episode=4")
    baseline, _ = library.show.get_episode_page()
    expected = [episode.to_json(detailed=False) for episode in baseline]
    for field in reversed(ordering.split(',') if ordering else []):
        name = field.lstrip('+-')
        expected.sort(key=lambda row: str(datetime.min) if name == 'airDate' and row[name] is None else row[name],
                      reverse=field.startswith('-'))
    hydrated = []
    original = Episode.__init__

    def tracked(self, *args, **kwargs):
        original(self, *args, **kwargs)
        hydrated.append(self.slug)

    monkeypatch.setattr(Episode, '__init__', tracked)
    library.queries.clear()
    response = await perf_client.get(create_url('/series/tvmaze83/episodes', sort=ordering, page=2, limit=2), **auth_headers)
    assert response.status_code == 200
    assert response.json() == expected[2:4]
    assert response.headers['X-Pagination-Count'] == '5'
    assert response.headers['X-Pagination-Total'] == '3'
    assert len(hydrated) == 2
    assert len(library.queries) == 2
    assert 'LIMIT ? OFFSET ?' in library.queries[-1][0]
    assert library.show.episodes == {}


@pytest.mark.gen_test
@pytest.mark.parametrize('dirty', [True, False])
@pytest.mark.parametrize('ordering', ['title', '-airDate'])
async def test_worker_sort_keys_are_not_replaced_by_database_values(
        episode_library, perf_client, create_url, auth_headers, dirty, ordering):
    """Dirty and clean worker copies retain their live values and Python order."""
    library = episode_library
    worker = library.show.get_episode(1, 1)
    assert worker.load_from_db(1, 1)
    worker.name = 'AAA pending title'
    worker.airdate = date(2030, 1, 1)
    if not dirty:
        worker.reset_dirty()
    library.queries.clear()
    response = await perf_client.get(create_url('/series/tvmaze83/episodes', sort=ordering, limit=1), **auth_headers)
    assert response.status_code == 200
    assert response.json()[0]['slug'] == 's01e01'
    assert response.json()[0]['title'] == 'AAA pending title'
    assert worker.name == 'AAA pending title'
    assert worker.dirty == dirty
    assert library.show.episodes[1][1] is worker
    assert 'LIMIT ?' not in library.queries[1][0]


@pytest.mark.gen_test
async def test_computed_sort_fallback_and_filtered_season(
        episode_library, perf_client, create_url, auth_headers):
    """Status strings retain Python sorting; other cached seasons do not block SQL."""
    library = episode_library
    library.connection.execute('UPDATE tv_episodes SET status=4 WHERE episode=2')
    library.connection.execute('UPDATE tv_episodes SET status=3 WHERE episode=3')
    response = await perf_client.get(create_url('/series/tvmaze83/episodes', sort='status', limit=1), **auth_headers)
    assert response.status_code == 200
    assert response.json()[0]['status'] == 'Downloaded'
    assert 'LIMIT ?' not in library.queries[1][0]
    worker = library.show.get_episode(0, 1)
    library.queries.clear()
    response = await perf_client.get(create_url('/series/tvmaze83/episodes', sort='title', season=1, limit=1), **auth_headers)
    assert response.status_code == 200
    assert response.json()[0]['slug'] == 's01e03'
    assert 'LIMIT ? OFFSET ?' in library.queries[1][0]
    assert library.show.episodes[0][1] is worker


def test_sql_ordering_uses_whitelist_and_handles_weak_or_mutating_maps(episode_library):
    """Untrusted fields never enter SQL and live weak cache entries retain fallback."""
    library = episode_library
    assert episode_order_by(library.show, None, [('title; DROP TABLE tv_episodes', False)]) is None
    worker = library.show.get_episode(1, 1)
    library.show.episodes = {1: WeakValueDictionary({1: worker})}
    assert episode_order_by(library.show, None, [('title', False)]) is None

    class ChangingMap(dict):
        def items(self):
            raise RuntimeError('dictionary changed size during iteration')

    library.show.episodes = ChangingMap()
    assert episode_order_by(library.show, None, [('title', False)]) is None
