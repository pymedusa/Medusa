# coding=utf-8
"""Provider transport and data contracts using local responses and files."""
from base64 import b32encode
from types import SimpleNamespace

from medusa.providers.generic_provider import GenericProvider
from medusa.providers.nzb.nzb_provider import NZBProvider
from medusa.providers.prowlarr import ProwlarrManager
from medusa.providers.torrent.torrent_provider import TorrentProvider

import pytest


@pytest.mark.parametrize('length', range(7))
def test_short_torrent_rows_have_safe_metadata_defaults(length):
    provider = TorrentProvider('Test')
    row = ['Example', 'https://example.test/torrent', 1024, 4, 2, 'date'][:length]
    assert provider._get_result_info(row) == ((4, 2) if length >= 5 else (-1, -1))
    assert provider._get_pubdate(row) == ('date' if length >= 6 else None)
    assert provider._get_size(row) == (1024 if length >= 3 else -1)


@pytest.mark.parametrize('digest', ['0123456789abcdef0123456789abcdef01234567', 'abcdef0123456789abcdef0123456789abcdef01'])
def test_base32_and_hex_magnets_resolve_to_the_same_hash(digest):
    provider = TorrentProvider('Test')
    base32 = b32encode(bytes.fromhex(digest)).decode('ascii')
    for encoded in (digest, digest.upper(), base32, base32.lower()):
        result = provider._get_info_from_magnet('magnet:?xt=urn:btih:' + encoded + '&dn=Example')
        assert result == digest.upper()
        assert isinstance(result, str)


@pytest.mark.parametrize('digest', ['', 'x' * 40, '0' * 32, 'a' * 33, 'a' * 39, 'a' * 41, '_' * 40])
def test_malformed_magnet_hash_is_rejected_without_raising(digest):
    assert TorrentProvider._get_info_from_magnet('magnet:?xt=urn:btih:' + digest) is False


@pytest.mark.parametrize('suffix', ['', '/'])
def test_prowlarr_preserves_reverse_proxy_prefix(requests_mock, suffix):
    url = 'https://example.test/prowlarr' + suffix
    health = requests_mock.get('https://example.test/prowlarr/api/v1/health', json=[])
    indexers = requests_mock.get('https://example.test/prowlarr/api/v1/indexer', json=[{'id': 1, 'name': 'Example'}])
    manager = ProwlarrManager(url, 'test-key')
    assert manager.test_connectivity() is True
    assert manager.get_indexers() == [{'id': 1, 'name': 'Example'}]
    assert health.last_request.headers['x-api-key'] == 'test-key'
    assert indexers.last_request.headers['x-api-key'] == 'test-key'


@pytest.mark.parametrize('status', [401, 403, 500])
def test_prowlarr_failed_responses(requests_mock, status):
    requests_mock.get('https://example.test/api/v1/health', status_code=status)
    requests_mock.get('https://example.test/api/v1/indexer', status_code=status)
    manager = ProwlarrManager('https://example.test/', 'key')
    assert manager.test_connectivity() is False
    assert manager.get_indexers() is False


@pytest.mark.parametrize('provider_class,setting', [(TorrentProvider, 'USE_TORRENTS'), (NZBProvider, 'USE_NZBS')])
@pytest.mark.parametrize('enabled,global_enabled', [(False, False), (True, False), (False, True), (True, True)])
def test_provider_requires_local_and_global_enablement(provider_class, setting, enabled, global_enabled, app_config):
    provider = provider_class('Test')
    provider.enabled = enabled
    app_config(setting, global_enabled)
    assert provider.is_active() is (enabled and global_enabled)


@pytest.mark.parametrize('content,valid', [(b'd4:infod4:name7:Exampleee', True), (b'<html>login</html>', False), (b'', False)])
def test_torrent_verification_uses_actual_file_content(tmp_path, content, valid):
    path = tmp_path / 'test.torrent'
    path.write_bytes(content)
    assert bool(TorrentProvider('Test')._verify_download(str(path))) is valid


def test_missing_torrent_and_magnet_files_are_rejected(tmp_path):
    provider = TorrentProvider('Test')
    assert provider._verify_download(str(tmp_path / 'missing')) is False
    assert provider._verify_magnet(str(tmp_path / 'missing')) is False


def test_magnet_file_round_trip(tmp_path):
    provider = TorrentProvider('Test')
    result = SimpleNamespace(name='Example', url='magnet:?xt=urn:btih:' + 'a' * 40)
    filename = str(tmp_path / 'Example')
    assert provider.create_magnet(filename, result) is True
    assert (tmp_path / 'Example.magnet').read_text() == result.url
    assert provider._verify_magnet(filename + '.magnet') is True


def test_redirect_to_magnet(requests_mock):
    url = 'https://example.test/download/1'
    magnet = 'magnet:?xt=urn:btih:' + 'a' * 40
    requests_mock.get(url, status_code=302, headers={'Location': magnet})
    assert TorrentProvider('Test').get_redirect_url(url) == magnet


@pytest.mark.parametrize('cookies,expected', [
    ('uid=123;pass=abc', {'uid': '123', 'pass': 'abc'}),
    ('uid=123; pass=abc', {'uid': '123', 'pass': 'abc'}),
    ('uid=123;pass=abc==', {'uid': '123', 'pass': 'abc=='}),
])
def test_cookie_values_and_separator_whitespace(cookies, expected):
    provider = GenericProvider('Test')
    provider.enable_cookies = True
    provider.required_cookies = ('uid', 'pass')
    provider.cookies = cookies
    assert provider.add_cookies_from_ui()['result'] is True
    assert provider.session.cookies.get_dict() == expected


@pytest.mark.parametrize('cookies', ['', 'uid=123;broken', 'uid=;pass=abc', 'uid=123', 'not a cookie'])
def test_invalid_cookies_are_rejected_atomically(cookies, monkeypatch):
    provider = GenericProvider('Test')
    provider.enable_cookies = True
    provider.required_cookies = ('uid', 'pass')
    provider.cookies = cookies
    assert provider.add_cookies_from_ui()['result'] is False
    assert provider.session.cookies.get_dict() == {}
