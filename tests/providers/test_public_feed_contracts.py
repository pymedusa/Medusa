# coding=utf-8
"""Exercise public feeds from HTTP bytes through parsing and download validation."""
from medusa.providers.torrent.rss.nyaa import NyaaProvider
from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider
from medusa.providers.torrent.xml.torrentz2 import Torrentz2Provider

import pytest


TITLE = 'Example.S01E02.720p.x264-GROUP'
URL = 'https://example.test/download/42'
HASH = 'a' * 40
DATE = 'Wed, 02 Dec 2026 12:00:00 +0000'


def nyaa_feed(extra=''):
    return ('<?xml version="1.0"?><rss xmlns:nyaa="https://nyaa.si/xmlns/nyaa"><channel><title>Nyaa</title>' + extra
            + '<item><title>' + TITLE + '</title><link>' + URL + '</link><pubDate>' + DATE + '</pubDate>'
            '<nyaa:seeders>5</nyaa:seeders><nyaa:leechers>2</nyaa:leechers><nyaa:size>1 KiB</nyaa:size></item></channel></rss>')


def torrentz_feed(extra=''):
    return ('<?xml version="1.0"?><rss><channel>' + extra + '<item><title>' + TITLE + '</title>'
            '<guid>https://torrentz2.eu/' + HASH + '</guid><category>Video</category>'
            '<description>Size: 1 GB Seeds: 5 Peers: 2 Hash: ' + HASH + '</description>'
            '<pubDate>' + DATE + '</pubDate></item></channel></rss>')


@pytest.mark.parametrize('confirmed', [False, True])
def test_nyaa_feed_request_and_normalized_metadata(confirmed, requests_mock):
    provider = NyaaProvider()
    provider.confirmed = confirmed
    endpoint = requests_mock.get(provider.url, text=nyaa_feed(), headers={'Content-Type': 'application/rss+xml'})
    results = provider.search({'Episode': ['Example S01E02']})
    assert len(results) == 1
    assert results[0] == {'title': TITLE, 'link': URL, 'size': 1024, 'seeders': 5, 'leechers': 2,
                          'pubdate': provider.parse_pubdate(DATE)}
    assert endpoint.last_request.qs == {'page': ['rss'], 'c': ['1_0'], 'f': ['2' if confirmed else '0'], 'q': ['example s01e02']}


def test_nyaa_rss_does_not_keep_previous_episode_query(requests_mock):
    provider = NyaaProvider()
    endpoint = requests_mock.get(provider.url, text=nyaa_feed())
    assert len(provider.search({'Episode': ['Example'], 'RSS': ['']})) == 2
    assert [r.qs['q'] for r in endpoint.request_history] == [['example'], ['']]


@pytest.mark.parametrize('factory', [NyaaProvider, Torrentz2Provider])
@pytest.mark.parametrize('body,status', [('', 200), ('<html>Maintenance</html>', 200), ('unavailable', 503),
                                         ('<?xml version="1.0"?><rss><channel/></rss>', 200)])
def test_unavailable_or_empty_feeds_do_not_produce_releases(factory, body, status, requests_mock):
    provider = factory()
    endpoint = requests_mock.get(provider.url if factory is NyaaProvider else provider.urls['feed'], text=body, status_code=status)
    assert provider.search({'RSS': ['']}) == []
    assert endpoint.call_count == 1


@pytest.mark.parametrize('kind', ['missing-title', 'empty-title', 'bad-size', 'unseeded'])
def test_nyaa_invalid_entry_does_not_hide_following_release(kind, requests_mock):
    provider = NyaaProvider()
    provider.minseed = 5
    item = nyaa_feed().split('<item>')[1].split('</item>')[0]
    if kind == 'missing-title':
        item = item.replace('<title>' + TITLE + '</title>', '')
    elif kind == 'empty-title':
        item = item.replace(TITLE, '')
    elif kind == 'bad-size':
        # A missing required field cannot produce a complete normalized item.
        item = item.replace('<nyaa:size>1 KiB</nyaa:size>', '')
    else:
        item = item.replace('<nyaa:seeders>5', '<nyaa:seeders>4')
    requests_mock.get(provider.url, text=nyaa_feed('<item>' + item + '</item>'))
    results = provider.search({'Episode': ['Example']})
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['seeders'] == 5


def test_torrentz_request_metadata_and_rss_default_are_independent(requests_mock):
    provider = Torrentz2Provider()
    endpoint = requests_mock.get(provider.urls['feed'], text=torrentz_feed())
    results = provider.search({'Episode': ['Example'], 'RSS': ['']})
    assert len(results) == 2
    assert results[0]['title'] == TITLE
    assert results[0]['size'] == 1073741824
    assert (results[0]['seeders'], results[0]['leechers']) == (5, 2)
    assert results[0]['link'].startswith('magnet:?xt=urn:btih:' + HASH)
    assert [r.qs['f'] for r in endpoint.request_history] == [['example'], ['tv added:2d']]


@pytest.mark.parametrize('kind', ['audio', 'empty-title', 'missing-guid', 'bad-description', 'unseeded'])
def test_torrentz_bad_entries_do_not_hide_following_release(kind):
    provider = Torrentz2Provider()
    provider.minseed = 5
    item = torrentz_feed().split('<item>')[1].split('</item>')[0]
    if kind == 'audio':
        item = item.replace('<category>Video', '<category>Audio')
    elif kind == 'empty-title':
        item = item.replace(TITLE, '')
    elif kind == 'missing-guid':
        item = item.replace('<guid>https://torrentz2.eu/' + HASH + '</guid>', '')
    elif kind == 'bad-description':
        item = item.replace('Size: 1 GB Seeds: 5 Peers: 2 Hash:', 'invalid')
    else:
        item = item.replace('Seeds: 5', 'Seeds: 4')
    results = provider.parse(torrentz_feed('<item>' + item + '</item>'), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE


@pytest.mark.parametrize('digest,valid', [('a' * 40, True), ('A' * 32, True), ('a' * 33, False), ('x' * 40, False),
                                          ('a' * 41, False), ('_' * 40, False)])
def test_custom_rss_rejects_magnets_the_downloader_cannot_use(digest, valid, requests_mock):
    provider = TorrentRssProvider('Custom', url='https://example.test/rss')
    feed = nyaa_feed().replace(URL, 'magnet:?xt=urn:btih:' + digest)
    endpoint = requests_mock.get(provider.url, text=feed)
    assert provider.validate_rss()['result'] is valid
    assert requests_mock.call_count == endpoint.call_count == 1


@pytest.mark.parametrize('body,valid', [(b'd4:infod4:name7:Exampleee', True), (b'li1ee', False), (b'de', False),
                                        (b'd4:infolee', False), (b'd4:infodee', False)])
def test_custom_rss_requires_torrent_metadata_not_just_bencode(body, valid, requests_mock, tmp_path, app_config):
    app_config('CACHE_DIR', str(tmp_path))
    provider = TorrentRssProvider('Custom', url='https://example.test/rss')
    requests_mock.get(provider.url, text=nyaa_feed())
    requests_mock.get(URL, content=body)
    assert provider.validate_rss()['result'] is valid
    if not valid:
        assert (tmp_path / 'custom_torrent.html').read_bytes() == body


def test_invalid_custom_rss_cookies_do_not_fetch_feed(requests_mock):
    provider = TorrentRssProvider('Custom', url='https://example.test/rss', cookies='uid=42')
    result = provider.validate_rss()
    assert result['result'] is False
    assert 'required cookies' in result['message']
    assert not requests_mock.called
