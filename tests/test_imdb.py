# coding=utf-8
"""Tests for medusa/imdb.py."""
from __future__ import unicode_literals

import os.path
import sqlite3
import tempfile
from types import SimpleNamespace
from urllib.parse import quote

from dogpile.cache import make_region

from imdbpie import ImdbAPIError

from medusa import helpers, imdb
from medusa.indexers.imdb.api import Imdb as ImdbIndexer
from medusa.show.recommendations import imdb as recommendations
from medusa.show.recommendations import recommended

from mock.mock import Mock

import pytest

from requests import Session
from requests.exceptions import HTTPError, Timeout


GRAPHQL = 'https://api.graphql.imdb.com/'
SUGGESTIONS = 'https://v2.sg.media-imdb.com/suggestion/x/'
SQUID_GAME = {'id': 'tt10919420', 'l': 'Squid Game', 'q': 'TV series', 'qid': 'tvSeries', 'y': 2021}
KOREAN_TITLE = '오징어 게임'
KOREAN_SEARCH = SUGGESTIONS + quote('오징어+게임') + '.json'
SQUID_TITLE = {
    'id': 'tt10919420', 'titleType': {'id': 'tvSeries', 'canHaveEpisodes': True},
    'titleText': {'text': 'Squid Game'}, 'originalTitleText': {'text': 'Ojing-eo geim'},
    'releaseYear': {'year': 2021}, 'akas': {'total': 72, 'edges': [{'node': {'text': KOREAN_TITLE}}]},
    'genres': {'genres': [{'text': 'Drama'}]},
}


@pytest.fixture
def no_credentials(app_config, tmp_path, requests_mock):
    """Reproduce the retired endpoint without reading or writing a real credential cache."""
    app_config('CACHE_DIR', str(tmp_path))
    return requests_mock.post('https://api.imdbws.com/authentication/credentials/temporary/ios82', status_code=403)


@pytest.mark.parametrize('cache_dir', ['/opt/medusa/data/cache', None])
def test_imdb_cache_dir(app_config, cache_dir):
    """Keep credentials in their own directory even before the cache is configured."""
    app_config('CACHE_DIR', cache_dir)
    assert imdb.Imdb()._cachedir == os.path.join(cache_dir or tempfile.gettempdir(), 'diskcache')


def test_show_metadata_without_credentials(tvshow, no_credentials, requests_mock):
    """One GraphQL title should supply both metadata and genres for an eight-digit ID."""
    tvshow.imdb_id = 'tt43650323'
    title = {
        'id': tvshow.imdb_id, 'titleType': {'id': 'tvSeries', 'canHaveEpisodes': True},
        'titleText': {'text': 'Example'}, 'releaseYear': {'year': 2026}, 'runtime': {'seconds': 2700},
        'ratingsSummary': {'aggregateRating': 8.3, 'voteCount': 120},
        'genres': {'genres': [{'text': 'Comedy'}, {'text': 'Drama'}]},
        'plot': {'plotText': {'plainText': 'An example.'}},
    }
    response = requests_mock.post(GRAPHQL, json={'data': {'title': title}})

    tvshow.load_imdb_info()

    assert not no_credentials.called
    assert response.call_count == 1
    request = response.last_request
    assert request.json()['variables'] == {'id': tvshow.imdb_id}
    assert 'title(id: $id)' in request.json()['query']
    assert request.headers['x-imdb-client-name'] == 'imdb-web-next-localized'
    assert 'Authorization' not in request.headers
    assert 'X-Amz-Security-Token' not in request.headers
    assert 'X-Api-Key' not in request.headers
    assert 'appKey' not in request.json()
    assert request.timeout == 30
    assert tvshow.imdb_info['title'] == 'Example'
    assert tvshow.imdb_info['year'] == 2026
    assert tvshow.imdb_info['runtimes'] == 45
    assert tvshow.imdb_info['rating'] == '8.3'
    assert tvshow.imdb_info['votes'] == 120
    assert tvshow.imdb_info['genres'] == 'Comedy|Drama'
    assert tvshow.imdb_info['plot'] == 'An example.'


def test_graphql_ignores_legacy_credentials(no_credentials, requests_mock, monkeypatch):
    """Use the caller's session without opening the old credential cache."""
    with Session() as session:
        session.headers['X-Test-Session'] = 'configured'
        client = imdb.Imdb(session=session)
        credential_cache = Mock(side_effect=AssertionError('Unexpected credential cache access'))
        monkeypatch.setattr(client, '_cache', credential_cache)
        response = requests_mock.post(GRAPHQL, json={'data': {'title': SQUID_TITLE}})
        assert client.get_title(SQUID_TITLE['id'])['base']['title'] == 'Squid Game'
    assert response.last_request.headers['X-Test-Session'] == 'configured'
    assert not credential_cache.called
    assert not no_credentials.called


def test_popular_shows_without_credentials(no_credentials, requests_mock, monkeypatch, imdb_warnings):
    """A missing poster or rating must not prevent a chart from being saved."""
    region = make_region().configure('dogpile.cache.memory')
    monkeypatch.setattr(recommendations.recommended_series_cache, 'get_or_create', region.get_or_create)
    monkeypatch.setattr(recommended, 'show_in_library', Mock(return_value=None))
    tmdb = Mock(api_params={})
    # Existing external mappings must never replace the source chart's IMDb identity.
    tmdb.indexer.return_value.get_id_by_external.return_value = {'imdb_id': 9999999, 'tmdb_id': 111}
    monkeypatch.setattr(recommendations, 'indexerApi', Mock(return_value=tmdb))
    saved = []
    monkeypatch.setattr(recommended.RecommendedShow, 'save_to_db', lambda show: saved.append(show))
    poster = Mock()
    monkeypatch.setattr(recommended.RecommendedShow, 'cache_image', poster)

    first = dict(SQUID_TITLE, primaryImage=None, ratingsSummary=None, genres=None, releaseYear=None)
    second = dict(SQUID_TITLE, id='tt0903747', titleText={'text': 'Breaking Bad'}, releaseYear={'year': 2008},
                  primaryImage={'url': 'https://example.com/poster._V1_.jpg'}, ratingsSummary={'aggregateRating': 9.5, 'voteCount': 100})
    chart = {'edges': [{'node': first}, {'node': second}]}
    response = requests_mock.post(GRAPHQL, [
        {'json': {'data': {'chartTitles': chart}}},
        {'json': {'data': {'title': first}, 'errors': [
            {'path': ['title', 'ratingsSummary', 'aggregateRating']}, {'path': ['title', 'genres']},
        ]}},
        {'json': {'data': {'title': second}}},
    ])

    shows = recommendations.ImdbPopular().fetch_popular_shows()

    assert not no_credentials.called
    assert 'MOST_POPULAR_TV_SHOWS' in response.request_history[0].json()['query']
    assert [request.json()['variables']['id'] for request in response.request_history[1:]] == ['tt10919420', 'tt0903747']
    assert shows == saved
    assert [(show.series_id, show.ids) for show in saved] == [
        (10919420, {'imdb_id': 10919420}), (903747, {'imdb_id': 903747}),
    ]
    assert [(show.title, show.rating, show.votes, show.genres) for show in shows] == [
        ('Squid Game', 0, 0, []), ('Breaking Bad', 9.5, 100, ['drama']),
    ]
    poster.assert_called_once_with('https://example.com/poster._V1_SY600_AL_.jpg')
    warnings = [record.getMessage() for record in imdb_warnings.records if record.name == 'medusa.imdb']
    assert len(warnings) == 1
    assert 'recommendation Squid Game (tt10919420)' in warnings[0]
    assert 'genres, ratingsSummary.aggregateRating' in warnings[0]


def test_title_cache_isolated_until_expiry(no_credentials, requests_mock, monkeypatch):
    """Title and genre lookups share one cached query without leaking caller mutations."""
    now = 1000
    monkeypatch.setattr('imdbpie.imdbpie.time', SimpleNamespace(monotonic=lambda: now))
    client = imdb.Imdb()
    title = SQUID_TITLE['id']
    updated = dict(SQUID_TITLE, titleText={'text': 'Updated'})
    details = requests_mock.post(GRAPHQL, [
        {'json': {'data': {'title': SQUID_TITLE}}},
        {'json': {'data': {'title': updated}}},
    ])

    result = client.get_title(title)
    result['base']['title'] = 'Changed locally'
    assert client.get_title_genres(title)['genres'] == ['Drama']
    now += 299
    assert client.get_title(title)['base']['title'] == 'Squid Game'
    assert details.call_count == 1
    now += 1
    assert client.get_title(title)['base']['title'] == 'Updated'
    assert details.call_count == 2
    assert not no_credentials.called


@pytest.mark.parametrize('failure', [
    {'status_code': 403, 'text': 'private response'},
    {'json': {'errors': [{'message': 'private response'}]}},
    {'json': {'errors': [{'message': 'private response'}], 'data': {'title': None}}},
])
def test_title_lookup_retries_after_failure(no_credentials, requests_mock, failure):
    """A failed query must not poison the next request."""
    client = imdb.Imdb()
    requests_mock.post(GRAPHQL, [failure, {'json': {'data': {'title': SQUID_TITLE}}}])

    with pytest.raises(ImdbAPIError) as error:
        client.get_title(SQUID_TITLE['id'])
    assert 'private response' not in str(error.value)
    assert client.get_title(SQUID_TITLE['id'])['base']['title'] == 'Squid Game'


@pytest.mark.parametrize('query', [
    '오징어 게임', '사관은 논한다', '브래지어 끈이 내려갔다', '이정재',
    'München', 'दिल्ली', 'Кухня', 'Léon', 'Breaking Bad', '1899',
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


def test_series_resolves_localized_imdb_title_after_retry(tvshow, no_credentials, requests_mock):
    """Retry transient failures and share the title check with the subsequent metadata load."""
    tvshow.name = KOREAN_TITLE
    tvshow.start_year = 2021
    requests_mock.get(KOREAN_SEARCH, [
        {'status_code': 503, 'text': 'Unavailable'},
        {'json': {'d': [SQUID_GAME, {'id': 'tt42951131', 'l': 'Squid Round', 'q': 'TV mini-series', 'y': 2025}]}},
    ])
    auxiliary = requests_mock.post(GRAPHQL, json={'data': {'title': SQUID_TITLE}})

    tvshow.load_imdb_info()
    assert not tvshow.imdb_id
    assert 'imdb_id' not in tvshow.externals
    assert not no_credentials.called

    tvshow.load_imdb_info()
    assert tvshow.imdb_id == tvshow.externals['imdb_id'] == 'tt10919420'
    assert tvshow.imdb_info['genres'] == 'Drama'
    assert auxiliary.call_count == 1


@pytest.mark.parametrize('alternate, total, expected', [
    (KOREAN_TITLE, 2, 'tt10919420'), (KOREAN_TITLE, None, 'tt10919420'), ('Unrelated', 2, None),
])
def test_imdb_full_aliases_when_sample_is_incomplete(no_credentials, requests_mock, alternate, total, expected):
    """A same-year suggestion needs an IMDb title matching the actual search."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME]})
    title = dict(SQUID_TITLE, akas={'total': total, 'edges': [{'node': {'text': 'Squid Game'}}]})
    aliases = {'edges': [{'node': {'text': 'Squid Game'}}, {'node': {'country': {'id': 'KR'}, 'text': alternate}}]}
    requests_mock.post(GRAPHQL, [
        {'json': {'data': {'title': title}}},
        {'json': {'data': {'title': dict(title, conn=aliases)}}},
        {'status_code': 503},  # Matching a title should never depend on alternate cuts of the show.
    ])

    assert helpers.title_to_imdb(KOREAN_TITLE, 2021) == expected
    assert requests_mock.call_count == 3
    assert 'query TitleAkas' in requests_mock.last_request.json()['query']


def test_imdb_rejects_redirected_alias(no_credentials, requests_mock):
    """A matching alias for a different IMDb ID cannot confirm a stale suggestion."""
    requests_mock.get(KOREAN_SEARCH, json={'d': [SQUID_GAME]})
    requests_mock.post(GRAPHQL, json={'data': {'title': dict(SQUID_TITLE, id='tt42951131')}})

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


@pytest.mark.parametrize('old_id, expected', [('tt10919420', 60), ('tt0903747', '')])
def test_incomplete_metadata_only_preserves_same_title(tvshow, requests_mock, old_id, expected):
    """Only reuse previous metadata when the IMDb ID still matches."""
    tvshow.imdb_id = SQUID_TITLE['id']
    tvshow.imdb_info = {'imdb_id': old_id, 'runtimes': 60, 'year': 2021, 'rating': '8.2', 'votes': 111,
                        'genres': 'Drama', 'plot': 'Saved plot'}
    title = dict(SQUID_TITLE, runtime=None, releaseYear=None, ratingsSummary=None, genres=None)
    requests_mock.post(GRAPHQL, json={'data': {'title': title}})

    tvshow.load_imdb_info()

    assert tvshow.imdb_runtime == expected
    assert tvshow.imdb_year == (2021 if old_id == tvshow.imdb_id else '')
    expected_metadata = ('8.2', 111, 'Drama', 'Saved plot') if old_id == tvshow.imdb_id else ('', 0, '', '')
    assert (tvshow.imdb_rating, tvshow.imdb_votes, tvshow.imdb_genres, tvshow.imdb_plot) == expected_metadata


def test_imdb_partial_response_groups_fields_and_keeps_metadata(tvshow, requests_mock, imdb_warnings):
    """One warning should cover repeated field failures without exposing the server message."""
    tvshow.imdb_id = SQUID_TITLE['id']
    tvshow.imdb_info = {'imdb_id': tvshow.imdb_id, 'year': 2021, 'runtimes': 60, 'rating': '8.1', 'votes': 99}
    title = dict(SQUID_TITLE, runtime=None, ratingsSummary={'voteCount': 120})
    errors = [
        {'path': ['title', 'runtime'], 'message': 'private response'},
        {'path': ['title', 'runtime']},
        {'path': ['title', 'ratingsSummary', 'aggregateRating']},
        {'path': ['title', 'untrusted response']},
    ]
    response = requests_mock.post(GRAPHQL, json={'data': {'title': title}, 'errors': errors})

    tvshow.load_imdb_info()

    assert response.call_count == 1
    assert tvshow.imdb_info['title'] == 'Squid Game'
    assert tvshow.imdb_genres == 'Drama'
    assert tvshow.imdb_runtime == 60
    assert tvshow.imdb_rating == '8.1'
    assert tvshow.imdb_votes == 120
    warnings = [record.getMessage() for record in imdb_warnings.records if record.name == 'medusa.imdb']
    assert len(warnings) == 1
    assert 'show Squid Game (tt10919420)' in warnings[0]
    assert 'ratingsSummary.aggregateRating, runtime' in warnings[0]
    assert 'private response' not in imdb_warnings.text
    assert 'untrusted response' not in imdb_warnings.text


def test_imdb_missing_optional_fields_are_quiet(tvshow, requests_mock, imdb_warnings):
    """A valid missing value is common and does not mean a field request failed."""
    tvshow.imdb_id = SQUID_TITLE['id']
    requests_mock.post(GRAPHQL, json={'data': {'title': dict(SQUID_TITLE, runtime=None, ratingsSummary=None)}})
    tvshow.load_imdb_info()
    assert tvshow.imdb_info['title'] == 'Squid Game'
    assert not [record for record in imdb_warnings.records if record.name == 'medusa.imdb']


def test_imdb_failed_title_logs_identifier_and_keeps_existing_metadata(tvshow, requests_mock, imdb_warnings):
    """A failed request must leave prior metadata usable and include the IMDb ID in the warning."""
    tvshow.imdb_id = SQUID_TITLE['id']
    tvshow.imdb_info = {'imdb_id': tvshow.imdb_id, 'year': 2021, 'title': 'Squid Game'}
    requests_mock.post(GRAPHQL, status_code=403, text='private response')
    tvshow.load_imdb_info()
    assert tvshow.imdb_info['title'] == 'Squid Game'
    assert tvshow.imdb_year == 2021
    assert 'tt10919420' in imdb_warnings.text
    assert 'HTTP 403' in imdb_warnings.text
    assert 'private response' not in imdb_warnings.text


def test_imdb_partial_chart_groups_affected_recommendations(requests_mock, imdb_warnings):
    """Use the failed edge's title and ID where possible, and avoid dropping the rest of the chart."""
    chart = {'edges': [{'node': SQUID_TITLE}, {'node': None}, {'node': dict(SQUID_TITLE, id='tt0903747')}]}
    errors = [
        {'path': ['chartTitles', 'edges', 0, 'node', 'primaryImage', 'url']},
        {'path': ['chartTitles', 'edges', 0, 'node', 'runtime']},
        {'path': ['chartTitles', 'edges', 1, 'node', 'titleText']},
    ]
    requests_mock.post(GRAPHQL, json={'data': {'chartTitles': chart}, 'errors': errors})
    result = imdb.Imdb().get_popular_shows()
    assert [rank['id'] for rank in result['ranks']] == ['/title/tt10919420/', '/title/tt0903747/']
    warnings = [record.getMessage() for record in imdb_warnings.records if record.name == 'medusa.imdb']
    assert len(warnings) == 2
    assert 'recommendation Squid Game (tt10919420)' in warnings[0]
    assert 'primaryImage.url, runtime' in warnings[0]
    assert 'recommendations chart' in warnings[1]
    assert 'titleText' in warnings[1]


@pytest.fixture
def imdb_recommendations_db(monkeypatch):
    """Isolate IMDb recommendations and seed a previously saved chart entry."""
    region = make_region().configure('dogpile.cache.memory')
    monkeypatch.setattr(recommendations.recommended_series_cache, 'get_or_create', region.get_or_create)
    monkeypatch.setattr(recommended, 'show_in_library', Mock(return_value=None))
    monkeypatch.setattr(recommended, 'save_externals_to_db', Mock())
    tmdb = Mock(api_params={})
    tmdb.indexer.return_value.get_id_by_external.return_value = {}
    monkeypatch.setattr(recommendations, 'indexerApi', Mock(return_value=tmdb))
    database = sqlite3.connect(':memory:')
    # Pre-upgrade recommendations contain defaults with no record of which fields were missing.
    legacy = recommended.RecommendedShow(recommendations.ImdbPopular(), 10919420, 'Squid Game', votes=0)
    region.set('imdb_tt10919420', legacy)
    database.row_factory = sqlite3.Row
    database.execute('CREATE TABLE shows (recommended_show_id INTEGER PRIMARY KEY, source, series_id, mapped_indexer, '
                     'mapped_series_id, title, rating, votes, is_anime, image_href, image_src, subcat, added, genres, plot)')
    database.execute('INSERT INTO shows (source, series_id, title, rating, votes, genres, plot, image_src) '
                     'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                     (recommendations.EXTERNAL_IMDB, 10919420, 'Squid Game', 8.1, 100, 'action', 'Old plot', 'poster.jpg'))
    store = SimpleNamespace(select=lambda sql, args: database.execute(sql, args).fetchall(), action=database.execute)
    monkeypatch.setattr(recommended, 'db', SimpleNamespace(DBConnection=lambda name: store))
    try:
        yield database
    finally:
        database.close()


@pytest.mark.parametrize('errors', [
    [{'path': ['title', 'ratingsSummary', 'aggregateRating']}, {'path': ['title', 'genres']}],
    [{'message': 'private response without a path'}],
])
def test_imdb_partial_recommendation_preserves_stored_fields_and_retries(requests_mock, imdb_recommendations_db, imdb_warnings, errors):
    """Use the seven-day cache only for complete results and protect the affected show in SQLite."""
    database = imdb_recommendations_db
    chart = {'json': {'data': {'chartTitles': {'edges': [{'node': SQUID_TITLE}]}}}}
    partial = dict(SQUID_TITLE, ratingsSummary={'voteCount': 120}, genres=None,
                   plot={'id': 'po1234567', 'plotText': {'plainText': 'New plot'}})
    complete = dict(SQUID_TITLE, ratingsSummary={'aggregateRating': 8.4, 'voteCount': 123})
    response = requests_mock.post(GRAPHQL, [
        chart, {'json': {'data': {'title': partial}, 'errors': errors}},
        chart, {'json': {'data': {'title': complete}}}, chart,
    ])
    provider = recommendations.ImdbPopular()

    first = provider.fetch_popular_shows()[0]
    row = database.execute('SELECT rating, votes, genres, plot FROM shows').fetchone()
    assert tuple(row) == (8.1, 120, 'action', 'New plot')
    assert first.rating == 8.1 and first.genres == ['action']
    assert 'recommendation Squid Game (tt10919420)' in imdb_warnings.text
    assert 'private response' not in imdb_warnings.text

    second = provider.fetch_popular_shows()[0]
    assert second.rating == 8.4 and second.genres == ['drama']
    assert tuple(database.execute('SELECT rating, votes, genres FROM shows').fetchone()) == (8.4, 123, 'drama')
    assert provider.fetch_popular_shows()[0].rating == 8.4
    assert response.call_count == 5


@pytest.mark.parametrize('details, expected', [
    ({'ratingsSummary': {'aggregateRating': 8.4}, 'genres': None}, (8.4, 100, 'action', 'Old plot')),
    ({'ratingsSummary': {'aggregateRating': 8.4}, 'genres': {'genres': [None]}}, (8.4, 100, 'action', 'Old plot')),
    ({'ratingsSummary': {'aggregateRating': None, 'voteCount': 0}, 'genres': {'genres': []},
      'plot': {'id': 'po1234567', 'plotText': {'plainText': ''}}}, (8.1, 0, '', '')),
])
def test_imdb_recommendation_distinguishes_missing_from_empty(requests_mock, imdb_recommendations_db, imdb_warnings, details, expected):
    """Keep omitted and null values, accept genuine empties and protect the existing poster."""
    chart = {'chartTitles': {'edges': [{'node': dict(SQUID_TITLE, primaryImage=None)}]}}
    requests_mock.post(GRAPHQL, [{'json': {'data': chart}}, {'json': {'data': {'title': dict(SQUID_TITLE, **details)}}}])

    show = recommendations.ImdbPopular().fetch_popular_shows()[0]

    row = imdb_recommendations_db.execute('SELECT rating, votes, genres, plot, image_src FROM shows').fetchone()
    assert tuple(row) == expected + ('poster.jpg',)
    assert (show.rating, show.votes, ','.join(show.genres), show.plot, show.image_src) == tuple(row)
    assert not [record for record in imdb_warnings.records if record.name == 'medusa.imdb']


def test_imdb_failed_poster_keeps_previous_image_and_retries(requests_mock, imdb_recommendations_db, monkeypatch, app_config, tmp_path):
    """Don't replace a working poster with a path to a failed download."""
    app_config('CACHE_DIR', str(tmp_path))
    download = Mock(side_effect=[False, True])
    monkeypatch.setattr(recommended.helpers, 'download_file', download)
    chart = {'chartTitles': {'edges': [{'node': dict(SQUID_TITLE, primaryImage={'url': 'https://example.com/new.jpg'})}]}}
    responses = [{'json': {'data': chart}}, {'json': {'data': {'title': SQUID_TITLE}}}]
    requests_mock.post(GRAPHQL, responses * 2)
    provider = recommendations.ImdbPopular()

    assert provider.fetch_popular_shows()[0].image_src == 'poster.jpg'
    assert imdb_recommendations_db.execute('SELECT image_src FROM shows').fetchone()[0] == 'poster.jpg'
    assert provider.fetch_popular_shows()[0].image_src.endswith('/new.jpg')
    assert download.call_count == 2


def test_failed_chart_node_does_not_emit_a_second_empty_warning(requests_mock, imdb_warnings):
    """One failed chart row should produce one diagnostic even when the chart has no usable titles."""
    requests_mock.post(GRAPHQL, json={
        'data': {'chartTitles': {'edges': [{'node': None}]}},
        'errors': [{'path': ['chartTitles', 'edges', 0, 'node', 'titleText']}],
    })
    assert recommendations.ImdbPopular().fetch_popular_shows() == []
    assert len(imdb_warnings.records) == 1
    assert 'recommendations chart' in imdb_warnings.text
    assert 'titleText' in imdb_warnings.text
