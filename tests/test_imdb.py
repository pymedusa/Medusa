# coding=utf-8
"""Tests for medusa/imdb.py."""
from __future__ import unicode_literals

import os.path

from medusa import imdb


def test_imdb_cache_dir(app_config):
    # Given
    cache_dir = app_config('CACHE_DIR', '/opt/medusa/data/cache')

    # When
    instance = imdb.Imdb()
    expected = os.path.join(cache_dir, 'diskcache')

    # Then
    assert instance._cachedir == expected


def test_imdb_episode_requests_use_signature_v4(app_config, tmp_path, requests_mock):
    """IMDb accepts the temporary credentials but rejects the old V3 signature."""
    app_config('CACHE_DIR', str(tmp_path))
    client = imdb.Imdb()
    base = 'https://api.imdbws.com'
    credentials = requests_mock.post(base + '/authentication/credentials/temporary/ios82', json={
        'resource': {
            'accessKeyId': 'example',
            'secretAccessKey': 'secret',
            'sessionToken': 'session',
            'expirationTimeStamp': '2099-01-01T00:00:00Z',
        }
    })
    episodes = {'seasons': [{'season': 1, 'episodes': [{'season': 1, 'episode': 1}]}]}
    requests_mock.get(base + '/title/tt0472954/episodes', json={'resource': episodes})
    details = {'episodes': [{'episodeNumber': 1, 'rating': 8.0, 'ratingCount': 123}]}
    requests_mock.get(base + '/template/imdb-ios-writable/tv-episodes-v2.jstl/render', json=details)

    assert client.get_title_episodes('tt0472954') == episodes
    assert client.get_title_episodes_detailed('tt0472954', 1) == details
    assert credentials.call_count == 1
    for request in requests_mock.request_history[1:]:
        headers = request.headers
        assert headers['X-Amz-Security-Token'] == 'session'
        scope = 'AWS4-HMAC-SHA256 Credential=example/{0}/us-east-1/imdbapi/aws4_request'.format(headers['X-Amz-Date'][:8])
        assert headers['Authorization'].startswith(scope)
