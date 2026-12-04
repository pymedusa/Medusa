# coding=utf-8
"""Public tracker markup: trust filters, malformed rows and incomplete proxy pages."""
from importlib import import_module

import pytest

from requests_mock import ANY


TITLE = 'Example.S01E02.720p-GROUP'
HASH = 'a' * 40
MAGNET = 'magnet:?xt=urn:btih:' + HASH


def provider_for(name):
    return type(import_module('medusa.providers.torrent.html.' + name).provider)()


def torrent_row(name, title=TITLE, seeds='5', trusted=True, url=None):
    if name == 'thepiratebay':
        return ('<tr><td><div class="detName">' + title + '</div><a title="Download this torrent using magnet" href="'
                + (MAGNET if url is None else url) + '">DL</a>' + ('<img alt="Trusted"/>' if trusted else '')
                + '<span class="detDesc">Uploaded today, Size 1 KiB, ULed by user</span></td><td>' + seeds + '</td><td>2</td></tr>')
    if name == 'limetorrents':
        return ('<tr><td>' + ('<img title="Verified torrent"/>' if trusted else '')
                + '<a href="' + ('https://example.test/' + HASH if url is None else url) + '">DL</a>'
                + '<a href="/' + title + '-torrent-42.html">' + title + '</a></td><td>1 hour</td>'
                '<td>1 KB</td><td>' + seeds + '</td><td>2</td></tr>')
    return ('<tr><td></td><td><a>' + title + '</a></td><td><a title="Magnet link" href="'
            + (MAGNET if url is None else url) + '">DL</a></td><td>1 KB</td><td>1 hour</td>'
            '<td><div title="Seeders: ' + seeds + ' | Leechers: 2"></div></td></tr>')


def page(name, rows):
    if name == 'thepiratebay':
        return '<table id="searchResult"><tr><th>Name</th><th>SE</th><th>LE</th></tr>' + rows + '</table>'
    if name == 'limetorrents':
        return '<table class="table2"><tr><th>Torrent Name</th><th>Age</th><th>Size</th><th>Seed</th><th>Leech</th></tr>' + rows + '</table>'
    return '<div class="panel-body"></div><div class="panel-body"><table><tr><th>Name</th></tr>' + rows + '</table></div>'


@pytest.mark.parametrize('name', ['thepiratebay', 'limetorrents', 'zooqle'])
def test_public_html_skips_bad_rows_and_keeps_valid_release(name):
    provider = provider_for(name)
    provider.minseed = 5
    rows = '<tr><td>truncated</td></tr>' + torrent_row(name, title='') + torrent_row(name, seeds='4') + torrent_row(name)
    results = provider.parse(page(name, rows), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['size'] == 1024
    assert (results[0]['seeders'], results[0]['leechers']) == (5, 2)
    assert results[0]['link'].startswith(MAGNET)


@pytest.mark.parametrize('name', ['thepiratebay', 'limetorrents'])
@pytest.mark.parametrize('confirmed', [False, True])
def test_trust_filter_keeps_unverified_results_only_when_disabled(name, confirmed, requests_mock):
    provider = provider_for(name)
    provider.confirmed = confirmed
    body = page(name, torrent_row(name, trusted=False) + torrent_row(name, title='Trusted.S01E02'))
    requests_mock.get(ANY, text=body)
    results = provider.search({'Episode': ['Example']})
    assert [r['title'] for r in results] == (['Trusted.S01E02'] if confirmed else [TITLE, 'Trusted.S01E02'])


@pytest.mark.parametrize('name', ['thepiratebay', 'limetorrents'])
def test_invalid_proxy_download_link_does_not_hide_following_valid_release(name):
    provider = provider_for(name)
    body = page(name, torrent_row(name, url='https://example.test/login') + torrent_row(name))
    results = provider.parse(body, 'Episode')
    assert len(results) == 1
    assert results[0]['link'].startswith(MAGNET)


def test_piratebay_unknown_seed_count_does_not_satisfy_minimum():
    provider = provider_for('thepiratebay')
    provider.minseed = 1
    results = provider.parse(page('thepiratebay', torrent_row('thepiratebay', seeds='unavailable') + torrent_row('thepiratebay')), 'Episode')
    assert len(results) == 1
    assert results[0]['seeders'] == 5


@pytest.mark.parametrize('name,body', [('limetorrents', '<table class="table2"></table>'),
                                       ('zooqle', '<div class="panel-body">Maintenance</div>'),
                                       ('thepiratebay', '<table id="searchResult"><tr><th>Name</th></tr></table>')])
def test_partial_proxy_layout_is_not_a_search_result(name, body):
    assert provider_for(name).parse(body, 'Episode') == []


@pytest.mark.parametrize('name', ['thepiratebay', 'limetorrents', 'zooqle', 'btdb', 'tokyotoshokan', 'shanaproject'])
@pytest.mark.parametrize('body,status', [('', 200), ('<html>Maintenance</html>', 200), ('unavailable', 503)])
def test_public_search_rejects_empty_error_and_maintenance_pages(name, body, status, requests_mock):
    provider = provider_for(name)
    requests_mock.get(ANY, text=body, status_code=status)
    assert provider.search({'Episode': ['Example']}) == []
    assert requests_mock.called
