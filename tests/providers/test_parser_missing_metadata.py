# coding=utf-8
"""Incomplete tracker tables must fail safely without hiding unrelated releases."""
from importlib import import_module

from bs4 import BeautifulSoup

import pytest

from tests.providers.test_html_contracts import document
from tests.providers.test_public_html_contracts import page, torrent_row


@pytest.mark.parametrize('name', ['hdtorrents', 'nordicbits'])
def test_missing_required_header_is_an_empty_result(name):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    soup = BeautifulSoup(document(name), 'html.parser')
    for cell in soup.tr.find_all(['td', 'th']):
        if cell.get_text(strip=True) == 'Size':
            cell.clear()
    assert provider.parse(str(soup), 'Episode') == []


def test_piratebay_truncated_size_metadata_preserves_next_release():
    from medusa.providers.torrent.html.thepiratebay import ThePirateBayProvider

    good = torrent_row('thepiratebay')
    bad = BeautifulSoup(good, 'html.parser')
    bad.find(class_='detDesc').string = 'Size unavailable'
    results = ThePirateBayProvider().parse(page('thepiratebay', str(bad) + good), 'Episode')
    assert len(results) == 1
    assert results[0]['size'] == 1024


@pytest.mark.parametrize('title', ['No English title', 'עברית / '])
def test_hebits_missing_english_title_is_skipped(title):
    from medusa.providers.torrent.html.hebits import HeBitsProvider

    row = ('<div class="browse"><div class="line"><div class="bTitle"><a href="details.php?id=42"><b>'
           + title + '</b></a><a href="download.php?id=42">DL</a></div></div></div>')
    assert HeBitsProvider().parse(row, 'Episode') == []


def test_bjshare_empty_group_torrent_title_is_skipped():
    from medusa.providers.torrent.html.bjshare import BJShareProvider

    body = ('<table id="torrent_table"><tr><td>Nome/Ano</td></tr>'
            '<tr class="group_torrent"><td><a href="torrents.php?id=42"></a>'
            '<a href="torrents.php?action=download&id=42">DL</a></td></tr></table>')
    assert BJShareProvider().parse(body, 'Episode')['items'] == []


@pytest.mark.parametrize('value', [None, ''])
def test_pretome_unknown_size_stays_unknown(value):
    from medusa.providers.torrent.html.pretome import PretomeProvider

    assert PretomeProvider._norm_size(value) == value
