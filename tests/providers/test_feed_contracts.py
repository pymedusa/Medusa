# coding=utf-8
"""RSS/NZB input validation and blackhole downloads with local responses."""
from types import SimpleNamespace

from feedparser import FeedParserDict

from medusa.helper.exceptions import AuthException
from medusa.providers.nzb.anizb import Anizb
from medusa.providers.nzb.binsearch import BinSearchProvider
from medusa.providers.nzb.nzb_provider import NZBProvider
from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider
from medusa.providers.torrent.rss.shazbat import ShazbatProvider

import pytest


MAGNET = 'magnet:?xt=urn:btih:' + 'a' * 40
URL = 'https://example.test/download/42'
NZB = b'<nzb><file><segments><segment bytes="1024" number="1">id</segment></segments></file></nzb>'


@pytest.mark.parametrize('item,expected', [
    ({'torrent_magneturi': MAGNET, 'links': [FeedParserDict(href=URL, rel='enclosure')], 'link': 'ignored'}, MAGNET),
    ({'links': [FeedParserDict(href=URL, rel='enclosure')], 'link': 'ignored'}, URL),
    ({'enclosures': [], 'link': URL}, URL), ({}, None),
])
def test_rss_link_precedence_and_custom_title(item, expected):
    provider = TorrentRssProvider('Feed', title_tag='release')
    item = FeedParserDict(item, release='Example S01E02')
    assert provider._get_title_and_url(item) == ('Example.S01E02', expected)


@pytest.mark.parametrize('entry,valid,message', [
    (None, False, 'No items'), ({'link': URL}, False, 'title'),
    ({'title': 'Example'}, False, 'url'),
    ({'title': 'Example', 'link': MAGNET}, True, 'Parsed correctly'),
])
def test_rss_validation_reports_missing_fields(monkeypatch, entry, valid, message):
    provider = TorrentRssProvider('Feed', url='https://example.test/feed')
    monkeypatch.setattr(provider.cache, '_get_rss_data', lambda: {'entries': [FeedParserDict(entry)] if entry else []})
    result = provider.validate_rss()
    assert result['result'] is valid
    assert message in result['message']


@pytest.mark.parametrize('content,valid', [(b'd4:infod4:name7:Exampleee', True), (b'<html>login</html>', False)])
def test_rss_validation_fetches_torrent_and_dumps_invalid_body(monkeypatch, requests_mock, app_config, tmp_path, content, valid):
    app_config('CACHE_DIR', str(tmp_path))
    provider = TorrentRssProvider('Feed', url='https://example.test/feed')
    monkeypatch.setattr(provider.cache, '_get_rss_data', lambda: {'entries': [FeedParserDict(title='Example', link=URL)]})
    requests_mock.get(URL, content=content)
    assert provider.validate_rss()['result'] is valid
    if not valid:
        assert (tmp_path / 'custom_torrent.html').read_bytes() == content


@pytest.mark.parametrize('body,status,expected', [(NZB, 200, NZB), (b'<html>login</html>', 200, None), (b'', 200, None), (b'error', 500, None)])
def test_binsearch_post_download_validates_content(requests_mock, body, status, expected):
    provider = BinSearchProvider()
    endpoint = requests_mock.post(URL, content=body, status_code=status)
    result = SimpleNamespace(name='Example', url=URL + '|nzb_id=42')
    assert provider.download_nzb_for_post(result) == expected
    assert endpoint.last_request.text == '42=on&action=nzb'


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_anizb_search_skips_bad_items_and_preserves_size_and_date(requests_mock, mode):
    provider = Anizb()
    xml = ('<?xml version="1.0"?><rss><channel><item><title>Missing URL</title></item>'
           '<item><title>Example.S01E02</title><enclosure url="' + URL + '" length="1024"/>'
           '<pubDate>Wed, 02 Dec 2026 12:00:00 +0000</pubDate></item></channel></rss>')
    endpoint = requests_mock.get(provider.urls['search'], text=xml)
    results = provider.search({mode: ['Example S01E02']})
    assert len(results) == 1
    assert results[0]['title'] == 'Example.S01E02'
    assert results[0]['link'] == URL
    assert provider._get_size(results[0]) == 1024
    assert results[0]['pubdate'].isoformat() == '2026-12-02T12:00:00+00:00'
    if mode != 'RSS':
        assert endpoint.last_request.qs['q'] == ['example s01e02']


@pytest.mark.parametrize('body,status', [('', 200), ('<html>Login</html>', 200), ('unavailable', 500)])
def test_anizb_rejects_non_xml_responses(requests_mock, body, status):
    provider = Anizb()
    requests_mock.get(provider.urls['search'], text=body, status_code=status)
    assert provider.search({'RSS': ['']}) == []


def test_nzb_blackhole_has_one_extension_and_exact_content(tmp_path, app_config, requests_mock):
    app_config('NZB_DIR', str(tmp_path))
    app_config('SYS_ENCODING', 'UTF-8')
    provider = NZBProvider('Test')
    endpoint = requests_mock.get(URL, content=NZB)
    result = SimpleNamespace(provider=provider, name='Example.S01E02', url=URL)
    assert provider.download_result(result) is True
    assert list(tmp_path.iterdir()) == [tmp_path / 'Example.S01E02.nzb']
    assert (tmp_path / 'Example.S01E02.nzb').read_bytes() == NZB
    assert endpoint.last_request.headers['Referer'] == 'https://example.test/'


def test_shazbat_requires_credentials_before_fetching():
    provider = ShazbatProvider()
    with pytest.raises(AuthException):
        provider._check_auth()
    provider.passkey = 'test-key'
    assert provider._check_auth() is True


def test_shazbat_cache_request_preserves_auth_and_recent_window(monkeypatch):
    provider = ShazbatProvider()
    provider.passkey = 'test-key'
    calls = []

    def get_feed(url, params):
        calls.append((url, params))
        return {'entries': []}
    monkeypatch.setattr(provider.cache, 'get_rss_feed', get_feed)
    assert provider.cache._get_rss_data() == {'entries': []}
    assert calls == [(provider.urls['rss_recent'], {'passkey': 'test-key', 'fname': 'true', 'limit': 100, 'duration': '2 hours'})]


@pytest.mark.parametrize('body', ['', '<html>Maintenance</html>', '<form method="post" action="download.php"></form>'])
def test_binsearch_missing_form_or_table_is_not_a_result(body):
    assert BinSearchProvider().parse(body, 'Episode') == []


def test_binsearch_skips_truncated_rows_and_extracts_post_target():
    provider = BinSearchProvider()
    html = ('<form method="post" action="download.php"><table class="xMenuT">'
            '<tr><th></th><th></th><th>Subject</th><th>Age</th></tr>'
            '<tr><td>truncated</td></tr><tr><td>1</td><td><input name="42"/></td>'
            '<td>"Example.S01E02.rar" size: 1.0&nbsp;KB, parts: 1</td><td>1-hour</td></tr>'
            '</table></form>')
    results = provider.parse(html, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == 'Example.S01E02'
    assert results[0]['size'] == 1024
    assert results[0]['link'] == 'https://www.binsearch.info/download.php|nzb_id=42'
    assert results[0]['pubdate'] is not None


@pytest.mark.parametrize('body,status,expected', [(NZB, 200, True), (b'<html>login</html>', 200, False), (b'', 200, False),
                                                  (b'error', 503, False)])
def test_binsearch_blackhole_validates_saved_nzb(tmp_path, app_config, requests_mock, body, status, expected):
    app_config('NZB_DIR', str(tmp_path))
    app_config('SYS_ENCODING', 'UTF-8')
    provider = BinSearchProvider()
    endpoint = requests_mock.post(URL, content=body, status_code=status)
    result = SimpleNamespace(provider=provider, name='Example.S01E02', url=URL + '|nzb_id=42')
    assert provider.download_result(result) is expected
    assert endpoint.last_request.text == '42=on&action=nzb'
    assert endpoint.last_request.headers['Referer'] == 'https://example.test/'
    if expected:
        assert (tmp_path / 'Example.S01E02.nzb').read_bytes() == NZB
    else:
        assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('method', ['download_result', 'download_nzb_for_post'])
def test_binsearch_login_failure_does_not_request_or_save_download(method, requests_mock, monkeypatch, tmp_path, app_config):
    app_config('NZB_DIR', str(tmp_path))
    provider = BinSearchProvider()
    monkeypatch.setattr(provider, 'login', lambda: False)
    result = SimpleNamespace(provider=provider, name='Example', url=URL + '|nzb_id=42')
    assert getattr(provider, method)(result) is False
    assert not requests_mock.called
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('content,valid', [
    (NZB, True), (NZB.replace(b'<nzb>', b'<nzb xmlns="http://www.newzbin.com/DTD/2003/nzb">'), True),
    (b'<html>Login</html>', False), (b'', False), (b'<nzb/>', False),
    (b'<nzb><file><segments><segment bytes="1" number="1"></segment></segments></file></nzb>', False),
    (b'<nzb><file><segments><segment>message-id</segment>', False),
])
def test_nzb_file_validation_checks_structure_and_removes_invalid_downloads(tmp_path, content, valid):
    path = tmp_path / 'Example.nzb'
    path.write_bytes(content)
    assert NZBProvider('Test')._verify_download(str(path)) is valid
    assert path.exists() is valid
    if valid:
        assert path.read_bytes() == content


def test_missing_nzb_file_cannot_be_reported_as_downloaded(tmp_path):
    assert NZBProvider('Test')._verify_download(str(tmp_path / 'missing.nzb')) is False


@pytest.mark.parametrize('data,expected', [
    ({'bozo': 0, 'entries': [], 'feed': {'title': 'Shazbat'}}, True),
    ({'bozo': 1, 'entries': [], 'feed': {}}, False),
    ({'bozo': 1}, False),
    ({'bozo': 1, 'entries': [{'title': 'Example'}], 'feed': {'title': 'Shazbat'}}, True),
])
def test_shazbat_cache_rejects_broken_auth_feed_but_accepts_usable_entries(data, expected):
    provider = ShazbatProvider()
    provider.passkey = 'test-key'
    assert provider.cache._check_auth(data) is expected


def test_shazbat_cache_cannot_authenticate_without_passkey():
    provider = ShazbatProvider()
    with pytest.raises(AuthException, match='missing'):
        provider.cache._check_auth({'bozo': 0, 'entries': [], 'feed': {}})
