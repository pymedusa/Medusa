# coding=utf-8
"""Search boundaries for incomplete metadata, public feeds and failed verification."""
from datetime import date
from types import SimpleNamespace

from bs4 import BeautifulSoup

from medusa.providers.generic_provider import GenericProvider
from medusa.providers.nzb.binsearch import BinSearchProvider
from medusa.providers.nzb.newznab import NewznabProvider
from medusa.providers.torrent.torrent_provider import TorrentProvider
from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest

from tests.providers.test_public_html_contracts import page, torrent_row
from tests.providers.test_znab_contracts import feed


@pytest.mark.parametrize('kind', ['missing-column', 'empty-cell', 'missing-counts'])
@pytest.mark.parametrize('minimum', [0, 1])
def test_zooqle_unknown_swarm_cannot_satisfy_minimum(kind, minimum):
    from medusa.providers.torrent.html.zooqle import ZooqleProvider

    provider = ZooqleProvider()
    provider.minseed = minimum
    row = BeautifulSoup(torrent_row('zooqle'), 'html.parser')
    cell = row.find_all('td')[5]
    if kind == 'missing-column':
        cell.decompose()
    elif kind == 'empty-cell':
        cell.clear()
    else:
        del cell.div['title']
    results = provider.parse(page('zooqle', str(row)), 'Episode')
    assert len(results) == (0 if minimum else 1)
    if results:
        assert results[0]['seeders'] == results[0]['leechers'] == 0


def test_unknown_search_mode_cannot_start_provider_requests(requests_mock):
    provider = GenericProvider('Example')
    assert provider.find_search_results(None, [object()], 'unknown') == {}
    assert not requests_mock.called


def test_incomplete_relative_date_does_not_invent_a_timestamp():
    assert GenericProvider.parse_pubdate('today at unknown') is None


def test_unknown_scene_season_only_uses_global_names():
    calls = []

    def names(**kwargs):
        calls.append(kwargs)
        return {'Example'}

    series = SimpleNamespace(use_templates=False, air_by_date=True, sports=False, anime=False, get_all_possible_names=names)
    episode = SimpleNamespace(series=series, scene_season=None, airdate=date(2026, 12, 4))
    assert GenericProvider('Example')._get_episode_search_strings(episode) == [{'Episode': ['Example 2026 12 04']}]
    assert calls == [{}]


def test_anime_query_without_suffix_has_no_trailing_separator(monkeypatch):
    monkeypatch.setattr('medusa.providers.generic_provider.scene_exceptions.get_season_scene_exceptions', lambda *args: [])
    provider = GenericProvider('Example')
    episode = SimpleNamespace(series=SimpleNamespace(is_scene=False), scene_season=1, absolute_number=3)
    query = {'Episode': []}
    provider._create_anime_search_string('Example', episode, query)
    assert query == {'Episode': ['Example 03']}


@pytest.mark.parametrize('url_field', ['url', 'link'])
def test_torrent_download_url_fields_preserve_identity(url_field):
    provider = TorrentProvider('Example')
    result = provider.get_result(None, item={'title': 'Example S01E02', url_field: 'https://example.test/42'})
    assert result.url == result.identifier == 'https://example.test/42'


def test_invalid_magnet_identifier_preserves_original_value():
    result = SimpleNamespace(url='magnet:?xt=urn:btih:invalid')
    assert TorrentProvider._get_identifier(result) == result.url


def test_public_newznab_search_and_caps_do_not_send_api_key(requests_mock):
    provider = NewznabProvider('Public', url='https://example.test/', api_key='0')
    provider.needs_auth = False
    endpoint = requests_mock.get('https://example.test/api', text='<caps><categories><category id="7000" name="Other">'
                                 '<subcat id="7010" name="Books"/></category></categories></caps>')
    assert provider.get_capabilities().success is True
    assert 'apikey' not in endpoint.last_request.qs
    requests_mock.get('https://example.test/api', text=feed('newznab'))
    assert len(provider.search({'RSS': ['']})) == 1
    assert all('apikey' not in req.qs for req in requests_mock.request_history)


@pytest.mark.parametrize('xml', [
    '<item><title>Example</title><enclosure url=" "/><link>https://example.test/42</link></item>',
    '<item><title>Example</title><link> </link></item>',
])
def test_newznab_empty_enclosure_uses_only_nonempty_link(xml):
    xml = xml.replace('</item>', '<pubDate>Wed, 02 Dec 2026 12:00:00 +0000</pubDate></item>')
    results = NewznabProvider('Example').parse('<rss><channel>' + xml + '</channel></rss>', 'RSS')
    if 'https://' in xml:
        assert len(results) == 1
        assert results[0]['link'] == 'https://example.test/42'
    else:
        assert results == []


def test_torznab_rss_filters_underseeded_results():
    provider = TorznabProvider('Example')
    provider.minseed = 5
    assert provider.parse(feed('torznab', seeders='4'), 'RSS') == []


@pytest.mark.parametrize('factory', [TorrentProvider, BinSearchProvider])
def test_failed_non_http_download_does_not_write_file(factory, requests_mock, tmp_path, app_config):
    app_config('TORRENT_DIR', str(tmp_path))
    app_config('NZB_DIR', str(tmp_path))
    app_config('SYS_ENCODING', 'UTF-8')
    provider = factory('Example') if factory is TorrentProvider else factory()
    url = 'ftp://example.test/file'
    requests_mock.register_uri('GET' if factory is TorrentProvider else 'POST', url, status_code=503)
    result = SimpleNamespace(name='Example', provider=provider, url=url + ('|nzb_id=42' if factory is BinSearchProvider else ''))
    assert provider.download_result(result) is False
    assert not list(tmp_path.iterdir())


def test_failed_magnet_verification_does_not_report_download_success(monkeypatch, tmp_path, app_config):
    app_config('TORRENT_DIR', str(tmp_path))
    app_config('SAVE_MAGNET_FILE', True)
    provider = TorrentProvider('Example')
    provider.bt_cache_urls = []
    monkeypatch.setattr(provider, '_verify_magnet', lambda path: False)
    result = SimpleNamespace(provider=provider, name='Example', url='magnet:?xt=urn:btih:' + 'a' * 40)
    assert provider.download_result(result) is False


@pytest.mark.parametrize('name,status', [('hdbits', 0), ('hdbits', 1), ('norbits', 0), ('norbits', 1)])
def test_non_auth_api_status_is_not_a_credential_failure(name, status):
    from importlib import import_module

    provider = type(import_module('medusa.providers.torrent.json.' + name).provider)()
    assert provider._check_auth_from_data({'status': status, 'message': 'No results'}) is True


def test_elitetracker_pre_release_has_unknown_publication_date():
    from medusa.providers.torrent.html.elitetracker import EliteTrackerProvider
    from tests.providers.test_html_contracts import document

    result = EliteTrackerProvider().parse(document('elitetracker').replace('02/12/2026 12:00:00', 'PRE'), 'Episode')
    assert len(result) == 1
    assert result[0]['pubdate'] is None


def test_bjshare_unknown_row_class_is_not_a_release():
    from medusa.providers.torrent.html.bjshare import BJShareProvider

    body = ('<table id="torrent_table"><tr><td>Nome/Ano</td></tr>'
            '<tr class="advert"><td><a href="torrents.php?id=42">Advertisement</a>'
            '<a href="torrents.php?action=download&id=42">DL</a></td><td></td><td>1 KB</td>'
            '<td></td><td>5</td><td>2</td></tr></table>')
    assert BJShareProvider().parse(body, 'Episode')['items'] == []


@pytest.mark.parametrize('name', ['hdspace', 'hebits'])
def test_rss_underseeded_release_is_filtered(name):
    from importlib import import_module

    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    provider.minseed = 5
    if name == 'hebits':
        body = ('<div class="browse"><div class="line"><div class="bTitle"><a href="details.php?id=42">'
                '<b>עברית / Example</b></a><a href="download.php?id=42">DL</a></div>'
                '<div class="bUping">4</div><div class="bDowning">2</div></div></div>')
    else:
        cells = ['<td class="lista" align="left"><a>Example</a></td>',
                 '<td class="lista" width="20" style="text-align: center;"><a href="download.php?id=42">DL</a></td>']
        cells += ['<td class="lista" align="center">other</td>'] * 5
        cells += ['<td><span class="seedy"><a>4</a></span></td>', '<td><span class="leechy"><a>2</a></span></td>',
                  '<td class="lista222" width="100%">1 KB</td>']
        body = '<table><tr><th>Name</th></tr><tr>' + '\n'.join(cells) + '</tr></table>'
    assert provider.parse(body, 'RSS') == []
