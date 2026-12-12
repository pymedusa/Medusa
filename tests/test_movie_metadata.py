"""TMDB movie response parsing with real sessions and mocked HTTP transport."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from threading import Event

from medusa.movies.metadata import MovieMetadataClient, MovieMetadataError, MovieNotFound, MovieRateLimited

import pytest

import requests


BASE = 'https://api.themoviedb.org/3'
DETAILS = {
    'id': 550, 'title': 'Fight Club', 'original_title': 'Fight Club', 'imdb_id': 'tt0137523',
    'release_date': '1999-10-15', 'overview': 'A movie.', 'poster_path': '/poster.jpg',
    'alternative_titles': {'titles': [{'iso_3166_1': 'US', 'title': 'Fight Club', 'type': ''}]},
    'release_dates': {'results': [{'iso_3166_1': 'US', 'release_dates': [
        {'certification': 'R', 'iso_639_1': '', 'release_date': '1999-10-15T00:00:00.000Z', 'type': 3, 'note': ''},
        {'certification': '', 'iso_639_1': '', 'release_date': '2000-06-06T00:00:00.000Z', 'type': 5, 'note': ''},
    ]}]},
}


@pytest.fixture
def client():
    """Use an isolated movie client; no shared TMDB TV module configuration."""
    client = MovieMetadataClient('test-read-access-token')
    yield client
    client.close()


def test_details_roundtrip_and_cache_expiry_are_not_extended_by_reads(client, requests_mock):
    """Parse aliases and release types and enforce an absolute cache lifetime."""
    now = [0]
    client.clock = lambda: now[0]
    endpoint = requests_mock.get(BASE + '/movie/550', json=DETAILS)
    result = client.details(550)
    assert result.tmdb_id == 550 and result.imdb_id == 'tt0137523' and result.year == 1999
    assert result.aliases == ('Fight Club',)
    assert [(release.country, release.kind, release.date) for release in result.releases] == [
        ('US', 3, '1999-10-15'), ('US', 5, '2000-06-06')]
    assert endpoint.last_request.headers['Authorization'] == 'Bearer test-read-access-token'
    assert 'test-read-access-token' not in endpoint.last_request.url
    now[0] = 299
    assert client.details(550) == result and endpoint.call_count == 1
    now[0] = 300
    assert client.details(550) == result and endpoint.call_count == 2
    client.details(550, force=True)
    assert endpoint.call_count == 3


def test_search_preserves_ambiguity_and_missing_dates(client, requests_mock):
    """Same-title films remain separate candidates and empty dates remain unknown."""
    endpoint = requests_mock.get(BASE + '/search/movie', json={'page': 1, 'total_pages': 1, 'total_results': 2, 'results': [
        {'id': 550, 'title': 'Same title', 'release_date': ''},
        {'id': 551, 'title': 'Same title', 'release_date': '2024-02-29'},
    ]})
    results = client.search('Same title', year=2024)
    assert [(item.tmdb_id, item.year) for item in results] == [(550, None), (551, 2024)]
    assert endpoint.last_request.qs['year'] == ['2024']
    assert endpoint.last_request.qs['include_adult'] == ['false']


def test_imdb_lookup_ignores_tv_and_confirms_detail_identity(client, requests_mock):
    """Only movie_results can resolve an IMDb movie, even with matching TV IDs."""
    find = requests_mock.get(BASE + '/find/tt0137523', json={'movie_results': [], 'tv_results': [{'id': 550}]})
    with pytest.raises(MovieNotFound):
        client.find_imdb('tt0137523')
    assert find.call_count == 1
    requests_mock.get(BASE + '/find/tt0137523', json={'movie_results': [DETAILS], 'tv_results': [{'id': 550}]})
    requests_mock.get(BASE + '/movie/550', json=DETAILS)
    assert client.find_imdb('tt0137523').tmdb_id == 550
    requests_mock.get(BASE + '/find/tt0000001', json={'movie_results': [DETAILS]})
    with pytest.raises(MovieMetadataError, match='confirm'):
        client.find_imdb('tt0000001')


@pytest.mark.parametrize('response, error', [
    ({'status_code': 401}, MovieMetadataError), ({'status_code': 404}, MovieNotFound),
    ({'status_code': 500}, MovieMetadataError), ({'text': '<html>not JSON</html>'}, MovieMetadataError),
    ({'json': {'id': 551, 'title': 'Wrong movie'}}, MovieMetadataError),
    ({'json': {'id': 550}}, MovieMetadataError), ({'exc': requests.exceptions.Timeout}, MovieMetadataError),
])
def test_failure_is_not_cached_and_retry_succeeds(client, requests_mock, response, error):
    """No network or parsing failure creates a cached false movie result."""
    endpoint = requests_mock.get(BASE + '/movie/550', [response, {'json': DETAILS}])
    with pytest.raises(error) as caught:
        client.details(550)
    assert 'test-read-access-token' not in str(caught.value)
    assert client.details(550).title == 'Fight Club'
    assert endpoint.call_count == 2


def test_force_refresh_failure_evicts_old_cached_details(client, requests_mock):
    """A failed refresh cannot make later reads indefinitely return stale metadata."""
    endpoint = requests_mock.get(BASE + '/movie/550', [{'json': DETAILS}, {'status_code': 500}, {'json': dict(DETAILS, title='Updated')}])
    assert client.details(550).title == 'Fight Club'
    with pytest.raises(MovieMetadataError):
        client.details(550, force=True)
    assert client.details(550).title == 'Updated'
    assert endpoint.call_count == 3


def test_rate_limit_waits_without_retry_storm_then_recovers(client, requests_mock):
    """Retry-After gates subsequent network calls, including force refreshes."""
    now = [100]
    client.clock = lambda: now[0]
    endpoint = requests_mock.get(BASE + '/movie/550', [{'status_code': 429, 'headers': {'Retry-After': '10'}}, {'json': DETAILS}])
    with pytest.raises(MovieRateLimited) as caught:
        client.details(550)
    assert caught.value.retry_after == 10
    now[0] = 109
    with pytest.raises(MovieRateLimited) as caught:
        client.details(550, force=True)
    assert caught.value.retry_after == 1 and endpoint.call_count == 1
    now[0] = 110
    assert client.details(550).tmdb_id == 550 and endpoint.call_count == 2


def test_release_date_does_not_shift_across_timezone_boundary(client, requests_mock):
    """Regional release dates retain their supplied calendar day."""
    payload = deepcopy(DETAILS)
    payload['release_dates']['results'][0]['release_dates'][0]['release_date'] = '2024-03-31T00:00:00+14:00'
    requests_mock.get(BASE + '/movie/550', json=payload)
    assert client.details(550).releases[0].date == '2024-03-31'


def test_missing_configuration_and_bad_inputs_do_not_make_requests(requests_mock, client):
    """Missing credentials and invalid selection bounds fail before transport."""
    with pytest.raises(ValueError, match='Access Token'):
        MovieMetadataClient('')
    for invalid in (0, -1, True, '550'):
        with pytest.raises(ValueError):
            client.details(invalid)
    for page in (0, 501, True):
        with pytest.raises(ValueError):
            client.search('Movie', page=page)
    assert not requests_mock.called


@pytest.mark.parametrize('token', ['secret\nvalue', 'secret\rvalue', 'secret value', 'secret-\u2603'])
def test_malformed_credentials_never_reach_session_errors(token, requests_mock, caplog):
    """Reject header-invalid credentials before transport can log their contents."""
    with pytest.raises(ValueError) as caught:
        MovieMetadataClient(token)
    assert token not in str(caught.value)
    assert token not in caplog.text
    assert not requests_mock.called


def test_older_inflight_response_cannot_overwrite_force_refresh(client, requests_mock):
    """Serialize an overlapping cache miss and refresh, retaining the fresh result."""
    started, release, refreshing = Event(), Event(), Event()

    def slow_response(request, context):
        started.set()
        assert release.wait(5)
        return DETAILS

    def refresh():
        refreshing.set()
        return client.details(550, force=True)

    endpoint = requests_mock.get(BASE + '/movie/550', [{'json': slow_response}, {'json': dict(DETAILS, title='Fresh')}])
    with ThreadPoolExecutor(max_workers=2) as pool:
        older = pool.submit(client.details, 550)
        try:
            assert started.wait(5)
            newer = pool.submit(refresh)
            assert refreshing.wait(5)
        finally:
            release.set()
        assert older.result().title == 'Fight Club'
        assert newer.result().title == 'Fresh'
    assert client.details(550).title == 'Fresh'
    assert endpoint.call_count == 2


def test_retry_after_http_date_and_invalid_headers(monkeypatch):
    """HTTP-date cooldown uses UTC and invalid delays have a finite default."""
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2024, 3, 31, 0, 59, 59, tzinfo=timezone.utc)

    monkeypatch.setattr('medusa.movies.metadata.datetime', FixedDatetime)
    assert MovieMetadataClient._retry_delay('Sun, 31 Mar 2024 01:00:00 GMT') == 1
    assert MovieMetadataClient._retry_delay('Sun, 31 Mar 2024 01:00:01 GMT') == 2
    for invalid in (None, 'not-a-delay', 'NaN', 'Infinity'):
        assert MovieMetadataClient._retry_delay(invalid) == 60


def test_cache_is_bounded_and_movie_only(client, requests_mock):
    """Movie lookups cannot consume TV response keys or grow without bound."""
    import re

    def details(request, context):
        return {'id': int(request.path.rsplit('/', 1)[1]), 'title': 'Movie'}

    endpoint = requests_mock.get(re.compile(BASE + r'/movie/[0-9]+'), json=details)
    for movie_id in range(1, 258):
        client.details(movie_id)
    assert len(client._cache) == 256
    assert all(key[0] == 'movies' and key[1].startswith('/movie/') for key in client._cache)
    client.details(257)
    assert endpoint.call_count == 257
    client.details(1)
    assert endpoint.call_count == 258
