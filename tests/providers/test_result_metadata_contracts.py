# coding=utf-8
"""Wire metadata must remain usable after conversion into real search results."""
from datetime import datetime, timezone

from medusa.providers.nzb.binsearch import BinSearchProvider
from medusa.providers.nzb.newznab import NewznabProvider
from medusa.providers.nzb.nzb_provider import NZBProvider
from medusa.providers.torrent.html.nebulance import NebulanceProvider
from medusa.providers.torrent.torrent_provider import TorrentProvider
from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest


@pytest.mark.parametrize('position', [0, 1, 2])
def test_nzb_enclosure_size_does_not_depend_on_link_order(position):
    provider = NZBProvider('Feed')
    links = [{'rel': 'alternate', 'length': '99'}, {'rel': 'related', 'length': '88'}]
    links.insert(position, {'rel': 'enclosure', 'length': '1024'})
    date = datetime(2026, 12, 2, tzinfo=timezone.utc)
    item = {'title': 'Example S01E02', 'link': 'https://example.test/nzb?id=42&amp;apikey=test', 'links': links,
            'pubdate': date, 'seeders': '5', 'leechers': '2'}
    result = provider.get_result(None, item=item)
    assert result.result_type == 'nzb'
    assert result.name == 'Example.S01E02'
    assert result.url == 'https://example.test/nzb?id=42&apikey=test'
    assert result.size == 1024
    assert (result.seeders, result.leechers) == (5, 2)
    assert result.pubdate == date


@pytest.mark.parametrize('links', [None, [], [{}], [{'length': 5}, {'length': 'invalid'}]])
def test_missing_nzb_metadata_stays_unknown_instead_of_becoming_zero(links):
    result = NZBProvider('Feed').get_result(None, item={'links': links, 'seeders': None, 'leechers': 'invalid'})
    assert (result.name, result.url) == ('', '')
    assert result.size == result.seeders == result.leechers == -1
    assert result.pubdate is None


@pytest.mark.parametrize('factory', [NewznabProvider, BinSearchProvider, TorznabProvider])
def test_adapter_size_and_identity_flow_through_search_result(factory):
    provider = factory() if factory is BinSearchProvider else factory('Custom')
    result = provider.get_result(None, item={'title': 'Example S01E02', 'link': 'https://example.test/download?id=42', 'size': 1024})
    assert result.name == 'Example.S01E02'
    assert result.size == 1024
    assert result.identifier == ('https://example.test/download?id=42' if factory is NewznabProvider else 'Example.S01E02_1024')


@pytest.mark.parametrize('query', ['id=42&apikey={key}', 'apikey={key}&id=42'])
def test_newznab_key_rotation_does_not_create_new_result_identity(query):
    provider = NewznabProvider('Custom')
    first, second = [provider.get_result(None, item={'title': 'Example', 'link': 'https://example.test/api?' + query.format(key=key)})
                     for key in ['old-key', 'new-key']]
    assert first.url != second.url
    assert first.identifier == second.identifier
    other = provider.get_result(None, item={'title': 'Example', 'link': second.url.replace('id=42', 'id=43')})
    assert other.identifier != first.identifier


@pytest.mark.parametrize('query', ['id=42&authkey={key}', 'authkey={key}&id=42'])
def test_nebulance_identity_survives_rotated_credentials_with_id_in_any_position(query):
    provider = NebulanceProvider()
    results = [provider.get_result(None, item={'title': 'Example', 'link': provider.url + '/torrents.php?' + query.format(key=key)})
               for key in ['old-key', 'new-key']]
    assert [result.identifier for result in results] == ['42', '42']


def test_nebulance_url_without_torrent_id_preserves_distinct_identity():
    provider = NebulanceProvider()
    result = provider.get_result(None, item={'title': 'Example', 'link': 'https://example.test/download/42'})
    assert result.identifier == result.url


@pytest.mark.parametrize('row,expected', [
    (['Example S01E02', 'https://example.test/torrent?a=1&amp;b=2', 1024, 5, 2], ('Example.S01E02', 'https://example.test/torrent?a=1&b=2', 1024)),
    (['Example'], ('', '', -1)), ([], ('', '', -1)),
])
def test_legacy_torrent_rows_keep_title_url_and_size_consistent(row, expected):
    result = TorrentProvider('Legacy').get_result(None, item=row)
    assert (result.name, result.url, result.size) == expected
