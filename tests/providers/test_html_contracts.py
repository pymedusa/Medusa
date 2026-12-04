# coding=utf-8
"""Small HTML responses that exercise real tracker parsers and filters."""

from datetime import datetime, timezone
from importlib import import_module

import pytest

from requests_mock import ANY


TITLE = 'Example.S01E02.1080p-GROUP'
DATE = '2026-12-02 12:00:00'
LINK = '<a href="/download.php?id=42">download</a>'
NAME = '<a href="details.php?id=42">' + TITLE + '</a>'
SPAN = '<span title="' + DATE + '">' + DATE + '</span>'
# table attributes, header labels, cells. {seed} is varied at the filtering boundary.
CASES = {
    'elitetracker': (
        'id="sortabletable"',
        ['Nom', 'Taille', 'S', 'L'],
        [
            '<div class="tooltip-content"><div>'
            + TITLE
            + '</div></div><a href="https://example.test/download/42"><img title="Télécharger le torrent!"/></a><div>02/12/2026 12:00:00</div>',
            '1 KB',
            '<span title="Seeders">{seed}</span>',
            '<span title="Leechers">2</span>',
        ],
    ),
    'archetorrent': (
        'class="ttable_headinner"',
        ['Nom', 'Taille', 'S', 'L'],
        [NAME + '<a></a><a onmouseover="Poster le: </b>02-12-2026"></a>', '1 KB', '{seed}', '2'],
    ),
    'yggtorrent': (
        'class="table-responsive results"',
        [],
        [
            '',
            '<a href="https://ygg.re/torrent/42-example">' + TITLE + '</a>',
            '',
            '',
            '<div class="hidden">1796212800</div>',
            '1 Ko',
            '',
            '{seed}',
            '2',
        ],
    ),
    'anidex': (
        '',
        ['Filename', 'Torrent', 'File size', 'Age', 'Seeders', 'Leechers'],
        ['<span title="' + TITLE + '"></span>', LINK, '1 KB', DATE, '{seed}', '2'],
    ),
    'alpharatio': (
        'id="torrent_table"',
        ['Name /Year', 'Size', 'Time', 'Seeders', 'Leechers'],
        [
            '<a dir="ltr">' + TITLE + '</a><a title="Download" href="/download.php?id=42">DL</a>',
            '1 KB',
            SPAN,
            '{seed}',
            '2',
        ],
    ),
    'torrentbytes': (
        'border="1"',
        ['Name', 'Size', 'Added', 'Seeders', 'Leechers'],
        [NAME + LINK, '1 KB', DATE, '{seed}', '2'],
    ),
    'torrenting': ('class="t1"', [], ['', NAME + '<div>1 hour ago</div>', '', LINK, '', '1 KB', '{seed}', '2']),
    'iptorrents': (
        'id="torrents"',
        [],
        ['', NAME + '<div>Uploader | 1 hour ago</div>', '', LINK, '', '1 KB', '', '{seed}', '2'],
    ),
    'bithdtv': (
        'width="800"',
        [],
        [LINK, '', '<a title="' + TITLE + '">name</a>', '', '', DATE, '1 KB', '', '{seed}', '2'],
    ),
    'scenetime': (
        '',
        ['Name', 'Size', 'Seeders', 'Leechers'],
        [NAME + '<span title="NEW!">NEW!</span>' + SPAN, '1KB', '{seed}', '2'],
    ),
    'nebulance': (
        'id="torrent_table"',
        [],
        [
            '<a data-src="' + TITLE + '">name</a><a title="Download Torrent" href="/download.php?id=42">DL</a>',
            '',
            '<div>1 KB</div>',
            SPAN,
            '',
            '{seed}',
            '2',
        ],
    ),
    'morethantv': (
        'class="torrent_table"',
        ['Name', 'Size', 'Other', 'Time', 'Seeders', 'Leechers'],
        [LINK + '<a class="overlay_torrent">' + TITLE + '</a>', '1 KiB', '', SPAN, '{seed}', '2'],
    ),
    'pretome': (
        'style="border: none; width: 100%;"',
        [],
        ['', '<a title="' + TITLE + '">name</a>', LINK, '', '', '1 hour ago', '', '1KB', '', '{seed}', '2'],
    ),
    'beyondhd': (
        '',
        ['Type', 'Name', 'DL', 'Size', 'Age', 'S', 'L'],
        ['', NAME, LINK, '<span>1 KiB</span>', '<span>1 hour ago</span>', '<span>{seed}</span>', '<span>2</span>'],
    ),
    'abnormal': ('class="table-rows"', ['Release', 'DL', 'Size', 'S', 'L'], [TITLE, LINK, '1 Ko', '{seed}', '2']),
    'tvroad': (
        'class="sortable"',
        ['Nom', 'DL', 'Taille', 'S', 'L'],
        [TITLE, '<a href="https://example.test/download/42">DL</a>', '1 Ko', '{seed}', '2'],
    ),
    'nordicbits': (
        'width="100%"',
        ['Name', 'Download', 'Added', 'Size', 'Seeders', 'Leechers'],
        [NAME, LINK, DATE, '1<br/>KB', '{seed}', '2'],
    ),
    'hdtorrents': (
        'class="mainblockcontenttt"',
        ['Filename', 'Dl', 'Added', 'Size', 'S', 'L'],
        [NAME, LINK, '02/12/2026 12:00:00', '1 KiB', '{seed}', '2'],
    ),
    'animetorrents': (
        '',
        ['Torrent name', 'Added', 'Size', 'S'],
        ['<a href="https://example.test/download/42">' + TITLE + '</a>', DATE, '1 KB', '{seed}/2/0'],
    ),
    'speedcd': (
        '',
        [],
        ['', NAME + '<span class="elapsedDate" title="' + DATE + '"></span>', '', LINK, '', '1KB', '', '{seed}', '2'],
    ),
    'gimmepeers': ('class="browsetable"', [], ['', NAME, LINK, '', '', '1 KB', DATE, '', '', '', '{seed}', '2']),
    'tvchaosuk': (
        'class="table"',
        ['Name', 'Size', 'Created at', 'S', 'L'],
        [
            '<a class="view-torrent">'
            + TITLE
            + '</a><a href="https://example.test/download/42"><button>DL</button></a>',
            '1 KB',
            '1 hour ago',
            '{seed}',
            '2',
        ],
    ),
}
TH_HEADERS = {'archetorrent', 'abnormal', 'tvroad', 'animetorrents', 'tvchaosuk', 'beyondhd'}
HUMAN_DATES = {'torrenting', 'iptorrents', 'pretome', 'beyondhd', 'tvchaosuk'}


def document(name, seeds=(5,), malformed=False):
    attrs, labels, cells = CASES[name]
    tag = 'th' if name in TH_HEADERS else 'td'
    header = '<tr>' + ''.join('<' + tag + '>' + label + '</' + tag + '>' for label in labels or ['Name']) + '</tr>'
    row_attrs = {'nebulance': 'class="torrent"', 'pretome': 'class="browse"'}.get(name, '')
    rows = '<tr ' + row_attrs + '><td>truncated</td></tr>' if malformed else ''
    for seed in seeds:
        rows += '<tr ' + row_attrs + '>' + ''.join('<td>' + c.format(seed=seed) + '</td>' for c in cells) + '</tr>'
    if name == 'anidex':
        header = (
            '<thead><tr>'
            + ''.join('<th><span title="' + label + '"></span></th>' for label in labels)
            + '</tr></thead>'
        )
        rows = '<tbody>' + rows.replace('<td>' + DATE + '</td>', '<td title="' + DATE + '">date</td>') + '</tbody>'
    html = '<table ' + attrs + '>' + header + rows + '</table>'
    if name == 'scenetime':
        html = '<div id="torrenttable">' + html + '</div>'
    if name == 'beyondhd':
        html = '<div class="table-torrents">' + html + '</div>'
    return html


@pytest.fixture(params=CASES)
def adapter(request):
    name = request.param
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    if name == 'iptorrents':
        provider.urls['base_url'] = provider.url
    if name == 'yggtorrent':
        provider.urls['download'] = provider.url + '/engine/download_torrent?id={0}'
    return name, provider


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_parse_result_and_seed_boundary(adapter, mode):
    name, provider = adapter
    provider.minseed = 5
    results = provider.parse(document(name, seeds=(4, 5), malformed=True), mode)
    assert len(results) == 1
    item = results[0]
    assert item['title'] == TITLE
    assert item['size'] == 1024
    assert (item['seeders'], item['leechers']) == (5, 2)
    if name in {'tvroad', 'animetorrents', 'tvchaosuk', 'elitetracker'}:
        assert item['link'] == 'https://example.test/download/42'
    elif name == 'yggtorrent':
        assert item['link'] == provider.url + '/engine/download_torrent?id=42'
    elif name == 'scenetime':
        assert item['link'] == provider.url.rstrip('/') + '/download.php/42/' + TITLE + '.torrent'
    else:
        assert item['link'] == provider.url.rstrip('/') + '/download.php?id=42'
    if name in HUMAN_DATES:
        elapsed = (datetime.now(timezone.utc) - item['pubdate']).total_seconds()
        assert 3595 <= elapsed <= 3605
    elif name == 'archetorrent':
        assert item['pubdate'].isoformat() == '2026-12-02T00:00:00+00:00'
    elif name in {'abnormal', 'tvroad'}:
        assert item['pubdate'] is None
    else:
        assert item['pubdate'].isoformat() == '2026-12-02T12:00:00+00:00'


@pytest.mark.parametrize('body', ['<html>Please login</html>', ''])
def test_login_page_and_empty_response_are_not_results(adapter, body):
    _, provider = adapter
    assert provider.parse(body, 'RSS') == []


def test_single_result_page_is_valid(adapter):
    name, provider = adapter
    assert len(provider.parse(document(name), 'RSS')) == 1


def test_torrentbytes_freeleech_does_not_accept_paid_release():
    provider = type(import_module('medusa.providers.torrent.html.torrentbytes').provider)()
    provider.freeleech = True
    assert provider.parse(document('torrentbytes'), 'RSS') == []
    free = document('torrentbytes').replace(TITLE, TITLE + '<font color="green">[F&nbsp;L]</font>')
    results = provider.parse(free, 'RSS')
    assert len(results) == 1
    assert results[0]['title'] == TITLE


def test_morethantv_nuked_release_is_skipped():
    provider = type(import_module('medusa.providers.torrent.html.morethantv').provider)()
    html = document('morethantv').replace(TITLE, TITLE + '<img alt="Nuked"/>')
    assert provider.parse(html, 'Episode') == []


QUERY_FIELDS = {
    'alpharatio': 'searchstr',
    'torrenting': 'q',
    'iptorrents': 'q',
    'morethantv': 'searchtext',
    'nebulance': 'searchtext',
    'tvroad': 'recherche',
    'elitetracker': 'keywords',
    'yggtorrent': 'name',
    'anidex': 'q',
}


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_search_sends_query_and_parses_response(adapter, requests_mock, monkeypatch, mode):
    name, provider = adapter
    # Login is its own network workflow; keep this test at the search boundary.
    monkeypatch.setattr(provider, 'login', lambda: True)
    provider._token = 'test-csrf'
    body = document(name, seeds=(4, 5))
    provider.minseed = 5
    if name == 'hdtorrents':
        body = body.replace('<table ', '<TABLE ')
    if name == 'speedcd':
        endpoint = requests_mock.post(provider.urls['API'], json={'Fs': [[None, [None, [None, body]]]]})
    else:
        endpoint = requests_mock.get(ANY, text=body)
    query = 'Example S01E02' if mode == 'Episode' else ''
    results = provider.search({mode: [query]})
    expected_requests = len(provider.categories) if name == 'animetorrents' else 1
    assert endpoint.call_count == expected_requests
    assert len(results) == expected_requests
    assert all(item['title'] == TITLE and item['seeders'] == 5 for item in results)
    if mode == 'Episode':
        if name == 'speedcd':
            assert endpoint.last_request.text.endswith('/q/Example+S01E02'.replace('/', '%2F'))
        else:
            assert endpoint.last_request.qs[QUERY_FIELDS.get(name, 'search')] == ['example s01e02']


@pytest.mark.parametrize('name', [name for name in CASES if name != 'anidex'])
def test_failed_login_prevents_search_request(name, requests_mock, monkeypatch):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    monkeypatch.setattr(provider, 'login', lambda: False)
    assert provider.search({'Episode': ['Example']}) == []
    assert not requests_mock.called


@pytest.mark.parametrize('body,status', [('', 200), ('unavailable', 500)])
def test_failed_http_search_does_not_return_results(adapter, requests_mock, monkeypatch, body, status):
    _, provider = adapter
    monkeypatch.setattr(provider, 'login', lambda: True)
    provider._token = 'test-csrf'
    requests_mock.register_uri(ANY, ANY, text=body, status_code=status)
    assert provider.search({'Episode': ['Example']}) == []


def test_bad_swarm_statistics_do_not_hide_following_valid_release(adapter):
    name, provider = adapter
    provider.minseed = 1
    results = provider.parse(document(name, seeds=('invalid', 5)), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['seeders'] == 5


def test_empty_release_title_does_not_hide_following_valid_release(adapter):
    name, provider = adapter
    html = document(name, seeds=(5, 5)).replace(TITLE, '', 1)
    results = provider.parse(html, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE


def test_missing_download_targets_do_not_become_provider_homepage_results(adapter):
    from bs4 import BeautifulSoup

    name, provider = adapter
    html = BeautifulSoup(document(name, seeds=(5, 5)), 'html.parser')
    bad = html.find_all('tr')[1]
    for anchor in bad.find_all('a', href=True):
        del anchor['href']
    results = provider.parse(str(html), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['link'] != provider.url


@pytest.mark.parametrize('name,style', [('alpharatio', 'icon'), ('morethantv', 'icon'), ('morethantv', 'tooltip'), ('nordicbits', 'icon')])
def test_icon_and_tooltip_headers_preserve_column_meanings(name, style):
    from bs4 import BeautifulSoup

    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    html = BeautifulSoup(document(name), 'html.parser')
    for cell in html.tr.find_all(['td', 'th']):
        label = cell.get_text(strip=True)
        cell.clear()
        anchor = html.new_tag('a')
        if style == 'tooltip':
            anchor['title'] = label
        else:
            icon = html.new_tag('img', title=label)
            anchor.append(icon)
        cell.append(anchor)
    results = provider.parse(str(html), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert (results[0]['size'], results[0]['seeders'], results[0]['leechers']) == (1024, 5, 2)


def test_beyondhd_classic_theme_ignores_extra_header_column():
    from bs4 import BeautifulSoup

    provider = type(import_module('medusa.providers.torrent.html.beyondhd').provider)()
    html = BeautifulSoup(document('beyondhd'), 'html.parser')
    html.div['class'] = 'table-responsive'
    html.tr.find_all('th')[3].insert_before(html.new_tag('th'))
    results = provider.parse(str(html), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert (results[0]['size'], results[0]['seeders'], results[0]['leechers']) == (1024, 5, 2)


@pytest.mark.parametrize('name,body', [('nordicbits', '<h2>Nothing found!</h2>'),
                                       ('nebulance', '<table id="torrent_table"><tr><td>Name</td></tr></table>'),
                                       ('pretome', '<table style="border: none; width: 100%;"><tr><td>Name</td></tr></table>')])
def test_provider_empty_result_tables_are_valid_empty_searches(name, body):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    assert provider.parse(body, 'Episode') == []
