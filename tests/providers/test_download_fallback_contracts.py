# coding=utf-8
"""Exercise real blackhole files, torrent caches, and magnet fallback."""
from base64 import b32encode
from types import SimpleNamespace

from medusa.providers.torrent.torrent_provider import TorrentProvider
from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest


HASH = '0123456789abcdef0123456789abcdef01234567'
MAGNET = 'magnet:?xt=urn:btih:' + HASH
TORRENT = b'd4:infod4:name7:Exampleee'


@pytest.fixture
def download(tmp_path, app_config):
    app_config('TORRENT_DIR', str(tmp_path))
    app_config('SYS_ENCODING', 'UTF-8')
    app_config('SAVE_MAGNET_FILE', False)
    provider = TorrentProvider('Test')
    provider.bt_cache_urls = ['https://cache.test/{info_hash}']
    return provider, SimpleNamespace(provider=provider, name='Example.S01E02', url=MAGNET)


@pytest.mark.parametrize('body,status,success', [(TORRENT, 200, True), (b'Login required', 200, False), (b'Unavailable', 500, False)])
def test_cached_torrent_download_verifies_actual_file(download, tmp_path, requests_mock, body, status, success):
    provider, result = download
    endpoint = requests_mock.get('https://cache.test/' + HASH.upper(), content=body, status_code=status)
    assert provider.download_result(result) is success
    assert endpoint.call_count == 1
    if success:
        assert (tmp_path / 'Example.S01E02.torrent').read_bytes() == TORRENT
    else:
        assert not (tmp_path / 'Example.S01E02.torrent').exists()
    assert not (tmp_path / 'Example.S01E02.magnet').exists()


@pytest.mark.parametrize('cache', ['failed', 'requires-name', 'empty'])
def test_magnet_fallback_survives_unusable_caches(download, tmp_path, app_config, requests_mock, cache):
    provider, result = download
    app_config('SAVE_MAGNET_FILE', True)
    if cache == 'empty':
        provider.bt_cache_urls = []
    elif cache == 'requires-name':
        provider.bt_cache_urls = ['https://cache.test/{torrent_name}/{info_hash}']
    else:
        requests_mock.get('https://cache.test/' + HASH.upper(), status_code=500)
    assert provider.download_result(result) is True
    assert (tmp_path / 'Example.S01E02.magnet').read_text() == MAGNET
    if cache != 'failed':
        assert not requests_mock.called


def test_later_cache_is_tried_before_magnet_fallback(download, tmp_path, requests_mock, monkeypatch, app_config):
    provider, result = download
    app_config('SAVE_MAGNET_FILE', True)
    provider.bt_cache_urls = ['https://first.test/{info_hash}', 'https://second.test/{info_hash}']
    monkeypatch.setattr('medusa.providers.torrent.torrent_provider.shuffle', lambda values: None)
    requests_mock.get('https://first.test/' + HASH.upper(), status_code=500)
    requests_mock.get('https://second.test/' + HASH.upper(), content=TORRENT)
    assert provider.download_result(result) is True
    assert (tmp_path / 'Example.S01E02.torrent').read_bytes() == TORRENT
    assert not (tmp_path / 'Example.S01E02.magnet').exists()
    assert requests_mock.call_count == 2


@pytest.mark.parametrize('url', ['', 'magnet:?xt=urn:btih:invalid'])
def test_invalid_urls_do_not_create_files_or_request_caches(download, tmp_path, requests_mock, app_config, url):
    provider, result = download
    app_config('SAVE_MAGNET_FILE', True)
    result.url = url
    assert provider.download_result(result) is False
    assert list(tmp_path.iterdir()) == []
    assert not requests_mock.called


def test_torznab_redirect_to_magnet_uses_cache_hash(download, tmp_path, requests_mock):
    _, result = download
    provider = TorznabProvider('Test')
    provider.bt_cache_urls = ['https://cache.test/{info_hash}']
    result.provider, result.url = provider, 'https://indexer.test/42'
    requests_mock.get(result.url, status_code=302, headers={'Location': MAGNET})
    urls, filename = provider._make_url(result)
    assert urls == ['https://cache.test/' + HASH.upper()]
    assert filename == str(tmp_path / result.name)
    assert result.url == MAGNET


def test_magnet_identifiers_are_independent_of_encoding_case_and_trackers():
    base32 = b32encode(bytes.fromhex(HASH)).decode('ascii')
    identifiers = [TorrentProvider._get_identifier(SimpleNamespace(url='magnet:?xt=urn:btih:' + digest + '&tr=tracker'))
                   for digest in [HASH, HASH.upper(), base32, base32.lower()]]
    assert len(set(identifiers)) == 1


@pytest.mark.parametrize('content', [b'de', b'le', b'i42e', b'd4:info0:e', b'd4:info4:junke'])
def test_bencoded_non_torrent_is_rejected_and_removed(tmp_path, content, app_config):
    app_config('SYS_ENCODING', 'UTF-8')
    path = tmp_path / 'invalid.torrent'
    path.write_bytes(content)
    assert not TorrentProvider('Test')._verify_download(str(path))
    assert not path.exists()
