# coding=utf-8
"""Regression tests for HDTorrents search result parsing."""
from __future__ import unicode_literals

from unittest.mock import Mock

from medusa.providers.torrent.html.hdtorrents import HDTorrentsProvider

import pytest


HEADERS = '<tr>{0}</tr>'.format(''.join(
    '<td>{0}</td>'.format(label)
    for label in ('Filename', 'Dl', 'Added', 'Size', 'S', 'L')
))
RESULT = (
    '<tr><td><a href="details.php?id=123">Example.Show.S01E01.720p</a></td>'
    '<td><a href="download.php?id=123">Download</a></td>'
    '<td>01/12/2026 12:00:00</td><td>1 GiB</td><td>5</td><td>1</td></tr>'
)


@pytest.fixture
def provider():
    """Use the real parser with an isolated HTTP session and no live account."""
    instance = HDTorrentsProvider()
    instance.login = Mock(return_value=True)
    instance.session = Mock()
    instance.minseed = 0
    return instance


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
@pytest.mark.parametrize('opening', [
    '<TABLE class="mainblockcontenttt">',
    '<table class="mainblockcontenttt">',
    '<TaBlE id="results" CLASS="mainblockcontenttt">',
    "<table class = 'other mainblockcontenttt striped'>",
    '<table\nclass=mainblockcontenttt>',
])
def test_search_accepts_equivalent_table_markup(provider, opening, mode):
    provider.session.get.return_value = Mock(text=opening + HEADERS + RESULT * 2 + '</table>')

    results = provider.search({mode: ['Example Show S01E01']})

    assert len(results) == 2
    assert results[0]['title'] == 'Example.Show.S01E01.720p'
    assert results[0]['link'] == 'https://hd-torrents.org/download.php?id=123'
    assert results[0]['size'] == 1024 ** 3
    assert results[0]['seeders'] == 5
    assert results[0]['leechers'] == 1
    assert results[0]['pubdate'] is not None
    assert provider.session.get.call_args.kwargs['params']['search'] == (
        '' if mode == 'RSS' else 'Example Show S01E01'
    )


def test_search_extracts_table_after_malformed_prefix(provider):
    # An unclosed select makes html5lib discard the following table markup.
    provider.session.get.return_value = Mock(text=(
        '<html><body><select><option>Navigation'
        '<table class="mainblockcontenttt">' + HEADERS + RESULT * 2 + '</table>'
    ))

    assert len(provider.search({'RSS': ['']})) == 2


def test_search_returns_single_result(provider):
    provider.session.get.return_value = Mock(text=(
        '<TABLE class="mainblockcontenttt">' + HEADERS + RESULT + '</table>'
    ))

    results = provider.search({'RSS': ['']})

    assert len(results) == 1
    assert results[0]['title'] == 'Example.Show.S01E01.720p'


@pytest.mark.parametrize('rows', [
    '',
    HEADERS,
    '<tr><td class="lista">No torrents found</td></tr>',
    HEADERS + '<tr><td class="lista">No torrents found</td></tr>',
    HEADERS + '<tr></tr><tr><td class="lista">No torrents found</td></tr>',
    HEADERS + '<tr><td>Incomplete result</td></tr>',
])
def test_parse_empty_or_short_tables(provider, rows):
    assert provider.parse('<table class="mainblockcontenttt">' + rows + '</table>', 'RSS') == []


@pytest.mark.parametrize('data', [
    '<html><form action="login.php">Sign in</form></html>',
    '<table class="other">' + HEADERS + RESULT * 2 + '</table>',
    '<table class="mainblockcontenttt-other">' + HEADERS + RESULT * 2 + '</table>',
])
def test_search_ignores_pages_without_result_table(provider, data):
    provider.session.get.return_value = Mock(text=data)

    assert provider.search({'RSS': ['']}) == []


def test_parse_preserves_minimum_seed_filter(provider):
    provider.minseed = 6

    assert provider.parse(
        '<table class="mainblockcontenttt">' + HEADERS + RESULT * 2 + '</table>', 'Episode'
    ) == []
