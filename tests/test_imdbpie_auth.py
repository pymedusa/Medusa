# coding=utf-8
"""Exercise IMDbPie's real request signing and response parsing offline."""

import logging
from datetime import datetime
from unittest.mock import patch

from imdbpie.constants import BASE_URI, SEARCH_BASE_URI
from imdbpie.exceptions import ImdbAPIError

from medusa import imdb

import pytest


CREDENTIALS = {
    'accessKeyId': 'test-access',
    'secretAccessKey': 'test-secret',
    'sessionToken': 'test-session',
    'expirationTimeStamp': '2099-01-01T00:00:00Z',
}


@pytest.fixture
def client(tmp_path, app_config):
    """Keep the real IMDbPie credential cache isolated from Medusa."""
    app_config('CACHE_DIR', str(tmp_path))
    return imdb.Imdb()


def test_title_and_episode_signatures(client, requests_mock, caplog):
    """Sign both plain and parameterized GETs with the same temporary credentials."""
    client._set_creds(dict(CREDENTIALS, expirationTimeStamp='2000-01-01T00:00:00Z', sessionToken='expired'))
    credentials = requests_mock.post(BASE_URI + '/authentication/credentials/temporary/ios82', json={'resource': CREDENTIALS})
    requests_mock.get('https://www.imdb.com/title/tt33258199/')
    title = {'base': {'title': 'Example', 'titleType': 'tvSeries', 'year': 2025}}
    auxiliary = requests_mock.get(BASE_URI + '/title/tt33258199/auxiliary', json={'resource': title})
    episodes = {'episodes': [{'episodeNumber': 1, 'title': 'Premiere'}]}
    detailed = requests_mock.get(
        BASE_URI + '/template/imdb-ios-writable/tv-episodes-v2.jstl/render'
        '?end=500&start=0&season=1&tconst=tt33258199&region=US',
        complete_qs=True, json=episodes,
    )

    with patch('boto.auth.datetime') as clock, caplog.at_level(logging.DEBUG, logger='boto'):
        clock.datetime.utcnow.return_value = datetime(2026, 12, 13)
        assert client.get_title('tt33258199') == title
        assert client.get_title_episodes_detailed('tt33258199', 2, region='US') == episodes

    assert credentials.call_count == 1
    # Reference signatures from botocore SigV4Auth using the fixed inputs above.
    for request, signature in (
        (auxiliary.last_request, 'fa4d99ca5b419d57e5327d03caca335a1ef99818a0dd53f2a198eb5e1ac35276'),
        (detailed.last_request, 'fd72ae3ba73d7bfefd7309f56796cd1c75032e7047cba71e07d8697df468be4f'),
    ):
        assert 'X-Amzn-Authorization' not in request.headers
        assert request.headers['X-Amz-Date'] == '20261213T000000Z'
        assert request.headers['X-Amz-Security-Token'] == 'test-session'
        assert [part.strip() for part in request.headers['Authorization'].split(',')] == [
            'AWS4-HMAC-SHA256 Credential=test-access/20261213/us-east-1/imdbapi/aws4_request',
            'SignedHeaders=host;x-amz-date;x-amz-security-token',
            'Signature=' + signature,
        ]
        assert signature not in caplog.text
    assert 'test-session' not in caplog.text

    # Keep the request details useful without logging either credential.
    messages = [message for name, level, message in caplog.record_tuples if name == 'boto' and level == logging.DEBUG]
    requests = [message.splitlines() for message in messages if message.startswith('CanonicalRequest:\n')]
    assert [lines[1:4] for lines in requests] == [
        ['GET', '/title/tt33258199/auxiliary', ''],
        ['GET', '/template/imdb-ios-writable/tv-episodes-v2.jstl/render', 'end=500&region=US&season=1&start=0&tconst=tt33258199'],
    ]
    for lines in requests:
        assert 'host:api.imdbws.com' in lines
        assert 'x-amz-date:20261213T000000Z' in lines
        assert 'x-amz-security-token:**********' in lines
    assert messages.count('Signature:\n**********') == 2


def test_public_suggestions_do_not_receive_api_credentials(client, requests_mock):
    """Search the public suggestion host without fetching or forwarding API credentials."""
    suggestions = requests_mock.get(SEARCH_BASE_URI + '/suggests/e/Example.json', json={
        'd': [{'id': 'tt33258199', 'l': 'Example', 'y': 2025, 'q': 'TV series'}],
    })
    assert client.search_for_title('Example') == [
        {'imdb_id': 'tt33258199', 'title': 'Example', 'year': '2025', 'type': 'TV series'},
    ]
    for header in ('Authorization', 'X-Amzn-Authorization', 'X-Amz-Security-Token'):
        assert header not in suggestions.last_request.headers


def test_title_authentication_failure_is_reported(client, requests_mock):
    """Propagate a rejected API request without falling back to an unsigned retry."""
    client._set_creds(CREDENTIALS)
    requests_mock.get('https://www.imdb.com/title/tt33258199/')
    auxiliary = requests_mock.get(BASE_URI + '/title/tt33258199/auxiliary', status_code=403,
                                  json={'message': 'Missing Authentication Token'})
    with pytest.raises(ImdbAPIError, match='403 .*Missing Authentication Token'):
        client.get_title('tt33258199')
    assert auxiliary.call_count == 1
