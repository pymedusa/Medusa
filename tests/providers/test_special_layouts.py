# coding=utf-8
"""Regression cases for grouped, whitespace-sensitive, and bilingual HTML."""
from importlib import import_module

import pytest


TITLE = 'Example.S01E02.1080p-GROUP'
DATE = '2026-12-02 12:00:00'
URL = 'https://example.test/download/42'


def provider_for(name):
    return type(import_module('medusa.providers.torrent.html.' + name).provider)()


@pytest.mark.parametrize('name', ['avistaz', 'cinemaz'])
@pytest.mark.parametrize('whitespace', ['', '\n'])
def test_avistaz_family_ignores_markup_whitespace_and_filters_seeds(name, whitespace):
    provider = provider_for(name)
    provider.minseed = 5
    rows = []
    for seed in [4, 5]:
        cells = ['<a class="torrent-filename">' + TITLE + '</a>',
                 '<a class="torrent-download-icon" href="' + URL + '">DL</a>', '',
                 '<span title="' + DATE + '">date</span>', '', '1 KB', str(seed), '2']
        rows.append('<tr>' + whitespace + whitespace.join('<td>' + cell + '</td>' for cell in cells) + whitespace + '</tr>')
    html = '<table><tr><th>Name</th></tr>' + ''.join(rows) + '</table>'
    assert provider.parse(html, 'Episode') == [{
        'title': TITLE, 'link': URL, 'size': 1024, 'seeders': 5, 'leechers': 2,
        'pubdate': provider.parse_pubdate(DATE),
    }]


@pytest.mark.parametrize('separator', ['/', '\\'])
def test_hebits_extracts_english_title_and_skips_bad_rows(separator):
    provider = provider_for('hebits')
    provider.minseed = 5
    row = ('<div class="line"><div class="bTitle"><a href="details.php?id=42"><b>'
           'עברית ' + separator + ' ' + TITLE + '</b></a><a href="download.php?id=42">DL</a></div>'
           '<div class="bUping">{seed}</div><div class="bDowning">2</div><div class="bSize">Size:1KB</div>'
           '<div class="bHow"><span>user</span><span>date</span>' + DATE + '</div></div>')
    html = '<div class="browse"><div class="line">broken</div>' + row.format(seed=4) + row.format(seed=5) + '</div>'
    results = provider.parse(html, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['link'] == provider.url.rstrip('/') + '/download.php?id=42'
    assert (results[0]['size'], results[0]['seeders'], results[0]['leechers']) == (1024, 5, 2)
    assert results[0]['pubdate'].isoformat() == '2026-12-02T12:00:00+00:00'


@pytest.mark.parametrize('mode,has_next', [('RSS', False), ('Episode', True)])
def test_bjshare_grouped_release_and_pagination(mode, has_next):
    provider = provider_for('bjshare')
    provider.minseed = 5
    html = ('<a class="pager_next">Next</a><table id="torrent_table"><tr><td>Nome/Ano</td></tr>'
            '<tr class="group"><td><a href="torrents.php?id=42">Local [Example S01E02]</a></td></tr>'
            '<tr class="group_torrent"><td><a href="torrents.php?id=42">[Full HD / WEB-DL]</a>'
            '<a href="torrents.php?action=download&amp;id=42">DL</a></td><td></td><td>1 KB</td>'
            '<td></td><td>5</td><td>2</td></tr></table>')
    parsed = provider.parse(html, mode)
    assert parsed['has_next_page'] is has_next
    assert parsed['items'] == [{
        'title': 'Example S01E02 1080p WEB-DL',
        'link': provider.url.rstrip('/') + '/torrents.php?action=download&id=42',
        'size': 1024, 'seeders': 5, 'leechers': 2, 'pubdate': None,
    }]


@pytest.mark.parametrize('long_title', [False, True])
def test_hdspace_title_fallback_and_statistics(long_title):
    provider = provider_for('hdspace')
    cells = ['<td class="lista" align="left"><a>' + TITLE + '</a></td>',
             '<td class="lista" width="20" style="text-align: center;"><a href="download.php?id=42">DL</a></td>']
    cells += ['<td class="lista" align="center">other</td>'] * 3
    cells += ['<td class="lista" align="center">' + DATE + '</td>',
              '<td class="lista" align="center">' + ('<a title="Comments: ' + TITLE + '">1</a>' if long_title else '') + '</td>',
              '<td><span class="seedy"><a>5</a></span></td><td><span class="leechy"><a>2</a></span></td>',
              '<td class="lista222" width="100%">1 KB</td>']
    html = '<table><tr><th>Name</th></tr><tr>\n' + '\n'.join(cells) + '\n</tr></table>'
    result = provider.parse(html, 'Episode')
    assert len(result) == 1
    assert result[0]['title'] == TITLE
    assert result[0]['link'] == provider.url.rstrip('/') + '/download.php?id=42'
    assert (result[0]['size'], result[0]['seeders'], result[0]['leechers']) == (1024, 5, 2)
    assert result[0]['pubdate'].isoformat() == '2026-12-02T12:00:00+00:00'
