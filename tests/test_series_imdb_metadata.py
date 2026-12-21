# coding=utf-8
"""Regression tests for series loading with malformed IMDb metadata."""
from __future__ import unicode_literals

import threading
from datetime import date
from types import SimpleNamespace

from medusa import app
from medusa.common import SKIPPED
from medusa.indexers.base import Show
from medusa.indexers.config import INDEXER_IMDB, INDEXER_TVDBV2
from medusa.indexers.tvdbv2.api import TVDBv2
from medusa.queues import show_queue
from medusa.tv import episode as episode_module
from medusa.tv import series as series_module
from medusa.tv.series import Series, SeriesIdentifier

from mock.mock import MagicMock, Mock

import pytest


@pytest.fixture
def isolated_series(monkeypatch):
    """Create a real Series while isolating database, external lookup and cache writes."""
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', 0)
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    monkeypatch.setattr(Series, 'init_search_templates', Mock())
    monkeypatch.setattr(series_module, 'get_externals', Mock(return_value={}))
    monkeypatch.setattr(series_module, 'Imdb', Mock())
    monkeypatch.setattr(series_module.helpers, 'title_to_imdb', Mock(return_value=None))
    series_module.Imdb.return_value.get_title.return_value = None
    series = Series(INDEXER_TVDBV2, 457780, quality=1, season_folders=1)
    monkeypatch.setattr(series, '_save_externals_to_db', Mock())
    return series


@pytest.mark.parametrize('saved, fetched, expected', [
    ('', 'Recovered plot', 'Recovered plot'),
    ('Saved overview', 'Another plot', 'Saved overview'),
    ('Saved overview', None, 'Saved overview'),
])
def test_imdb_metadata_can_fill_an_empty_primary_overview(isolated_series, saved, fetched, expected):
    """Do not hide a successful same-title plot behind a blank from an older import."""
    isolated_series.indexer = INDEXER_IMDB
    isolated_series.imdb_id = 'tt0457780'
    isolated_series.plot = saved
    client = series_module.Imdb.return_value
    client.failed_fields = {}
    client.get_title.return_value = {'plot': {'outline': {'text': fetched}}}
    client.get_title_genres.return_value = {}
    isolated_series.load_imdb_info()
    assert isolated_series.plot == expected


def test_imdb_blank_overview_falls_back_to_stored_plot_until_explicit_clear(isolated_series, monkeypatch):
    """Support old empty overviews without undoing an intentional clear on refresh."""
    for prop in ('prev_airdate', 'next_airdate', 'poster', 'banner'):
        monkeypatch.setattr(Series, prop, None)
    monkeypatch.setattr(Series, 'aliases_to_json', [])
    monkeypatch.setattr(Series, 'xem_numbering', {})
    monkeypatch.setattr(series_module.db, 'DBConnection', Mock(side_effect=AssertionError('Unexpected database lookup')))
    show = isolated_series
    show.indexer = INDEXER_IMDB
    show.name = 'Example'
    show.imdb_id = 'tt0457780'
    show.imdb_info = {'imdb_id': show.imdb_id, 'year': 2022, 'plot': 'Saved plot'}
    show.plot = ''
    assert show.to_json()['plot'] == 'Saved plot'
    indexed = Show()
    indexed.data.update(seriesname=show.name, id=show.series_id, overview='')
    api = MagicMock(indexer=INDEXER_IMDB)
    api.__getitem__.return_value = indexed
    show.load_from_indexer(tvapi=api)
    assert show.to_json()['plot'] == ''
    assert show.imdb_plot == ''
    show.imdb_info = {'imdb_id': 'tt1234567', 'plot': 'Different title'}
    assert show.to_json()['plot'] == ''


@pytest.mark.parametrize('external, raw, expected', [
    (6135388, 'tt7654321', 'tt6135388'),
    ('tt6135388', {'invalid': True}, 'tt6135388'),
    (None, 'tt6135388/episodes/?season=2&ref_=ttep', 'tt6135388'),
    (None, 'https://www.imdb.com/title/tt6135388/episodes/', 'tt6135388'),
    (None, 'tt6135388,tt7654321', 'tt6135388'),
    (None, 6135388, 'tt6135388'),
    (None, 0, 'tt0000000'),
    ('invalid', 'tt6135388', 'tt6135388'),
    (None, 'ttinvalid', None),
    (None, {'invalid': True}, None),
    (None, True, None),
    (None, None, None),
    ('invalid', 'invalid', None),
])
def test_series_normalizes_fallback_and_preserves_external_precedence(isolated_series, external, raw, expected):
    """Use a normalized external first, then a normalized raw indexer value."""
    indexed_show = Show()
    indexed_show.data.update({
        'seriesname': 'Test Show',
        'status': 'Continuing',
        'imdb_id': raw,
        'externals': {'imdb_id': external},
    })
    api = MagicMock(indexer=INDEXER_TVDBV2)
    api.__getitem__.return_value = indexed_show
    isolated_series.indexer_api = api

    isolated_series.load_from_indexer(tvapi=api)

    assert expected == isolated_series.imdb_id
    isolated_series.load_imdb_info()
    if expected:
        series_module.Imdb.return_value.get_title.assert_called_once_with(expected)
        series_module.helpers.title_to_imdb.assert_not_called()
    else:
        series_module.Imdb.return_value.get_title.assert_not_called()
        series_module.helpers.title_to_imdb.assert_called_once_with('Test Show', 0, series_module.Imdb.return_value)


@pytest.mark.parametrize('raw, expected', [
    ('tt6135388/episodes/?season=2&ref_=ttep', 'tt6135388'),
    ({'invalid': True}, None),
    ('ttinvalid', None),
    (None, None),
])
def test_tvdb_metadata_reaches_series_and_imdb_loading_safely(monkeypatch, isolated_series, raw, expected):
    """Exercise the real TVDB metadata conversion and Series add-time loading methods."""
    api = TVDBv2(session=MagicMock(), cache=False, episodes=False)
    api.indexer = INDEXER_TVDBV2
    response = Mock(return_value={'series': {
        'id': 457780,
        'seriesname': 'Test Show',
        'imdb_id': raw,
        'firstaired': '2025-01-01',
        'network': 'Test Network',
        'overview': 'Test overview',
        'status': 'Continuing',
    }})
    monkeypatch.setattr(api, '_get_show_by_id', response)
    isolated_series.indexer_api = api

    isolated_series.load_from_indexer(tvapi=api)
    isolated_series.load_imdb_info()

    response.assert_called_once_with(457780, request_language='en')
    assert expected == isolated_series.imdb_id
    assert 'Test Network' == isolated_series.network
    assert 'Test overview' == isolated_series.plot
    assert 2025 == isolated_series.start_year
    assert ('Continuing', 'Test Show') == (isolated_series.status, isolated_series.name)
    if expected:
        series_module.Imdb.return_value.get_title.assert_called_once_with(expected)
    else:
        series_module.Imdb.return_value.get_title.assert_not_called()
        series_module.helpers.title_to_imdb.assert_called_once_with('Test Show', 2025, series_module.Imdb.return_value)


@pytest.mark.parametrize('initial, search_result, expected', [
    ('tt6135388,tt7654321', None, 'tt6135388'),
    ('ttinvalid', None, None),
    ({'invalid': True}, None, None),
    (None, {'invalid': True}, None),
    (None, 'ttinvalid', None),
    (None, 6135388, 'tt6135388'),
    (None, 'tt6135388,tt7654321', 'tt6135388'),
    (None, 'tt6135388/episodes/?season=2&ref_=ttep', 'tt6135388'),
])
def test_imdb_loading_normalizes_chosen_identifier(isolated_series, initial, search_result, expected):
    """Normalize existing or searched identifiers before invoking IMDb."""
    isolated_series.imdb_id = initial
    series_module.helpers.title_to_imdb.return_value = search_result

    isolated_series.load_imdb_info()

    assert expected == isolated_series.imdb_id
    if expected:
        series_module.Imdb.return_value.get_title.assert_called_once_with(expected)
    else:
        series_module.Imdb.return_value.get_title.assert_not_called()


@pytest.mark.parametrize('raw, expected', [
    ('tt6135388', 6135388),
    ('tt6135388/episodes/?season=2&ref_=ttep', 6135388),
    ('ttinvalid', None),
    ({'invalid': True}, None),
])
def test_external_mapping_does_not_save_rejected_imdb_id(monkeypatch, isolated_series, raw, expected):
    """Save valid mappings without inserting NULL for rejected IMDb metadata."""
    connection = Mock()
    monkeypatch.setattr(series_module.db, 'DBConnection', Mock(return_value=connection))
    isolated_series.externals = {'imdb_id': raw, 'tvdb_id': 457780}

    Series._save_externals_to_db(isolated_series)

    assert expected == isolated_series.externals['imdb_id']
    queries = connection.mass_action.call_args[0][0]
    mapped_ids = [query[1][2] for query in queries]
    assert ([457780] if expected is None else [expected, 457780]) == mapped_ids


@pytest.mark.parametrize('raw, expected', [
    ('tt6135388/episodes/?season=2&ref_=ttep', 'tt6135388'),
    ({'invalid': True}, None),
])
def test_add_queue_completes_with_malformed_tvdb_imdb_metadata(monkeypatch, isolated_series, raw, expected):
    """Continue actual show addition through metadata loading, save and showAdded."""
    # QueueItem.finish renames its worker thread; restore the pytest thread afterward.
    monkeypatch.setattr(threading.current_thread(), 'name', threading.current_thread().name)
    api = TVDBv2(session=MagicMock(), cache=False, episodes=False)
    api.indexer = INDEXER_TVDBV2
    monkeypatch.setattr(api, '_get_show_by_id', Mock(return_value={'series': {
        'id': 457780,
        'seriesname': 'Test Show',
        'imdb_id': raw,
        'status': 'Continuing',
    }}))
    isolated_series.indexer_api = api
    monkeypatch.setattr(Series, 'from_identifier', Mock(return_value=isolated_series))
    monkeypatch.setattr(SeriesIdentifier, 'get_indexer_api', Mock(return_value=api))
    # Keep metadata loading real; isolate later filesystem, database and service work.
    for method in ('configure', 'save_to_db', 'load_episodes_from_indexer', 'write_metadata',
                   'update_metadata', 'populate_cache', 'flush_episodes', 'sync_trakt', 'add_scene_numbering'):
        monkeypatch.setattr(isolated_series, method, Mock())
    monkeypatch.setattr(isolated_series, 'to_json', Mock(return_value={'id': 'tvdb457780'}))
    monkeypatch.setattr(show_queue, 'build_name_cache', Mock())
    messages = Mock()
    monkeypatch.setattr(show_queue.ws, 'Message', messages)
    queue_item = show_queue.QueueItemAdd(
        INDEXER_TVDBV2, 457780, None, default_status=SKIPPED, default_status_after=SKIPPED
    )

    queue_item.run()

    assert queue_item.success
    assert isolated_series in app.showList
    isolated_series.save_to_db.assert_called_once_with()
    isolated_series.load_episodes_from_indexer.assert_called_once_with(tvapi=api)
    assert expected == isolated_series.imdb_id
    assert any(call.args == ('showAdded', {'id': 'tvdb457780'}) for call in messages.call_args_list)
    if expected:
        series_module.Imdb.return_value.get_title.assert_called_once_with(expected)
    else:
        series_module.Imdb.return_value.get_title.assert_not_called()


@pytest.mark.parametrize('indexer, fields, expected', [
    (INDEXER_IMDB, {}, ('AMC', 48)),
    (INDEXER_IMDB, {'network': 'NBC', 'network_inferred': True}, ('AMC', 48)),
    (INDEXER_IMDB, {'network': None, 'runtime': None}, ('AMC', 48)),
    (INDEXER_IMDB, {'network': '', 'runtime': 0}, ('', 0)),
    (INDEXER_IMDB, {'network': 'NBC', 'runtime': 45}, ('NBC', 45)),
    (INDEXER_TVDBV2, {}, ('', 0)),
])
def test_imdb_refresh_preserves_missing_network_and_runtime(isolated_series, indexer, fields, expected):
    """Only IMDb refreshes should preserve missing network and runtime values."""
    isolated_series.indexer = indexer
    isolated_series.network = 'AMC'
    isolated_series.runtime = 48
    isolated_series.genre = 'Drama'
    isolated_series.plot = 'Saved plot'
    isolated_series.status = 'Ended'
    indexed_show = Show()
    indexed_show.data.update({'seriesname': 'Test Show', 'id': isolated_series.series_id})
    if indexer != INDEXER_IMDB:
        indexed_show.data['status'] = 'Continuing'
    indexed_show.data.update(fields)
    api = MagicMock(indexer=indexer)
    api.__getitem__.return_value = indexed_show
    isolated_series.indexer_api = api

    isolated_series.load_from_indexer(tvapi=api)

    assert (isolated_series.network, isolated_series.runtime) == expected
    if fields.get('network_inferred'):
        isolated_series.network = ''
        isolated_series.load_from_indexer(tvapi=api)
        assert isolated_series.network == 'NBC'
    assert isolated_series.status == ('Ended' if indexer == INDEXER_IMDB else 'Continuing')
    assert (isolated_series.genre, isolated_series.plot) == (('Drama', 'Saved plot') if indexer == INDEXER_IMDB else ('', ''))


@pytest.mark.parametrize('indexer, expected', [(INDEXER_IMDB, {5: {0: True}}), (INDEXER_TVDBV2, {})])
def test_imdb_reconciles_against_one_listing(isolated_series, monkeypatch, indexer, expected):
    """A second response must not invalidate the IMDb IDs checked for deletion."""
    show = isolated_series
    show.indexer = indexer
    show.indexer_api = {show.series_id: {5: {0: {}}}}

    def new_client():
        show.indexer_api = {show.series_id: {}}

    monkeypatch.setattr(show, 'create_indexer', new_client)
    monkeypatch.setattr(show, 'save_to_db', Mock())

    assert show.load_episodes_from_indexer() == expected


def test_imdb_network_logs_only_conflicting_inference(isolated_series, imdb_warnings):
    """Explain a rejected replacement once without logging routine same-network refreshes."""
    imdb_warnings.set_level('DEBUG', logger='medusa.tv.series')
    isolated_series.indexer = INDEXER_IMDB
    isolated_series.network = 'AMC'
    indexed_show = Show()
    indexed_show.data.update({'seriesname': 'Test Show', 'status': 'Continuing', 'id': isolated_series.series_id,
                              'network': 'NBC', 'network_inferred': True})
    api = MagicMock(indexer=INDEXER_IMDB)
    api.__getitem__.return_value = indexed_show
    isolated_series.indexer_api = api
    isolated_series.load_from_indexer(tvapi=api)
    indexed_show.data['network'] = 'AMC'
    isolated_series.load_from_indexer(tvapi=api)
    messages = [record.getMessage() for record in imdb_warnings.records if 'kept saved network' in record.getMessage()]
    assert len(messages) == 1
    assert 'Test Show' in messages[0] and 'AMC' in messages[0] and 'NBC' in messages[0]
    assert isolated_series.network == 'AMC'


@pytest.mark.parametrize('indexer, old_id, expected', [
    (INDEXER_IMDB, 959621, date(2008, 1, 20)),
    (INDEXER_IMDB, 1234567, date.min),
    (INDEXER_TVDBV2, 959621, date.min),
])
def test_incomplete_imdb_airdate_preserves_only_same_episode(monkeypatch, create_tvshow, create_tvepisode, indexer, old_id, expected):
    """A partial date should not erase a known date or copy it to a different episode."""
    show = create_tvshow(indexer=indexer, indexerid=903747)
    episode = create_tvepisode(show, 1, 1)
    episode.airdate = date(2008, 1, 20)
    episode.name = 'Pilot'
    episode.description = 'Old description'
    episode.indexerid = old_id
    monkeypatch.setattr(episode_module, 'get_scene_absolute_numbering', Mock(return_value=1))
    monkeypatch.setattr(episode, '_load_scene_numbering', Mock())
    monkeypatch.setattr(episode, 'save_to_db', Mock())
    episode.load_from_indexer(cached_season={1: SimpleNamespace(id=959621, episodename=None)})
    assert episode.airdate == expected
    assert (episode.name, episode.description) == (('Pilot', 'Old description') if expected != date.min else ('', ''))

    episode.load_from_indexer(cached_season={1: SimpleNamespace(id=959621, episodename='Updated', overview='')})
    assert (episode.name, episode.description) == ('Updated', '')

    if indexer == INDEXER_TVDBV2:
        record = SimpleNamespace(id=959621, episodename=None, overview=None)
        episode.load_from_indexer(cached_season={1: record})
        assert record.episodename == '' and episode.description is None
