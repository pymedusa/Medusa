# coding=utf-8
"""Tests for medusa/imdb.py."""
from __future__ import unicode_literals

import json
import os.path
import tempfile
from datetime import date
from types import SimpleNamespace

from diskcache_community import Cache, Disk

from imdbpie import ImdbAPIError

from medusa import helpers, imdb
from medusa.indexers.imdb.api import Imdb as ImdbIndexer

import pytest

from requests import Session


BASE = 'https://api.imdbws.com'
TITLE_AUXILIARY = BASE + '/template/imdb-ios-writable/title-auxiliary-v31.jstl/render'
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


@pytest.mark.parametrize('title, query, result', [
    ('München', 'Munchen', {'id': 'tt13710668', 'l': 'München Mord', 'y': 2013, 'q': 'TV series'}),
    ('Кухня', 'Kuhnya', {'id': 'tt5029190', 'l': 'Dva s polovinoy povara. Otkrytaya kuhnya', 'y': 2013, 'q': 'TV series'}),
])
def test_imdb_search_transliterates_unicode_titles(credentials, requests_mock, title, query, result):
    """Transliterate the search URL and preserve the original result text."""
    url = 'https://v2.sg.media-imdb.com/suggests/{0}/{1}.json'.format(query[0].lower(), query)
    requests_mock.get(url, text='imdb${0}({1})'.format(query, json.dumps({'d': [result]})))

    assert imdb.Imdb().search_for_title(title) == [
        {'title': result['l'], 'year': '2013', 'imdb_id': result['id'], 'type': 'TV series'}
    ]


def test_imdb_search_without_transliterable_characters(requests_mock):
    """Skip the lookup when trans leaves no searchable characters."""
    indexer = ImdbIndexer(session=Session())

    assert indexer.search('東京') is None
    assert helpers.title_to_imdb('서울', 2025, indexer.imdb_api) is None
    assert not requests_mock.called


def test_imdb_empty_query_still_raises(requests_mock):
    """Keep the IMDbPie validation error for an empty query."""
    with pytest.raises(ValueError, match='invalid query'):
        imdb.Imdb().search_for_title('')
    assert not requests_mock.called
