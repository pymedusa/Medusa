# coding=utf-8
"""Configured mirrors must be validated and used for actual search requests."""
from importlib import import_module

import pytest

from requests_mock import ANY

from tests.providers.test_html_contracts import document
from tests.providers.test_json_contracts import CASES, payload
from tests.providers.test_public_html_contracts import page, torrent_row


KINDS = {'thepiratebay': 'html', 'iptorrents': 'html', 'yggtorrent': 'html', 'bitcannon': 'json', 'torrentday': 'json'}


def make_provider(name):
    return type(import_module('medusa.providers.torrent.' + KINDS[name] + '.' + name).provider)()


@pytest.mark.parametrize('name', KINDS)
@pytest.mark.parametrize('url', ['not a URL', 'file:///tmp/torrent'])
def test_invalid_custom_url_prevents_any_network_request(name, url, requests_mock):
    provider = make_provider(name)
    provider.custom_url = url
    assert provider.search({'Episode': ['Example']}) == []
    assert not requests_mock.called


@pytest.mark.parametrize('name', KINDS)
def test_valid_custom_url_routes_search_to_configured_mirror(name, requests_mock, monkeypatch):
    provider = make_provider(name)
    provider.custom_url = 'https://mirror.test/'
    provider.api_key = 'test-key'
    monkeypatch.setattr(provider, 'login', lambda: True)
    if KINDS[name] == 'json':
        endpoint = requests_mock.get(ANY, json=payload(name, [CASES[name][0]]))
    else:
        body = page(name, torrent_row(name)) if name == 'thepiratebay' else document(name)
        endpoint = requests_mock.get(ANY, text=body)
    results = provider.search({'Episode': ['Example']})
    assert len(results) == 1
    assert endpoint.call_count == 1
    assert endpoint.last_request.hostname == 'mirror.test'
    assert provider.url == provider.custom_url
    if name == 'bitcannon':
        assert endpoint.last_request.qs['apikey'] == ['test-key']
    if name == 'torrentday':
        assert results[0]['link'].startswith('https://mirror.test/download.php/')
