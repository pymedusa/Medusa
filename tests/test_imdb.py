# coding=utf-8
"""Tests for medusa/imdb.py."""
from __future__ import unicode_literals

import os.path
import re
import tempfile
from types import SimpleNamespace
from urllib.parse import quote

from imdbpie import ImdbAPIError

from medusa import helpers, imdb
from medusa.indexers.exceptions import IndexerUnavailable
from medusa.indexers.imdb.api import Imdb as ImdbIndexer

import pytest

from requests import Session
from requests.exceptions import HTTPError, Timeout


GRAPHQL = 'https://api.graphql.imdb.com/'
SUGGESTIONS = 'https://v2.sg.media-imdb.com/suggestion/x/'
SQUID_GAME = {'id': 'tt10919420', 'l': 'Squid Game', 'q': 'TV series', 'qid': 'tvSeries', 'y': 2021}
KOREAN_TITLE = '오징어 게임'
KOREAN_SEARCH = SUGGESTIONS + quote('오징어+게임') + '.json'


def connection(*items, **kwargs):
    """Build a GraphQL connection with a single page."""
    return dict({
        'total': len(items), 'pageInfo': {'hasNextPage': False, 'endCursor': None},
        'edges': [{'node': item} for item in items],
    }, **kwargs)


def title_node(imdb_id, title='Example', year=2021, **kwargs):
    """Build the title fields shared by all queries."""
    return dict({
        'id': imdb_id, 'titleText': {'text': title}, 'originalTitleText': {'text': title},
        'titleType': {'id': 'tvSeries', 'canHaveEpisodes': True}, 'releaseYear': {'year': year, 'endYear': None},
    }, **kwargs)


def episode_node(number, **kwargs):
    """Build an episode of the first season."""
    return title_node(
        'tt{0:07d}'.format(number), 'Episode {0}'.format(number), titleType={'id': 'tvEpisode', 'canHaveEpisodes': False},
        series={'episodeNumber': {'seasonNumber': 1, 'episodeNumber': number}}, **kwargs)


SQUID_TITLE = title_node(
    'tt10919420', 'Ojing-eo geim', genres={'genres': [{'text': 'Drama'}]},
    akas={'total': 2, 'edges': [{'node': {'text': 'Squid Game'}}, {'node': {'text': KOREAN_TITLE}}]})


@pytest.fixture
def graphql(app_config, tmp_path, requests_mock):
    """Answer GraphQL queries by operation name and record the operations sent."""
    app_config('CACHE_DIR', str(tmp_path))

    def setup(**responses):
        operations = []

        def reply(request, context):
            operation = re.search(r'query (\w+)', request.json()['query']).group(1)
            operations.append(operation)
            response = responses[operation]
            if isinstance(response, list):
                response = response.pop(0) if len(response) > 1 else response[0]
            if isinstance(response, int):
                context.status_code = response
                return {'message': 'Forbidden'}
            return {'data': {'title': response}}

        requests_mock.post(GRAPHQL, json=reply)
        return operations

    return setup


@pytest.mark.parametrize('cache_dir', ['/opt/medusa/data/cache', None])
def test_imdb_cache_dir(app_config, cache_dir):
    """Keep credentials in their own directory even before the cache is configured."""
    app_config('CACHE_DIR', cache_dir)
    assert imdb.Imdb()._cachedir == os.path.join(cache_dir or tempfile.gettempdir(), 'diskcache')


def test_imdb_requests_use_configured_session_and_locale(graphql, requests_mock):
    """Read metadata without requesting credentials, using the indexer's session."""
    graphql(TitleCore=SQUID_TITLE)
    with Session() as session:
        session.headers['X-Test-Session'] = 'configured'
        client = ImdbIndexer(session=session).imdb_api
        assert client.get_title_genres('tt10919420')['genres'] == ['Drama']

    # Any other address, like the old credentials endpoint, would fail.
    assert requests_mock.call_count == 1
    headers = requests_mock.last_request.headers
    assert headers['X-Test-Session'] == 'configured'
    assert headers['x-imdb-user-language'] == 'en-US'
    assert headers['x-imdb-client-name']
    assert 'Authorization' not in headers


def test_title_cache_isolated_until_expiry(graphql, monkeypatch):
    """Title and genre lookups share one request, including eight-digit IDs."""
    now = 1000
    monkeypatch.setattr('imdbpie.imdbpie.time', SimpleNamespace(monotonic=lambda: now))
    client = imdb.Imdb()
    title = 'tt12345678'
    genres = {'genres': [{'text': 'Comedy'}]}
    operations = graphql(TitleCore=[title_node(title, genres=genres), title_node(title, 'Updated', genres=genres)])

    result = client.get_title(title)
    result['base']['title'] = 'Changed locally'
    assert client.get_title_genres(title)['genres'] == ['Comedy']
    now += 299
    assert client.get_title(title)['base']['title'] == 'Example'
    assert operations == ['TitleCore']
    now += 1
    assert client.get_title(title)['base']['title'] == 'Updated'
    assert operations == ['TitleCore'] * 2


def test_title_lookup_retries_after_forbidden(graphql):
    """A failed redirect check must not poison the next request."""
    client = imdb.Imdb()
    graphql(TitleCore=[403, title_node('tt0472954')])

    with pytest.raises(ImdbAPIError, match='403'):
        client.get_title('tt0472954')
    assert client.get_title('tt0472954')['base']['id'] == '/title/tt0472954/'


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


def test_series_resolves_localized_imdb_title_after_retry(tvshow, graphql, requests_mock):
    """Retry transient failures and share the title check with the subsequent metadata load."""
    tvshow.name = KOREAN_TITLE
    tvshow.start_year = 2021
    requests_mock.get(KOREAN_SEARCH, [
        {'status_code': 503, 'text': 'Unavailable'},
        {'json': {'d': [SQUID_GAME, {'id': 'tt42951131', 'l': 'Squid Round', 'q': 'TV mini-series', 'y': 2025}]}},
    ])
    operations = graphql(TitleCore=SQUID_TITLE)

    tvshow.load_imdb_info()
    assert not tvshow.imdb_id
    assert 'imdb_id' not in tvshow.externals
    assert not operations

    tvshow.load_imdb_info()
    assert tvshow.imdb_id == tvshow.externals['imdb_id'] == 'tt10919420'
    assert tvshow.imdb_info['genres'] == 'Drama'
    assert set(operations) == {'TitleCore'}


@pytest.mark.parametrize('alternate, expected', [(KOREAN_TITLE, 'tt10919420'), ('Unrelated', None)])
def test_imdb_full_aliases_when_sample_is_incomplete(graphql, requests_mock, alternate, expected):
    """A same-year suggestion needs an IMDb title matching the actual search."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME]})
    operations = graphql(
        TitleCore=dict(SQUID_TITLE, akas={'total': 72, 'edges': [{'node': {'text': 'Squid Game'}}]}),
        TitleAkas=dict(SQUID_TITLE, conn=connection({'text': alternate, 'country': {'id': 'KR'}})),
        TitleAlternateVersions=dict(SQUID_TITLE, conn=connection()),
    )

    assert helpers.title_to_imdb(KOREAN_TITLE, 2021) == expected
    assert 'TitleAkas' in operations


def test_imdb_rejects_redirected_alias(graphql, requests_mock):
    """A matching alias for a different IMDb ID cannot confirm a stale suggestion."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME]})
    graphql(TitleCore=dict(SQUID_TITLE, id='tt42951131'))

    assert helpers.title_to_imdb(KOREAN_TITLE, 2021) is None


def test_indexer_imports_episode_details(graphql):
    """Import complete air dates and ratings, and tolerate unaired episodes without them."""
    series = title_node('tt0472954')
    episodes = [
        episode_node(1, releaseDate={'year': 2021, 'month': 9, 'day': 17},
                     ratingsSummary={'aggregateRating': 8.3, 'voteCount': 123}),
        episode_node(2, releaseDate={'year': 2027}, ratingsSummary={'aggregateRating': None, 'voteCount': 0}),
        episode_node(3),
    ]
    graphql(TitleCore=series, TitleEpisodes=dict(series, episodes={'conn': connection(*episodes)}))
    indexer = ImdbIndexer(session=Session())

    indexer._get_episodes(472954)

    season = indexer[472954][1]
    assert [(number, season[number]['episodename'], season[number].get('firstaired'),
             season[number].get('rating'), season[number].get('votes')) for number in sorted(season)] == [
        (1, 'Episode 1', '2021-09-17', 8.3, 123),
        (2, 'Episode 2', None, None, 0),
        (3, 'Episode 3', None, None, None),
    ]


def distributor(name, year, *attributes, **kwargs):
    """Build a distribution credit."""
    return {
        'company': {'id': 'co1', 'companyText': {'text': name}}, 'category': {'id': 'distribution'},
        'countries': [{'id': kwargs.get('country', 'US')}], 'yearsInvolved': {'year': year} if year else None,
        'attributes': [{'text': attribute} for attribute in attributes],
    }


@pytest.mark.parametrize('distributors, network', [
    pytest.param([distributor('Late', 2023, 'TV'), distributor('Stream', 2021, 'VOD', 'video'),
                  distributor('Network', 2021, 'TV')], 'Network', id='tv-before-streaming-in-same-year'),
    pytest.param([distributor('Late', 2023, 'TV'), distributor('Stream', 2021, 'VOD', 'video')], 'Stream',
                 id='original-streaming-service'),
    pytest.param([distributor('Disc', 2020, 'DVD'), distributor('Foreign', 2020, 'TV', country='GB'),
                  distributor('Undated', None, 'TV'), distributor('Network', 2021, 'TV')], 'Network',
                 id='skip-home-video-foreign-and-undated'),
    pytest.param([distributor('Disc', 2020, 'Blu-ray')], None, id='only-home-video'),
])
def test_indexer_selects_original_network(graphql, distributors, network):
    """Derive the network from the first broadcast or stream in the country of origin."""
    series = title_node('tt0472954', countriesOfOrigin={'countries': [{'id': 'US'}]})
    graphql(
        TitleCore=series,
        TitleReleaseDates=dict(series, conn=connection({'year': 2021, 'month': 9, 'day': 17, 'country': {'id': 'US'}})),
        TitleCompanyCredits=dict(series, conn=connection(*distributors)),
        TitleAkas=dict(series, conn=connection()), TitleAlternateVersions=dict(series, conn=connection()),
    )

    result = ImdbIndexer(session=Session())._get_show_by_id(472954)['series']
    assert result['firstaired'] == '2021-09-17'
    assert result.get('network') == network


@pytest.mark.parametrize('method', ['_get_show_by_id', '_parse_images', '_parse_actors'])
def test_indexer_reports_forbidden_as_unavailable(graphql, method):
    """An IMDb block must stay an indexer error for the show queue."""
    graphql(TitleCore=403)
    with pytest.raises(IndexerUnavailable):
        getattr(ImdbIndexer(session=Session()), method)(472954)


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
