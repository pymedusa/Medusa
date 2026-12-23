# coding=utf-8
"""Tests for the Torznab api endpoint built from the configured url."""

from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest


CAPS = (
    '<caps><searching><tv-search available="yes" supportedParams="q,season,ep,tvdbid"/></searching>'
    '<categories><category id="5000" name="TV"/></categories></caps>'
)


@pytest.mark.parametrize('url, endpoint', [
    ('http://host:4000/indexer/amule', 'http://host:4000/indexer/amule/api'),
    ('http://host:4000/indexer/amule/', 'http://host:4000/indexer/amule/api'),
    ('http://host:9117', 'http://host:9117/api'),
    ('http://host:9696/3/api', 'http://host:9696/3/api'),
])
def test_requests_keep_the_configured_path(url, endpoint, requests_mock):
    provider = TorznabProvider('Example', url, api_key='key')
    caps = requests_mock.get(endpoint, text=CAPS)

    capabilities = provider.get_capabilities()
    provider.search({'RSS': ['']})

    assert capabilities.success
    assert caps.call_count == 2
    assert [request.qs['t'] for request in caps.request_history] == [['caps'], ['search']]
