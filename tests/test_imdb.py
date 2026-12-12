# coding=utf-8
"""Tests for medusa/imdb.py."""
from __future__ import unicode_literals

import os.path
import tempfile
from datetime import date
from types import SimpleNamespace
from urllib.parse import quote

from diskcache_community import Cache, Disk

from imdbpie import ImdbAPIError

from medusa import helpers, imdb
from medusa.indexers.imdb.api import Imdb as ImdbIndexer

import pytest

from requests import Session
from requests.exceptions import HTTPError, Timeout


BASE = 'https://api.imdbws.com'
SUGGESTIONS = 'https://v2.sg.media-imdb.com/suggestion/x/'
TITLE_AUXILIARY = BASE + '/template/imdb-ios-writable/title-auxiliary-v31.jstl/render'
SQUID_GAME = {'id': 'tt10919420', 'l': 'Squid Game', 'q': 'TV series', 'qid': 'tvSeries', 'y': 2021}
KOREAN_TITLE = '오징어 게임'
KOREAN_SEARCH = SUGGESTIONS + quote('오징어+게임') + '.json'
SQUID_AUXILIARY = {
    'id': '/title/tt10919420/', 'titleType': 'tvSeries', 'year': 2021,
    'title': 'Ojing-eo geim', 'originalTitle': 'Ojing-eo geim',
    'alternateTitlesSample': ['Squid Game', KOREAN_TITLE], 'alternateTitlesCount': 72,
}
CREDENTIALS = {
    'accessKeyId': 'example',
    'secretAccessKey': 'secret',
    'sessionToken': 'session',
    'expirationTimeStamp': '2099-01-01T00:00:00Z',
}


@pytest.fixture
def credentials(app_config, tmp_path, requests_mock):
    """Keep the real credential cache in the test directory."""
    app_config('CACHE_DIR', str(tmp_path))
    return requests_mock.post(BASE + '/authentication/credentials/temporary/ios82', json={'resource': CREDENTIALS})


@pytest.mark.parametrize('cache_dir', ['/opt/medusa/data/cache', None])
def test_imdb_cache_dir(app_config, cache_dir):
    """Keep credentials in their own directory even before the cache is configured."""
    app_config('CACHE_DIR', cache_dir)
    assert imdb.Imdb()._cachedir == os.path.join(cache_dir or tempfile.gettempdir(), 'diskcache')


def test_imdb_episode_requests_use_signature_v4(credentials, requests_mock):
    """Verify that both episode endpoints use Signature V4 with the temporary credentials."""
    client = imdb.Imdb()
    episodes = {'seasons': [{'season': 1, 'episodes': [{'season': 1, 'episode': 1}]}]}
    requests_mock.get(BASE + '/title/tt0472954/episodes', json={'resource': episodes})
    details = {'episodes': [{'episodeNumber': 1, 'rating': 8.0, 'ratingCount': 123}]}
    requests_mock.get(BASE + '/template/imdb-ios-writable/tv-episodes-v2.jstl/render', json=details)

    assert client.get_title_episodes('tt0472954') == episodes
    assert client.get_title_episodes_detailed('tt0472954', 1) == details
    assert credentials.call_count == 1
    for request in requests_mock.request_history[1:]:
        headers = request.headers
        assert headers['X-Amz-Security-Token'] == 'session'
        scope = 'AWS4-HMAC-SHA256 Credential=example/{0}/us-east-1/imdbapi/aws4_request'.format(headers['X-Amz-Date'][:8])
        assert headers['Authorization'].startswith(scope)


def test_indexer_reuses_existing_credentials_and_refreshes_unreadable_entries(credentials, requests_mock, tmp_path):
    """Use the same credential directory for indexing and metadata lookups."""
    session = Session()
    client = ImdbIndexer(session=session).imdb_api
    assert client.session is session
    directory = str(tmp_path / 'diskcache')
    assert client._cachedir == directory
    requests_mock.get(BASE + '/title/tt0472954/episodes', json={'resource': {'seasons': []}})
    with Cache(directory, disk=Disk) as cache:
        cache['imdbpie-credentials'] = CREDENTIALS
    assert client.get_title_episodes('tt0472954') == {'seasons': []}
    assert credentials.call_count == 0

    # A legacy object outside SafeDisk's allowed types should be a cache miss.
    with Cache(directory, disk=Disk) as cache:
        cache['imdbpie-credentials'] = SimpleNamespace()
    assert client.get_title_episodes('tt0472954') == {'seasons': []}
    assert imdb.Imdb().get_title_episodes('tt0472954') == {'seasons': []}
    assert credentials.call_count == 1


def test_title_cache_isolated_until_expiry(credentials, requests_mock, monkeypatch):
    """Title and genre lookups share the API redirect check, including eight-digit IDs."""
    now = 1000
    monkeypatch.setattr('imdbpie.imdbpie.time', SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr('imdbpie.imdbpie.date', SimpleNamespace(today=lambda: date(2026, 1, 1)))
    client = imdb.Imdb()
    title = 'tt12345678'
    base = {'id': '/title/tt12345678/', 'title': 'Example', 'titleType': 'tvSeries'}
    auxiliary = requests_mock.get(TITLE_AUXILIARY, json=base)
    details = requests_mock.get(BASE + '/title/tt12345678/auxiliary', [
        {'json': {'resource': {'base': base}}},
        {'json': {'resource': {'base': dict(base, title='Updated')}}},
    ])
    requests_mock.get(BASE + '/title/tt12345678/genres', json={'resource': {'genres': ['Comedy']}})

    result = client.get_title(title)
    result['base']['title'] = 'Changed locally'
    assert client.get_title_genres(title) == {'genres': ['Comedy']}
    now += 299
    assert client.get_title(title)['base']['title'] == 'Example'
    assert auxiliary.call_count == details.call_count == 1
    now += 1
    assert client.get_title(title)['base']['title'] == 'Updated'
    assert auxiliary.call_count == details.call_count == 2
    assert credentials.call_count == 1


def test_title_lookup_retries_after_forbidden(credentials, requests_mock):
    """A failed redirect check must not poison the next request."""
    client = imdb.Imdb()
    base = {'id': '/title/tt0472954/', 'titleType': 'tvSeries'}
    requests_mock.get(TITLE_AUXILIARY, [{'status_code': 403}, {'json': base}])
    requests_mock.get(BASE + '/title/tt0472954/auxiliary', json={'resource': {'base': base}})

    with pytest.raises(ImdbAPIError, match='403'):
        client.get_title('tt0472954')
    assert client.get_title('tt0472954') == {'base': base}


@pytest.mark.parametrize('query', [
    '오징어 게임', '사관은 논한다', '브래지어 끈이 내려갔다', '이정재',
    'München', 'Кухня', 'Léon', 'Breaking Bad', '1899',
])
def test_imdb_public_search_preserves_unicode_and_filters_results(requests_mock, query):
    """Send only the public suggestion request, using the supplied session and locale."""
    url = SUGGESTIONS + quote(query.replace(' ', '+'), safe='') + '.json'
    requests_mock.get(url, json={'d': [
        SQUID_GAME,
        {'id': 'nm0497631', 'l': 'Lee Jung-jae'},
        {'id': '/best-of/', 'l': 'Best Of'},
    ]})
    with Session() as session:
        session.headers['X-Test-Session'] = 'configured'
        client = imdb.Imdb(locale='ko_KR', session=session)
        assert client.search_for_title(query) == [
            {'title': 'Squid Game', 'year': '2021', 'imdb_id': 'tt10919420', 'type': 'TV series'}
        ]
        assert client.search_for_name(query) == [{'name': 'Lee Jung-jae', 'imdb_id': 'nm0497631'}]

    assert requests_mock.call_count == 2
    for request in requests_mock.request_history:
        assert request.timeout == 30
        assert request.headers['Accept-Language'] == 'ko_KR'
        assert request.headers['X-Test-Session'] == 'configured'
        assert 'Authorization' not in request.headers
        assert 'X-Amz-Security-Token' not in request.headers


@pytest.mark.parametrize('query', ['', '   ', '!?/', '___', '🎬'])
def test_imdb_search_skips_unsearchable_queries(requests_mock, query):
    """Do not contact IMDb for a query with no letters or numbers."""
    client = imdb.Imdb()
    assert client.search_for_title(query) == []
    assert client.search_for_name(query) == []
    assert not requests_mock.called


@pytest.mark.parametrize('response', [{}, {'d': []}])
def test_imdb_empty_suggestions(requests_mock, response):
    """Preserve the indexer and metadata lookup's no-match behavior."""
    requests_mock.get(SUGGESTIONS + quote('서울') + '.json', json=response)
    indexer = ImdbIndexer(session=Session())
    assert indexer.search('서울') is None
    assert helpers.title_to_imdb('서울', 2025, indexer.imdb_api) is None
    assert requests_mock.call_count == 2


@pytest.mark.parametrize('response, error', [
    ({'status_code': 503, 'text': 'Unavailable'}, HTTPError),
    ({'exc': Timeout}, Timeout),
    ({'text': 'invalid json'}, ValueError),
])
def test_imdb_search_propagates_failures(requests_mock, response, error):
    """A failed request must be distinguishable from a successful empty search."""
    requests_mock.get(SUGGESTIONS + 'Example.json', **response)
    with pytest.raises(error):
        imdb.Imdb().search_for_title('Example')


def test_series_resolves_localized_imdb_title_after_retry(tvshow, credentials, requests_mock):
    """Retry transient failures and share the title check with the subsequent metadata load."""
    tvshow.name = KOREAN_TITLE
    tvshow.start_year = 2021
    requests_mock.get(KOREAN_SEARCH, [
        {'status_code': 503, 'text': 'Unavailable'},
        {'json': {'d': [SQUID_GAME, {'id': 'tt42951131', 'l': 'Squid Round', 'q': 'TV mini-series', 'y': 2025}]}},
    ])
    auxiliary = requests_mock.get(TITLE_AUXILIARY, json=SQUID_AUXILIARY)
    requests_mock.get(BASE + '/title/tt10919420/auxiliary', json={'resource': {'base': SQUID_AUXILIARY}})
    requests_mock.get(BASE + '/title/tt10919420/genres', json={'resource': {'genres': ['Drama']}})

    tvshow.load_imdb_info()
    assert not tvshow.imdb_id
    assert 'imdb_id' not in tvshow.externals
    assert not credentials.called

    tvshow.load_imdb_info()
    assert tvshow.imdb_id == tvshow.externals['imdb_id'] == 'tt10919420'
    assert tvshow.imdb_info['genres'] == 'Drama'
    assert auxiliary.call_count == 1


@pytest.mark.parametrize('alternate, expected', [(KOREAN_TITLE, 'tt10919420'), ('Unrelated', None)])
def test_imdb_full_aliases_when_sample_is_incomplete(credentials, requests_mock, alternate, expected):
    """A same-year suggestion needs an IMDb title matching the actual search."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME]})
    requests_mock.get(TITLE_AUXILIARY, json=dict(SQUID_AUXILIARY, alternateTitlesSample=['Squid Game']))
    requests_mock.get(BASE + '/title/tt10919420/versions', json={'resource': {
        'id': '/title/tt10919420/', 'alternateTitles': [{'region': 'KR', 'title': alternate}],
    }})

    assert helpers.title_to_imdb(KOREAN_TITLE, 2021) == expected


def test_imdb_rejects_redirected_alias(credentials, requests_mock):
    """A matching alias for a different IMDb ID cannot confirm a stale suggestion."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME]})
    requests_mock.get(TITLE_AUXILIARY, json=dict(SQUID_AUXILIARY, id='/title/tt42951131/'))

    assert helpers.title_to_imdb(KOREAN_TITLE, 2021) is None


@pytest.mark.parametrize('suggestions, expected', [
    ([SQUID_GAME, dict(SQUID_GAME, id='tt1234567', l='Different')], 'tt10919420'),
    ([SQUID_GAME, SQUID_GAME], 'tt10919420'),
    ([SQUID_GAME, dict(SQUID_GAME, id='tt1234567')], None),
    ([dict(SQUID_GAME, y=2020)], None),
    ([dict(SQUID_GAME, q='feature', qid='movie')], None),
    ([dict(SQUID_GAME, q='TV mini-series', qid='tvMiniSeries')], 'tt10919420'),
])
def test_imdb_matches_unique_series_and_year_without_metadata(requests_mock, suggestions, expected):
    """Match titles conservatively before looking up any aliases."""
    requests_mock.get(SUGGESTIONS + 'squid%2Bgame.json', json={'d': suggestions})
    assert helpers.title_to_imdb('  squid  game ', '2021') == expected
    assert requests_mock.call_count == 1


def test_imdb_ambiguous_translations_do_not_guess(requests_mock):
    """Avoid downloading metadata for every same-year suggestion."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME, dict(SQUID_GAME, id='tt1234567', l='Another Show')]})
    assert helpers.title_to_imdb(KOREAN_TITLE, 2021) is None
    assert requests_mock.call_count == 1


def test_imdb_matching_skips_unknown_year(requests_mock):
    """A missing start year cannot confirm an IMDb identity."""
    assert helpers.title_to_imdb(KOREAN_TITLE, 0) is None
    assert not requests_mock.called
