# coding=utf-8
"""Pagination limits, early termination, and alias aggregation."""
from medusa.providers.torrent.html.bjshare import BJShareProvider
from medusa.providers.torrent.json.eztv import EztvProvider
from medusa.providers.torrent.json.torrentleech import TorrentLeechProvider

import pytest

from requests_mock import ANY


def torrent_page(identifier):
    return {'torrentList': [{'name': 'Example.S01E02', 'fid': identifier, 'filename': 'example.torrent',
                             'seeders': 5, 'leechers': 2, 'size': 1024, 'addedTimestamp': '2026-12-02 12:00:00'}]}


@pytest.mark.parametrize('found,limit,pages', [(101, 1000, [2]), (1000, 200, [2]), (1000, 100, []), (50, 1000, [])])
def test_torrentleech_respects_available_results_and_configured_limit(requests_mock, found, limit, pages):
    provider = TorrentLeechProvider()
    provider.max_torrents = limit
    endpoint = requests_mock.get(ANY, json=torrent_page(42))
    result = provider._pagination({'numFound': found, 'perPage': 100}, 'Episode', 'https://example.test/search/')
    assert [r.url for r in endpoint.request_history] == ['https://example.test/search/page/{}/'.format(p) for p in pages]
    assert len(result) == len(pages)
    if result:
        assert result[0]['link'] == 'https://www.torrentleech.org/download/42/example.torrent'


def test_torrentleech_stops_at_empty_page(requests_mock):
    provider = TorrentLeechProvider()
    provider.max_torrents = 1000
    endpoint = requests_mock.get(ANY, json={'torrentList': []})
    assert provider._pagination({'numFound': 1000, 'perPage': 100}, 'RSS', 'https://example.test/') == []
    assert endpoint.call_count == 1


def test_torrentleech_zero_page_size_does_not_divide_or_fetch(requests_mock):
    assert TorrentLeechProvider()._pagination({'numFound': 100, 'perPage': 0}, 'RSS', 'https://example.test/') == []
    assert not requests_mock.called


@pytest.mark.parametrize('next_page', [False, True])
def test_bjshare_alias_results_are_not_repeated(monkeypatch, requests_mock, next_page):
    provider = BJShareProvider()
    monkeypatch.setattr(provider, 'login', lambda: True)
    # Parser correctness is tested separately; here each response has a distinct release.
    monkeypatch.setattr(provider, 'parse', lambda body, mode: {'items': [body.decode()], 'has_next_page': next_page})
    endpoint = requests_mock.get(provider.urls['search'], [{'text': str(n)} for n in range(1, 5)])
    result = provider.search({'Episode': ['Example S01E02', 'Alias S01E02']})
    expected = ['1', '2', '3', '4'] if next_page else ['1', '2']
    assert result == expected
    assert endpoint.call_count == len(expected)
    assert [r.qs['page'] for r in endpoint.request_history] == ([['1'], ['2'], ['1'], ['2']] if next_page else [['1'], ['1']])


@pytest.mark.parametrize('empty_page', [False, True])
def test_eztv_stops_at_empty_page_or_page_limit(requests_mock, empty_page):
    provider = EztvProvider()
    provider.max_pages = 2
    row = {'title': 'Example.S01E02', 'magnet_url': 'magnet:?xt=urn:btih:' + 'a' * 40,
           'seeds': 5, 'peers': 2, 'size_bytes': 1024, 'date_released_unix': 1796212800}
    endpoint = requests_mock.get(provider.urls['api'], [
        {'json': {'torrents': [row]}}, {'json': {'torrents': [] if empty_page else [row]}},
    ])
    result = provider.search({'RSS': ['']})
    assert len(result) == (1 if empty_page else 2)
    assert [r.qs['page'] for r in endpoint.request_history] == [['1'], ['2']]
