"""Episode list reads page in SQLite and do not retain browsing objects."""
import gc
import sqlite3
import weakref
from datetime import date
from types import SimpleNamespace

from medusa import app, db, network_timezones
from medusa.tv.episode import Episode

import pytest


@pytest.fixture
def episode_library(monkeypatch, create_tvshow):
    """Use real SQLite rows and real Episode hydration with isolated app state."""
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.row_factory = sqlite3.Row
    base = {
        'indexer': 3, 'showid': 83, 'indexerid': 83, 'season': 1, 'episode': 1,
        'name': 'One', 'description': 'A description', 'absolute_number': 0,
        'subtitles': 'en,nl', 'subtitles_searchcount': 2,
        'subtitles_lastsearch': '2026-11-01 00:00:00', 'airdate': date(2026, 1, 1).toordinal(),
        'status': 5, 'quality': 1, 'file_size': 0, 'release_name': '',
        'is_proper': 0, 'version': -1, 'release_group': '', 'location': '',
        'manually_searched': 0, 'watched': 0, 'scene_season': 1,
        'scene_episode': 1, 'scene_absolute_number': 1, 'hasnfo': 0, 'hastbn': 0,
    }
    columns = ', '.join(f'{key} {"INTEGER" if isinstance(value, int) else "TEXT"}' for key, value in base.items())
    connection.execute(f'CREATE TABLE tv_episodes ({columns})')
    for changes in [
        {'episode': 1, 'name': 'Zulu', 'airdate': 1},
        {'episode': 2, 'name': 'Beta'},
        {'episode': 3, 'name': 'Alpha'},
        {'episode': 4, 'name': 'Gamma', 'airdate': date(2026, 2, 1).toordinal()},
        {'season': 0, 'episode': 1, 'name': 'Special', 'airdate': 1},
    ]:
        row = {**base, **changes}
        connection.execute(f'INSERT INTO tv_episodes VALUES ({",".join("?" for _ in row)})', list(row.values()))
    queries = []

    def select(sql, args=None):
        queries.append((sql, args))
        return [dict(row) for row in connection.execute(sql, args or [])]

    monkeypatch.setattr(db, 'DBConnection', lambda *args, **kwargs: SimpleNamespace(select=select))
    show = create_tvshow(indexer=3, indexerid=83)
    show.name = 'Example'
    show.network = 'Example'
    show.airs = '20:00'
    monkeypatch.setattr(network_timezones, 'network_dict', {'Example': 'America/New_York'})
    monkeypatch.setattr(app, 'showList', [show])
    monkeypatch.setattr(app, 'TIMEZONE_DISPLAY', 'network')
    yield SimpleNamespace(show=show, connection=connection, queries=queries, base=base)
    connection.close()


@pytest.mark.gen_test
@pytest.mark.parametrize(('sort', 'expected'), [
    ('airDate', ['s00e01', 's01e01', 's01e02', 's01e03', 's01e04']),
    ('-airDate', ['s01e04', 's01e02', 's01e03', 's00e01', 's01e01']),
    ('title', ['s01e03', 's01e02', 's01e04', 's00e01', 's01e01']),
    ('-season,episode', ['s01e01', 's01e02', 's01e03', 's01e04', 's00e01']),
])
async def test_episode_pages_preserve_order_counts_and_shapes(
        episode_library, perf_client, create_url, auth_headers, sort, expected):
    """Keep default/custom sorting, unknown dates, stable ties and pagination metadata."""
    actual = []
    for page in range(1, 4):
        response = await perf_client.get(create_url('/series/tvmaze83/episodes', sort=sort, page=page, limit=2, detailed='true'), **auth_headers)
        assert response.status_code == 200
        assert response.headers['X-Pagination-Count'] == '5'
        assert response.headers['X-Pagination-Total'] == '3'
        assert response.headers['X-Pagination-Page'] == str(page)
        actual.extend(row['slug'] for row in response.json())
        assert all(row['subtitles'] == ['en', 'nl'] for row in response.json())
        assert all('statistics' in row and 'related' in row for row in response.json())
    assert actual == expected
    assert episode_library.show.episodes == {}


@pytest.mark.gen_test
async def test_page_hydrates_only_requested_rows_and_releases_them(
        episode_library, perf_client, create_url, auth_headers, monkeypatch):
    """Bound hydration to the requested page and prove objects are collectable."""
    references = []
    original = Episode.__init__

    def tracked(self, *args, **kwargs):
        original(self, *args, **kwargs)
        references.append(weakref.ref(self))

    monkeypatch.setattr(Episode, '__init__', tracked)
    response = await perf_client.get(create_url('/series/tvmaze83/episodes', season=1, page=2, limit=2), **auth_headers)
    assert [row['slug'] for row in response.json()] == ['s01e03', 's01e04']
    assert response.headers['X-Pagination-Count'] == '4'
    assert len(references) == 2
    assert len(episode_library.queries) == 2  # One count and one batched page SELECT.
    gc.collect()
    assert all(reference() is None for reference in references)
    assert episode_library.show.episodes == {}


@pytest.mark.gen_test
@pytest.mark.parametrize('query', ['season=99', 'page=99', 'season=0&page=2'])
async def test_empty_episode_pages(episode_library, perf_client, create_url, auth_headers, query):
    """Retain the existing empty-page and invalid-parameter response contracts."""
    response = await perf_client.get(create_url('/series/tvmaze83/episodes') + '&' + query, **auth_headers)
    assert response.status_code == 200
    assert response.json() == []
    assert episode_library.show.episodes == {}


@pytest.mark.gen_test
async def test_page_keeps_related_files_and_leaves_job_owned_objects_untouched(
        episode_library, perf_client, create_url, auth_headers):
    """Include related episodes outside the page without altering worker-owned state."""
    library = episode_library
    library.connection.execute("UPDATE tv_episodes SET location='/missing/multi.mkv' WHERE season=1 AND episode IN (1,2)")
    cached = library.show.get_episode(1, 1)
    # The legacy test module replaces _specify_episode during collection.
    assert cached.load_from_db(1, 1)
    assert cached.location == '/missing/multi.mkv'
    cached.name = 'Unsaved job title'
    cached.related_episodes = []
    response = await perf_client.get(create_url('/series/tvmaze83/episodes', season=1, limit=1, detailed='true'), **auth_headers)
    row = response.json()[0]
    assert row['title'] == 'Unsaved job title'
    assert [related['slug'] for related in row['related']] == ['s01e02']
    assert library.show.episodes == {1: {1: cached}}
    assert cached.related_episodes == []
    assert cached.dirty


@pytest.mark.gen_test
@pytest.mark.parametrize('query', ['page=0', 'limit=1001', 'sort=missing'])
async def test_invalid_episode_paging_returns_400(episode_library, perf_client, create_url, auth_headers, query):
    """Retain the existing empty-page and invalid-parameter response contracts."""
    response = await perf_client.get(create_url('/series/tvmaze83/episodes') + '&' + query, **auth_headers)
    assert response.status_code == 400
    assert episode_library.show.episodes == {}


def test_related_files_are_loaded_in_one_batch(episode_library):
    """Individual files on a partial page must not issue one SELECT per file."""
    library = episode_library
    library.connection.execute("UPDATE tv_episodes SET location = '/media/' || season || '-' || episode || '.mkv'")
    library.queries.clear()
    episodes, total = library.show.get_episode_page(limit=3)
    assert total == 5
    assert len(episodes) == 3
    assert all(not episode.related_episodes for episode in episodes)
    assert len(library.queries) == 3  # Count, page, all file relationships.
    library.queries.clear()
    episodes, total = library.show.get_episode_page(limit=1000)
    assert len(episodes) == total == 5
    assert len(library.queries) == 2  # The complete page already has every relationship row.


def test_worker_episode_list_batches_hydration_and_multiple_seasons(episode_library):
    """Keep worker cache identity, multi-season selection and related-file ordering."""
    library = episode_library
    library.connection.execute("UPDATE tv_episodes SET location = '/media/multi.mkv' WHERE season = 1 AND episode IN (2,3)")
    library.queries.clear()
    episodes = library.show.get_all_episodes(season=[0, 1])
    assert [(ep.season, ep.episode) for ep in episodes] == [(0, 1), (1, 1), (1, 2), (1, 3), (1, 4)]
    assert len(library.queries) == 1
    assert episodes[2].related_episodes == [episodes[3]]
    assert episodes[3].related_episodes == [episodes[2]]
    assert library.show.episodes[1][2] is episodes[2]
    episodes[2].name = 'Pending worker change'
    again = library.show.get_all_episodes(season=1, has_location=True)
    assert again[0] is episodes[2]
    assert again[0].name == 'Pending worker change'
    assert library.show.get_all_episodes(season=[]) == []


def test_season_counts_are_scoped_to_indexer(episode_library):
    """Equal numeric show IDs from different indexers must not share counts."""
    library = episode_library
    row = {**library.base, 'indexer': 1, 'episode': 99}
    library.connection.execute(f'INSERT INTO tv_episodes VALUES ({",".join("?" for _ in row)})', list(row.values()))
    assert library.show.get_all_seasons() == {0: 1, 1: 4}
    assert len(library.show.get_all_episodes()) == 5


def test_episode_page_shares_scene_context_and_preserves_overrides(episode_library, monkeypatch):
    """Manual overrides win, XEM refreshes once, and other indexers stay isolated."""
    from medusa import scene_numbering
    from unittest.mock import Mock

    library = episode_library
    library.connection.execute('CREATE TABLE scene_numbering (indexer, indexer_id, season, episode, absolute_number, '
                               'scene_season, scene_episode, scene_absolute_number)')
    library.connection.executemany('INSERT INTO scene_numbering VALUES (?,?,?,?,?,?,?,?)', [
        (3, 83, 1, 2, 2, 5, 6, 12), (1, 83, 1, 1, 1, 99, 99, 99),
        (3, 83, None, None, 0, None, None, 42),
    ])
    library.connection.execute('UPDATE tv_episodes SET absolute_number=episode, scene_season=0, scene_episode=0, scene_absolute_number=0')
    library.connection.execute('UPDATE tv_episodes SET absolute_number=0 WHERE season=1 AND episode=1')
    library.show.scene = 1

    def refresh(show):
        library.connection.execute('UPDATE tv_episodes SET scene_season=9, scene_episode=13, scene_absolute_number=33 '
                                   'WHERE indexer=3 AND season=1 AND episode=3')

    refresh_mock = Mock(side_effect=refresh)
    monkeypatch.setattr(scene_numbering, 'xem_refresh', refresh_mock)
    library.queries.clear()
    episodes, _ = library.show.get_episode_page(limit=1000)
    by_number = {(episode.season, episode.episode): episode for episode in episodes}
    assert by_number[1, 2].scene_absolute_number == 2  # Existing positive-number fallback is preserved.
    assert (by_number[1, 2].scene_season, by_number[1, 2].scene_episode) == (5, 6)
    assert by_number[1, 3].scene_absolute_number == 3
    assert (by_number[1, 3].scene_season, by_number[1, 3].scene_episode) == (9, 13)
    assert by_number[1, 1].scene_absolute_number == 42
    refresh_mock.assert_called_once_with(library.show)
    assert len(library.queries) == 4  # Count, page, manual mappings, XEM mappings.
    assert library.show.episodes == {}


def test_manual_scene_context_does_not_refresh_when_every_mapping_is_local(episode_library, monkeypatch):
    """A complete set of manual overrides needs no refresh or XEM read."""
    from medusa import scene_numbering
    from unittest.mock import Mock

    library = episode_library
    library.connection.execute('CREATE TABLE scene_numbering (indexer, indexer_id, season, episode, absolute_number, '
                               'scene_season, scene_episode, scene_absolute_number)')
    library.connection.execute('INSERT INTO scene_numbering VALUES (3,83,0,1,0,0,2,7)')
    refresh = Mock()
    monkeypatch.setattr(scene_numbering, 'xem_refresh', refresh)
    context = scene_numbering.SceneNumberingContext(library.show)
    library.queries.clear()
    assert context.absolute(None) is None
    assert context.relative(None, 2) == (None, 2)
    assert not library.queries
    assert context.absolute(0) == 7
    assert context.relative(0, 1) == (0, 2)
    assert len(library.queries) == 1
    refresh.assert_not_called()


def test_worker_load_reuses_rows_and_preserves_pending_changes(episode_library, monkeypatch):
    """Cold worker loads need one query and must not overwrite dirty cached episodes."""
    library = episode_library
    library.connection.execute('CREATE TABLE tv_shows (indexer, indexer_id, show_name)')
    library.connection.execute("INSERT INTO tv_shows VALUES (3, 83, 'Example')")
    monkeypatch.setattr(type(library.show), 'indexer_api', property(lambda self: {83: {0: {}, 1: {}}}))
    assert library.show.load_episodes_from_db() == {1: {1: True, 2: True, 3: True, 4: True}, 0: {1: True}}
    assert len(library.queries) == 1
    assert not any(library.show.episodes.values())  # Idle clean objects are not retained.
    episode = library.show.get_episode(1, 2, db_row=library.base)
    episode.name = 'Pending worker change'
    library.queries.clear()
    library.show.load_episodes_from_db()
    assert library.show.episodes[1][2] is episode
    assert episode.name == 'Pending worker change'
    assert episode.dirty
    assert len(library.queries) == 1


def test_backlog_hydrates_only_sql_eligible_rows(episode_library, monkeypatch):
    """Manual/final statuses stay excluded; quality upgrades still use the domain rules."""
    from medusa.common import DOWNLOADED, Quality, SKIPPED, WANTED
    library = episode_library
    library.show.paused = False
    monkeypatch.setattr(type(library.show), 'current_qualities', property(lambda self: ([Quality.SDTV], [Quality.HDTV])))
    library.connection.execute('UPDATE tv_episodes SET status = ?', [SKIPPED])
    library.connection.execute('UPDATE tv_episodes SET status = ? WHERE season = 1 AND episode IN (2, 3)', [WANTED])
    library.connection.execute('UPDATE tv_episodes SET manually_searched = 1 WHERE episode = 3')
    library.connection.execute('UPDATE tv_episodes SET status = ?, quality = ? WHERE episode = 4', [DOWNLOADED, Quality.SDTV])
    wanted = library.show.get_wanted_segments()
    assert [episode.episode for episode in wanted[1]] == [2, 4]
    assert len(library.queries) == 1
    assert set(library.show.episodes[1]) == {2, 4}


def test_metadata_batch_is_scoped_to_indexer(episode_library, monkeypatch):
    """Metadata must not touch another indexer's show with the same numeric ID."""
    library = episode_library
    library.connection.execute("UPDATE tv_episodes SET location = '/media/two.mkv' WHERE episode = 2")
    other = {**library.base, 'indexer': 1, 'episode': 99, 'location': '/media/other.mkv'}
    library.connection.execute(f'INSERT INTO tv_episodes VALUES ({",".join("?" for _ in other)})', list(other.values()))
    written = []
    monkeypatch.setattr(Episode, 'create_meta_files', lambda self: written.append((self.indexer, self.episode)))
    library.show._Series__write_episode_nfos()
    assert written == [(3, 2)]
    assert len(library.queries) == 1


@pytest.mark.parametrize('dirty', [False, True])
def test_numbering_changes_refresh_live_objects_without_discarding_worker_edits(
        episode_library, monkeypatch, dirty):
    """Explicit mapping invalidation refreshes clean and dirty retained identities."""
    from medusa import scene_numbering

    library = episode_library
    library.connection.execute('CREATE TABLE scene_numbering (indexer, indexer_id, season, episode, absolute_number, '
                               'scene_season, scene_episode, scene_absolute_number, '
                               'PRIMARY KEY(indexer,indexer_id,season,episode))')
    database = db.DBConnection()
    database.action = lambda sql, args: library.connection.execute(sql, args)
    monkeypatch.setattr(db, 'DBConnection', lambda: database)
    monkeypatch.setattr(scene_numbering, 'xem_refresh', lambda show: None)
    monkeypatch.setattr(library.show, 'erase_cached_parse', lambda: None)
    library.show.scene = True
    episode = library.show.get_all_episodes(season=1)[0]
    assert (episode.scene_season, episode.scene_episode) == (1, 1)
    if dirty:
        episode.name = 'Pending worker title'
    title = episode.name
    scene_numbering.set_scene_numbering(library.show, season=1, episode=1, scene_season=7, scene_episode=8)
    assert library.show.get_episode(1, 1) is episode
    assert (episode.scene_season, episode.scene_episode) == (7, 8)
    assert episode.name == title and episode.dirty is dirty
    scene_numbering.set_scene_numbering(library.show, season=1, episode=1)
    assert (episode.scene_season, episode.scene_episode) == (1, 1)
    assert episode.name == title and episode.dirty is dirty


def test_page_refreshes_invalidated_numbering_from_page_rows(episode_library, monkeypatch):
    """A copied worker object uses updated numbering without per-row SELECTs."""
    from medusa import scene_numbering

    library = episode_library
    library.connection.execute('CREATE TABLE scene_numbering (indexer, indexer_id, season, episode, absolute_number, '
                               'scene_season, scene_episode, scene_absolute_number)')
    monkeypatch.setattr(scene_numbering, 'xem_refresh', lambda show: None)
    library.show.scene = True
    episode = library.show.get_all_episodes(season=1)[0]
    episode.name = 'Pending title'
    library.connection.execute('INSERT INTO scene_numbering VALUES(3,83,1,1,0,6,9,NULL)')
    library.show.flush_episodes()
    library.queries.clear()
    page, total = library.show.get_episode_page(season=1, limit=1)
    assert total == 4 and page[0] is not episode
    assert (page[0].scene_season, page[0].scene_episode) == (6, 9)
    assert page[0].name == episode.name == 'Pending title' and episode.dirty
    assert len(library.queries) == 3  # Count, page, shared manual mappings.
    library.show.scene = False
    library.show.flush_episodes()
    assert (episode.scene_season, episode.scene_episode) == (1, 1)


@pytest.mark.parametrize('absolute', [0, 2, None])
def test_numbering_refresh_preserves_fresh_absolute_fallback(episode_library, absolute):
    """Retained and freshly hydrated episodes must resolve absolute numbering alike."""
    library = episode_library
    library.connection.execute('CREATE TABLE scene_numbering (indexer, indexer_id, season, episode, absolute_number, '
                               'scene_season, scene_episode, scene_absolute_number)')
    library.connection.execute('INSERT INTO scene_numbering VALUES (3,83,1,2,?,NULL,NULL,42)', [absolute])
    library.connection.execute('UPDATE tv_episodes SET absolute_number=?, scene_absolute_number=0 WHERE season=1 AND episode=2',
                               [absolute])
    row = dict(library.connection.execute('SELECT * FROM tv_episodes WHERE season=1 AND episode=2').fetchone())
    episode = library.show.get_episode(1, 2, db_row=row)
    expected = episode.scene_absolute_number
    episode.name = 'Pending edit'
    library.show.flush_episodes()
    assert episode.scene_absolute_number == expected
    fresh = Episode(library.show, 1, 2, db_row=row)
    assert fresh.scene_absolute_number == expected
    assert episode.name == 'Pending edit' and episode.dirty


@pytest.mark.parametrize('scene', [False, True])
def test_new_database_episode_keeps_normalization_and_edit_tracking(episode_library, scene):
    """Fresh row hydration retains property setters, clean state and later edits."""
    show = episode_library.show
    show.scene = scene
    row = {**episode_library.base, 'description': None, 'quality': '8', 'status': '4',
           'scene_season': '7', 'scene_episode': '8', 'scene_absolute_number': '9'}
    numbering = SimpleNamespace(relative=lambda *args: (10, 11), absolute=lambda number: number)
    episode = Episode(show, 1, 1, db_row=row, numbering=numbering)
    assert episode.description == ''
    assert episode.quality == 8 and episode.status == 4
    assert episode.subtitles == ['en', 'nl']
    assert episode.scene_season == (10 if scene else 7)
    assert episode.scene_episode == (11 if scene else 8)
    assert episode.scene_absolute_number == 9
    assert not episode.dirty
    episode.status = 5
    assert episode.dirty
    episode.reset_dirty()
    episode.name = 'An unsaved worker edit'
    assert episode.dirty


@pytest.mark.parametrize('persist', [False, True])
def test_database_episode_tracks_metadata_changes_after_hydration(episode_library, monkeypatch, persist):
    """Filesystem discoveries must dirty the episode after its clean DB load."""
    def check_metadata(episode):
        assert not episode.dirty
        assert episode._defer_save is not persist
        episode.hasnfo = True
        assert episode.dirty
        return True

    monkeypatch.setattr(Episode, 'check_for_meta_files', check_metadata)
    episode = Episode(episode_library.show, 1, 1, db_row=episode_library.base, persist=persist)
    assert episode.hasnfo and episode.dirty
    assert not episode._defer_save


@pytest.mark.parametrize('failure', ['defaults', 'row', 'metadata'])
def test_failed_database_constructor_restores_edit_tracking(episode_library, monkeypatch, failure):
    """Partially initialized objects cannot retain a disabled dirty tracker."""
    row = dict(episode_library.base)
    season = 1
    if failure == 'defaults':
        season = 'invalid season'
    elif failure == 'row':
        row['airdate'] = 0
    else:
        def fail_metadata(episode):
            raise ValueError('metadata failed')

        monkeypatch.setattr(Episode, 'check_for_meta_files', fail_metadata)
    episode = Episode.__new__(Episode)
    with pytest.raises(ValueError):
        episode.__init__(episode_library.show, season, 1, db_row=row, persist=False)
    episode.reset_dirty()
    episode.name = 'Changed after failed construction'
    assert episode.dirty
    assert not episode._defer_save


def test_database_row_ignored_when_initialization_is_disabled(episode_library):
    """Uninitialized worker episodes retain their ordinary dirty defaults."""
    episode = Episode(episode_library.show, 1, 1, db_row={}, initialize=False)
    assert episode.name == '' and episode.dirty
    episode.reset_dirty()
    episode.name = 'New worker episode'
    assert episode.dirty
