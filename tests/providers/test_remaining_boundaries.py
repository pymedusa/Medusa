# coding=utf-8
"""Failure boundaries must preserve valid results and avoid unauthorized requests."""
from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace

from medusa.providers.generic_provider import GenericProvider
from medusa.providers.torrent.html.tokyotoshokan import TokyoToshokanProvider
from medusa.providers.torrent.json.rarbg import RarbgProvider
from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider
from medusa.providers.torrent.torrent_provider import TorrentProvider

import pytest

from tests.providers.test_tokyotoshokan_dates import release


@pytest.mark.parametrize('kind,name', [
    ('json', 'privatehd'), ('json', 'ncore'), ('json', 'torrentleech'),
    ('html', 'hdspace'), ('html', 'pretome'), ('html', 'hdtorrents'), ('html', 'nordicbits'),
])
def test_failed_login_prevents_search_requests(kind, name, monkeypatch, requests_mock):
    provider = type(import_module('medusa.providers.torrent.' + kind + '.' + name).provider)()
    monkeypatch.setattr(provider, 'login', lambda: False)
    assert provider.search({'Episode': ['Example S01E02']}) == []
    assert not requests_mock.called


@pytest.mark.parametrize('bad', [None, [], {}, {'title': ''}, {'title': 'Bad', 'download': None}])
def test_rarbg_bad_row_cannot_hide_following_release(bad):
    provider = RarbgProvider()
    good = {'title': 'Example S01E02', 'download': 'https://example.test/42', 'seeders': 5, 'leechers': 2, 'size': 1024}
    result = provider.parse({'torrent_results': [deepcopy(bad), good]}, 'Episode')
    assert len(result) == 1
    assert result[0]['title'] == 'Example S01E02'
    assert result[0]['link'].startswith('https://example.test/42')
    assert result[0]['seeders'] == 5


def test_rarbg_seed_threshold_rejects_underseeded_episode():
    provider = RarbgProvider()
    provider.minseed = 5
    rows = [{'title': 'Example', 'download': 'https://example.test/42', 'seeders': n} for n in [4, 5]]
    results = provider.parse({'torrent_results': rows}, 'Episode')
    assert len(results) == 1
    assert results[0]['seeders'] == 5


@pytest.mark.parametrize('value', [None, 42, b'magnet:?xt=urn:btih:' + b'a' * 40])
def test_non_text_magnets_are_rejected(value):
    assert TorrentProvider._get_info_from_magnet(value) is False


def test_invalid_magnet_file_is_not_verified(tmp_path):
    path = tmp_path / 'bad.magnet'
    path.write_text('magnet:?xt=urn:btih:invalid')
    assert TorrentProvider('Test')._verify_magnet(str(path)) is False


def test_invalid_cache_template_does_not_write_download(tmp_path, app_config, requests_mock):
    app_config('TORRENT_DIR', str(tmp_path))
    provider = TorrentProvider('Test')
    provider.bt_cache_urls = ['https://cache.test/{unsupported}']
    result = SimpleNamespace(provider=provider, name='Example', url='magnet:?xt=urn:btih:' + 'a' * 40)
    assert provider.download_result(result) is False
    assert not list(tmp_path.iterdir())
    assert not requests_mock.called


@pytest.mark.parametrize('public,trackers,expected', [
    (False, ['https://tracker.test'], ''), (True, [], ''),
    (True, [' ', ' https://tracker.test '], '&tr=https://tracker.test'),
])
def test_custom_trackers_respect_private_provider_and_trim_empty_entries(app_config, public, trackers, expected):
    app_config('TRACKERS_LIST', trackers)
    provider = TorrentProvider('Test')
    provider.public = public
    assert provider._custom_trackers == expected


def test_rss_debug_dump_preserves_bytes(tmp_path, app_config):
    app_config('SYS_ENCODING', 'UTF-8')
    app_config('CACHE_DIR', str(tmp_path))
    assert TorrentRssProvider.dump_html(b'<html>maintenance</html>') is True
    assert (tmp_path / 'custom_torrent.html').read_bytes() == b'<html>maintenance</html>'


def test_rss_debug_dump_cannot_write_missing_directory(tmp_path, app_config):
    app_config('CACHE_DIR', str(tmp_path / 'missing'))
    assert TorrentRssProvider.dump_html(b'error') is False
    assert not list(tmp_path.iterdir())


def test_unknown_human_time_unit_stays_unknown():
    assert GenericProvider.parse_pubdate('3 unicorns ago', human_time=True) is None


@pytest.mark.parametrize('bad', [
    release('Date: 2020-01-02 03:04 UTC', title=''),
    release('Date: 2020-01-02 03:04 UTC').replace('class="stats"', 'class="missing"'),
    release('Date: 2020-01-02 03:04 UTC').replace('S: 5', 'S: 4'),
])
def test_tokyotoshokan_bad_or_underseeded_row_preserves_next_release(bad):
    provider = TokyoToshokanProvider()
    provider.minseed = 5
    html = '<table class="listing">' + bad + release('Date: 2020-01-02 03:04 UTC', title='Valid') + '</table>'
    results = provider.parse(html, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == 'Valid'
    assert results[0]['pubdate'].isoformat() == '2020-01-02T03:04:00+00:00'
