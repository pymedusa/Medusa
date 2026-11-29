# coding=utf-8
"""Exercise v4 authentication and metadata conversion with mocked HTTP responses."""

import json
from types import SimpleNamespace

from medusa import app
from medusa.indexers.api import indexerApi
from medusa.indexers.config import INDEXER_TVDBV2
from medusa.indexers.exceptions import IndexerAuthFailed, IndexerShowNotFound, IndexerUnavailable
from medusa.indexers.tvdbv2.api import TVDBv2
from medusa.indexers.tvdbv4.api import TVDBv4
from medusa.indexers.tvdbv4.client import API_BASE_TVDB, TVDBClient
from medusa.metadata.kodi_12plus import KODI_12PlusMetadata
from medusa.session.core import IndexerSession

from mock.mock import Mock

import pytest

from requests.exceptions import ConnectionError


def success(data, next_page=None):
    """Wrap a record in the documented v4 response envelope."""
    return {'status': 'success', 'data': data, 'links': {'next': next_page}}


@pytest.fixture
def api(monkeypatch, requests_mock):
    """Use Medusa's real session and hooks; intercept all network requests."""
    monkeypatch.setattr(app, 'TVDB_V4_API_KEY', 'project-test-key')
    monkeypatch.setattr(app, 'TVDB_API_VERSION', 4)
    monkeypatch.setattr(app, 'TVDB_V4_PIN', '')
    monkeypatch.setattr(app, 'showList', [])
    requests_mock.post(API_BASE_TVDB + '/login', json=success({'token': 'access-token'}))
    return TVDBv4(session=IndexerSession(), cache=False)


def episodes(requests_mock, records, order='official', page=0, next_page=None, language='eng'):
    """Register a translated episode page with exact query matching."""
    return requests_mock.get(
        API_BASE_TVDB + '/series/123/episodes/{0}/{1}?page={2}'.format(order, language, page),
        complete_qs=True, json=success({'series': {'id': 123}, 'episodes': records}, next_page))


def test_login_without_subscription_and_token_reuse(api, requests_mock, caplog):
    """Licensed keys need no PIN, and credentials must not enter POST-body logs."""
    caplog.set_level('DEBUG')
    requests_mock.get(API_BASE_TVDB + '/search', json=success([]))
    assert api.search('Show') is None
    assert api.search('Other') is None
    history = requests_mock.request_history
    assert len(history) == 3
    assert history[0].json() == {'apikey': 'project-test-key'}
    assert 'Authorization' not in history[0].headers
    assert history[1].headers['Authorization'] == 'Bearer access-token'
    assert not history[0].allow_redirects
    assert 'project-test-key' not in caplog.text
    assert 'access-token' not in caplog.text
    assert TVDBClient.for_session(api.config['session']) is api.client


def test_changed_credentials_invalidate_token(api, requests_mock, monkeypatch):
    """Saving new credentials must replace a previously authenticated token."""
    requests_mock.get(API_BASE_TVDB + '/search', json=success([]))
    api.search('Show')
    monkeypatch.setattr(app, 'TVDB_V4_API_KEY', 'new-key')
    monkeypatch.setattr(app, 'TVDB_V4_PIN', 'subscriber-pin')
    api.search('Show')
    logins = [r for r in requests_mock.request_history if r.method == 'POST']
    assert len(logins) == 2
    assert logins[-1].json() == {'apikey': 'new-key', 'pin': 'subscriber-pin'}


def test_missing_project_key_fails_without_network(api, requests_mock, monkeypatch):
    """A subscriber PIN alone cannot authenticate with v4."""
    monkeypatch.setattr(app, 'TVDB_V4_API_KEY', '')
    monkeypatch.setattr(app, 'TVDB_V4_PIN', 'subscriber-pin')
    with pytest.raises(IndexerAuthFailed, match='project API key'):
        api.search('Show')
    assert requests_mock.call_count == 0


def test_expired_token_renews_once(api, requests_mock):
    """Retry a rejected bearer token once using a newly issued token."""
    requests_mock.post(API_BASE_TVDB + '/login', [
        {'json': success({'token': 'old'})}, {'json': success({'token': 'new'})},
    ])
    requests_mock.get(API_BASE_TVDB + '/search', [
        {'status_code': 401}, {'json': success([])},
    ])
    assert api.search('Show') is None
    assert [r.headers.get('Authorization') for r in requests_mock.request_history] == [None, 'Bearer old', None, 'Bearer new']


@pytest.mark.parametrize('status,error,calls', [
    (401, IndexerAuthFailed, 4), (403, IndexerAuthFailed, 2),
    (404, IndexerShowNotFound, 2), (429, IndexerUnavailable, 2),
    (500, IndexerUnavailable, 2), (302, IndexerUnavailable, 2),
])
def test_request_errors_do_not_retry_other_hosts(api, requests_mock, status, error, calls):
    """Report HTTP failures with bounded token renewal."""
    requests_mock.get(API_BASE_TVDB + '/search', status_code=status, headers={'Location': 'https://other.invalid/'})
    with pytest.raises(error):
        api.search('Show')
    assert requests_mock.call_count == calls
    assert all(r.url.startswith(API_BASE_TVDB) for r in requests_mock.request_history)


@pytest.mark.parametrize('response,error', [
    ({'status_code': 401}, IndexerAuthFailed),
    ({'status_code': 403}, IndexerAuthFailed),
    ({'status_code': 503}, IndexerUnavailable),
    ({'json': success({})}, IndexerAuthFailed),
    ({'json': {'status': 'failure', 'data': {}}}, IndexerUnavailable),
    ({'text': 'not JSON'}, IndexerUnavailable),
])
def test_login_failures_are_actionable(api, requests_mock, response, error):
    """Reject failed logins before requesting any metadata."""
    requests_mock.post(API_BASE_TVDB + '/login', **response)
    with pytest.raises(error):
        api.search('Show')
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('response', [
    {'exc': ConnectionError('unavailable')}, {'text': '<html>Unavailable</html>'},
    {'json': {'status': 'failure', 'data': []}}, {'json': success(None)},
])
def test_bad_responses_do_not_look_like_empty_searches(api, requests_mock, response):
    """Distinguish transient failures from successful searches with no matches."""
    requests_mock.get(API_BASE_TVDB + '/search', **response)
    with pytest.raises(IndexerUnavailable):
        api.search('Show')


def test_search_uses_tvdb_id_and_requested_translation(api, requests_mock):
    """Keep stable numeric IDs and normalize external IDs from v4 search results."""
    api.config['language'] = 'fr'
    requests_mock.get(API_BASE_TVDB + '/search?query=Example&type=series', complete_qs=True, json=success([{
        'id': 'series-123', 'tvdb_id': '123', 'name': 'Example',
        'translations': {'fra': 'Exemple'}, 'overviews': {'fra': 'Résumé'},
        'first_air_time': '2020-01-02T00:00:00Z', 'aliases': ['Alias'],
        'thumbnail': 'https://artworks.thetvdb.com/poster.jpg',
        'remote_ids': [{'sourceName': 'IMDB', 'id': 'tt1234567'}, {'sourceName': 'TheMovieDB.com', 'id': '42'}],
    }]))
    result = api.search('Example')[0]
    assert (result['id'], result['seriesname'], result['firstaired']) == (123, 'Exemple', '2020-01-02')
    assert result['overview'] == 'Résumé'
    assert result['externals'] == {'imdb_id': 1234567, 'tmdb_id': 42}


def test_existing_indexer_identity_and_localized_show(api, requests_mock):
    """The migration must retain tvdb slugs and existing series/episode IDs."""
    configured = indexerApi(INDEXER_TVDBV2)
    assert isinstance(configured.indexer(episodes=False), TVDBv4)
    assert configured.config['identifier'] == 'tvdb'
    api.config.update(language='fr', episodes_enabled=False)
    requests_mock.get(API_BASE_TVDB + '/series/123/extended?meta=translations', complete_qs=True, json=success({
        'id': 123, 'name': 'Original', 'lastUpdated': '2025-01-01 00:00:00',
        'translations': {'nameTranslations': [{'language': 'fra', 'name': 'Titre'}],
                         'overviewTranslations': [{'language': 'eng', 'overview': 'English fallback'}]},
        'latestNetwork': {'id': 3, 'name': 'Network'}, 'status': {'name': 'Continuing'},
        'remoteIds': [{'sourceName': 'IMDB', 'id': 'tt1234567'}],
    }))
    show = api[123]
    assert (show['id'], show['seriesname'], show['overview']) == (123, 'Titre', 'English fallback')
    assert show['lastupdated'] == 1735689600
    assert show['imdb_id'] == 1234567


def test_all_episode_pages_and_special_season(api, requests_mock):
    """Season zero and absolute numbers survive pagination and season filtering."""
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 1, 'number': 2}], next_page='https://other.invalid/?page=1')
    episodes(requests_mock, [{'id': 2, 'seasonNumber': 0, 'number': 1, 'name': 'Special', 'absoluteNumber': 9}], page=1)
    api._get_episodes(123, aired_season=0)
    assert set(api.shows[123]) == {0}
    assert api.shows[123][0][1]['id'] == 2
    assert api.shows[123][0][1]['absolute_number'] == 9
    assert all(r.url.startswith(API_BASE_TVDB) for r in requests_mock.request_history)


@pytest.mark.parametrize('next_page', ['broken', 'https://other.invalid/?page=0', -1])
def test_invalid_pagination_aborts_without_partial_episodes(api, requests_mock, next_page):
    """Invalid pagination must not cause partial episode lists to replace a library."""
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 1, 'number': 1}], next_page=next_page)
    with pytest.raises(IndexerUnavailable):
        api._get_episodes(123)
    assert 123 not in api.shows


@pytest.mark.parametrize('ignore,expected_seasons', [(True, {2}), (False, {0, 2})])
def test_dvd_order_and_missing_dvd_policy(api, requests_mock, monkeypatch, ignore, expected_seasons):
    """DVD coordinates must preserve aired metadata and the existing fallback policy."""
    api.config['dvdorder'] = True
    monkeypatch.setattr(app, 'TVDB_DVD_ORDER_EP_IGNORE', ignore)
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 1, 'number': 4}, {'id': 2, 'seasonNumber': 1, 'number': 5}])
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 2, 'number': 1}], order='dvd')
    api._get_episodes(123)
    assert set(api.shows[123]) == expected_seasons
    assert api.shows[123][2][1]['episodenumber'] == 4
    assert api.shows[123][2][1]['id'] == 1


def test_dvd_season_filter_uses_dvd_coordinates(api, requests_mock):
    """A scheduled DVD season refresh must not filter by aired season numbers."""
    api.config['dvdorder'] = True
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 1, 'number': 4}])
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 2, 'number': 1}], order='dvd')
    api._get_episodes(123, aired_season=[2])
    assert api.shows[123][2][1]['id'] == 1


def test_extended_episode_metadata_keeps_aired_coordinates(api, requests_mock, monkeypatch):
    """Enrich on-disk episodes without adopting the series' alternate default order."""
    series = Mock(indexer=1, indexerid=123)
    series.get_all_episodes.return_value = [Mock(indexerid=1)]
    monkeypatch.setattr(app, 'showList', [series])
    monkeypatch.setattr('medusa.indexers.tvdbv4.api.needs_metadata', lambda ep: True)
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 1, 'number': 4, 'absoluteNumber': 9}])
    requests_mock.get(API_BASE_TVDB + '/episodes/1/extended', json=success({
        'id': 1, 'seasonNumber': 9, 'number': 9,
        'translations': {'nameTranslations': [{'language': 'eng', 'name': 'Episode'}]},
        'characters': [{'peopleType': 'Writer', 'personName': 'Writer Name'}],
    }))
    api._get_episodes(123)
    episode = api.shows[123][1][4]
    assert (episode['episodename'], episode['writer'], episode['absolute_number']) == ('Episode', 'Writer Name', 9)


def test_cast_and_artwork_mapping(api, requests_mock):
    """Select series artwork and resolve season artwork IDs into Medusa's layout."""
    requests_mock.get(API_BASE_TVDB + '/series/123/extended', json=success({
        'id': 123, 'name': 'Show',
        'seasons': [{'id': 501, 'number': 0, 'type': {'type': 'official'}}],
        'characters': [{'peopleType': 'Actor', 'peopleId': 8, 'personName': 'Name', 'name': 'Role', 'personImgURL': 'head.jpg'}],
        'artworks': [
            {'id': 1, 'type': 2, 'image': 'poster.jpg', 'thumbnail': 'thumb.jpg', 'language': 'eng'},
            {'id': 2, 'type': 2, 'image': 'special.jpg', 'seasonId': 501},
            {'id': 3, 'type': 2, 'image': 'foreign.jpg', 'language': 'fra'},
            {'id': 4, 'type': 2, 'image': 'unknown-season.jpg', 'seasonId': 999},
        ],
    }))
    requests_mock.get(API_BASE_TVDB + '/artwork/types', json=success([{'id': 2, 'name': 'Series Poster', 'width': 680, 'height': 1000}]))
    api.config.update(episodes_enabled=False, actors_enabled=True, banners_enabled=True)
    show = api[123]
    assert show['poster'] == 'poster.jpg'
    assert show['poster_thumb'] == 'thumb.jpg'
    assert show['_banners']['season']['680x1000'][0][2]['_bannerpath'] == 'special.jpg'
    assert list(show['_banners']['poster']['680x1000']) == [1]
    assert show['_actors'][0]['name'] == 'Name'
    assert show['_actors'][0]['role'] == 'Role'


def test_updates_include_episode_only_changes_and_all_pages(api, requests_mock, monkeypatch):
    """Episode changes must schedule their parent series, filtering unrelated shows."""
    monkeypatch.setattr('medusa.indexers.tvdbv4.api.time.time', lambda: 2000000000)
    for entity, data in [('series', [{'recordId': 123}, {'recordId': 999}]), ('episodes', [{'recordId': 1, 'seriesId': 456}])]:
        requests_mock.get(API_BASE_TVDB + '/updates?since=1999999900&type={0}&page=0'.format(entity), complete_qs=True,
                          json=success(data, '?page=1'))
        requests_mock.get(API_BASE_TVDB + '/updates?since=1999999900&type={0}&page=1'.format(entity), complete_qs=True,
                          json=success([]))
    shows = [SimpleNamespace(indexerid=123), SimpleNamespace(indexerid=456)]
    assert api.get_last_updated_series(1999999900, filter_show_list=shows) == [123, 456]
    assert requests_mock.call_count == 5


def test_stale_update_window_refreshes_library_without_api(api, requests_mock):
    """The v4 feed cannot recover changes older than 90 days."""
    assert api.get_last_updated_series(1, filter_show_list=[SimpleNamespace(indexerid=123)]) == [123]
    assert requests_mock.call_count == 0


def test_updated_seasons_and_specials(api, requests_mock):
    """Compare ISO update times and retain the special season in scheduled updates."""
    episodes(requests_mock, [
        {'id': 1, 'seasonNumber': 0, 'number': 1, 'lastUpdated': '2025-01-02T00:00:00Z'},
        {'id': 2, 'seasonNumber': 1, 'number': 1, 'lastUpdated': '2024-01-02T00:00:00Z'},
    ])
    assert api.get_last_updated_seasons([123], from_time=1735689600) == {123: [0]}


@pytest.mark.parametrize('version', [2, 4])
def test_kodi_episodeguide_matches_selected_version(api, requests_mock, monkeypatch, version):
    """Keep v2's guide format and provide a JSON ID map for v4."""
    monkeypatch.setattr(app, 'TVDB_API_VERSION', version)
    api.config['episodes_enabled'] = False
    requests_mock.get(API_BASE_TVDB + '/series/123/extended', json=success({'id': 123, 'name': 'Show'}))
    metadata = KODI_12PlusMetadata()
    monkeypatch.setattr(metadata, '_get_show_data', lambda series: api[123])
    series = SimpleNamespace(indexer=1, identifier=SimpleNamespace(indexer=SimpleNamespace(slug='tvdb'), id=123),
                             externals={}, imdb_info={})
    root = metadata._show_data(series).getroot()
    if version == 4:
        assert json.loads(root.find('episodeguide').text) == {'tvdb': '123'}
        assert root.find('episodeguide/url') is None
    else:
        assert root.find('episodeguide/url').text.startswith('https://api.thetvdb.com/login?')
        assert root.find('episodeguide/url').get('post') == 'yes'
    assert root.find('uniqueid').text == '123'


@pytest.mark.parametrize('poster,expected_default', [('https://artworks.thetvdb.com/poster.jpg', None), (None, 'trakt-default.png')])
def test_trakt_recommendations_use_v4_poster(api, requests_mock, monkeypatch, poster, expected_default):
    """A cached recommendation client must follow the selected API version."""
    from medusa.show.recommendations import trakt

    api.config['episodes_enabled'] = False
    requests_mock.get(API_BASE_TVDB + '/series/123/extended', json=success({'id': 123, 'name': 'Show', 'image': poster}))
    popular = trakt.TraktPopular()
    popular.tvdb_api = TVDBv2(session=IndexerSession(), cache=False, episodes=False)
    monkeypatch.setattr(popular, 'check_cache_for_poster', lambda tvdb_id: False)
    monkeypatch.setattr(trakt.missing_posters, 'has', lambda tvdb_id: False)
    recommended = Mock()
    monkeypatch.setattr(trakt, 'RecommendedShow', Mock(return_value=recommended))
    show = SimpleNamespace(trakt=456, tvdb=123, title='Show', ratings={'rating': 5, 'votes': 1},
                           ids={'ids': {'slug': 'show', 'tvdb': 123}}, genres=[], overview='', country='us', language='en')
    result = popular._create_recommended_show.__wrapped__(popular, show)
    assert result is recommended
    assert isinstance(popular.tvdb_api, TVDBv4)
    recommended.cache_image.assert_called_once_with(poster or '', default=expected_default)


def test_failed_show_load_is_retried_instead_of_caching_partial_data(api, requests_mock):
    """A later-page outage must not make the next access silently return fewer episodes."""
    requests_mock.get(API_BASE_TVDB + '/series/123/extended', json=success({'id': 123, 'name': 'Show'}))
    episodes(requests_mock, [{'id': 1, 'seasonNumber': 1, 'number': 1}], next_page='?page=1')
    requests_mock.get(API_BASE_TVDB + '/series/123/episodes/official/eng?page=1', complete_qs=True, status_code=503)
    with pytest.raises(IndexerUnavailable):
        api[123]
    assert 123 not in api.shows
    episodes(requests_mock, [{'id': 2, 'seasonNumber': 1, 'number': 2}], page=1)
    assert set(api[123][1]) == {1, 2}
