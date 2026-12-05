# coding=utf-8
"""Tests for selecting the TVDB API version."""

from types import SimpleNamespace

from medusa import app
from medusa.indexers.api import indexerApi
from medusa.indexers.base import Show
from medusa.indexers.config import INDEXER_TVDBV2, get_indexer_config
from medusa.indexers.exceptions import IndexerAuthFailed, IndexerShowNotFound, IndexerUnavailable
from medusa.indexers.tvdbv2.api import API_BASE_TVDB, TVDBv2
from medusa.indexers.tvdbv4.api import TVDBv4
from medusa.metadata import generic
from medusa.session.core import IndexerSession

from mock.mock import Mock

import pytest

from tvdbapiv2.exceptions import ApiException


def test_version_selection_preserves_identity_and_separates_sessions(monkeypatch, requests_mock):
    """Switch both ways without sharing v2's request authentication with v4."""
    factory = indexerApi(INDEXER_TVDBV2)
    monkeypatch.setattr(app, 'TVDB_API_VERSION', 2)
    v2 = factory.indexer(**factory.api_params)
    assert isinstance(v2, TVDBv2)
    assert v2.config['session'].auth is not None
    assert v2.config['session'].api_client.host == API_BASE_TVDB
    monkeypatch.setattr(app, 'TVDB_API_VERSION', 4)
    v4 = factory.indexer(**factory.api_params)
    assert isinstance(v4, TVDBv4)
    assert v4.config['session'] is not v2.config['session']
    assert v4.config['session'].auth is None
    assert get_indexer_config()['indexers']['tvdb']['baseUrl'] == 'https://api4.thetvdb.com/v4/'
    monkeypatch.setattr(app, 'TVDB_V4_API_KEY', 'test-key')
    monkeypatch.setattr(app, 'TVDB_V4_PIN', '')
    requests_mock.post('https://api4.thetvdb.com/v4/login', json={'status': 'success', 'data': {'token': 'v4-token'}})
    requests_mock.get('https://api4.thetvdb.com/v4/search', json={'status': 'success', 'data': []})
    assert v4.search('Show') is None
    assert requests_mock.last_request.headers['Authorization'] == 'Bearer v4-token'
    monkeypatch.setattr(app, 'TVDB_API_VERSION', 2)
    again = factory.indexer(**factory.api_params)
    assert isinstance(again, TVDBv2)
    assert again.config['session'] is v2.config['session']
    assert again.indexer == v4.indexer == 1
    assert again.name == v4.name == 'tvdb'


@pytest.mark.parametrize('status,error', [(401, IndexerAuthFailed), (404, IndexerShowNotFound), (503, IndexerUnavailable)])
def test_v2_show_errors_use_only_direct_endpoint(requests_mock, status, error):
    """Report a direct API failure without retrying another host."""
    session = IndexerSession()
    api = TVDBv2(session=session, cache=False, episodes=False)
    # Authentication is isolated here so this test exercises the actual data request.
    session.auth = None
    requests_mock.get(API_BASE_TVDB + '/series/123', status_code=status, json={'Error': 'Unavailable'})
    with pytest.raises(error):
        api[123]
    assert requests_mock.call_count == 1
    assert requests_mock.last_request.url.startswith(API_BASE_TVDB + '/series/123')
    assert session.api_client.host == API_BASE_TVDB


def test_v2_episode_failure_does_not_return_an_empty_library():
    """An episode endpoint outage must be surfaced to the caller."""
    session = IndexerSession()
    api = TVDBv2(session=session, cache=False)
    session.series_api.series_id_episodes_query_get = Mock(side_effect=ApiException(status=404, reason='Not found'))
    api._set_show_data(123, 'firstaired', '2020-01-01')
    with pytest.raises(IndexerUnavailable, match='404'):
        api._query_series(123)
    session.series_api.series_id_episodes_query_get.assert_called_once()
    assert session.api_client.host == API_BASE_TVDB


def test_existing_series_refreshes_client_after_version_change(create_tvshow, monkeypatch):
    """Cached library clients follow the saved version and retain metadata options."""
    monkeypatch.setattr(app, 'TVDB_API_VERSION', 2)
    show = create_tvshow(indexer=INDEXER_TVDBV2, indexerid=123, lang='fr')
    show.create_indexer(banners=True, actors=True, dvd_order=True, episodes=False)
    previous = show.indexer_api
    assert isinstance(previous, TVDBv2)
    for version, cls in [(4, TVDBv4), (2, TVDBv2)]:
        monkeypatch.setattr(app, 'TVDB_API_VERSION', version)
        current = show.indexer_api
        assert isinstance(current, cls)
        assert current is not previous
        assert current.config['language'] == 'fr'
        assert current.config['banners_enabled']
        assert current.config['actors_enabled']
        assert current.config['dvdorder']
        assert not current.config['episodes_enabled']
        assert show.indexerid == 123
        previous = current


@pytest.mark.parametrize('image_type', ['poster', 'banner'])
@pytest.mark.parametrize('version,thumbnail,expected', [(2, None, 'image_t.jpg'), (4, 'thumb.png', 'thumb.png'), (4, None, 'image.jpg')])
def test_thumbnail_urls_follow_selected_api(monkeypatch, image_type, version, thumbnail, expected):
    """Preserve v2 thumbnail naming and use v4's supplied thumbnail URLs."""
    metadata = generic.GenericMetadata()
    metadata.indexer_api = SimpleNamespace(api_version=version)
    indexed = Show()
    indexed.data[image_type] = 'https://example.com/image.jpg'
    if thumbnail:
        indexed.data[image_type + '_thumb'] = 'https://example.com/' + thumbnail
    monkeypatch.setattr(metadata, '_get_show_data', lambda show: indexed)
    download = Mock(return_value=b'image')
    monkeypatch.setattr(generic, 'get_image', download)
    assert metadata._retrieve_show_image(image_type + '_thumb', SimpleNamespace(indexer=1, externals={})) == b'image'
    download.assert_called_once_with('https://example.com/' + expected, None)
