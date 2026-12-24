# coding=utf-8
"""ShanaProject provider parser tests."""
from __future__ import unicode_literals

import datetime

from medusa.providers.torrent.html.shanaproject import ShanaProjectProvider

import pytest


ROW = """
<div class="release_block" id="rel{id}">
 <div class="release_row_first">
  <div class="release_title"><div class="release_text_contents"><a href="/series/1/">Show</a></div></div>
  <div class="release_size">{size}</div>
  <div class="release_actions"><a class="release_download" href="/download/{id}/">Download</a></div>
 </div>
 <div class="rel_x release_details">
  <div class="release_original"><div class="release_original_text">{title}</div></div>
  <dl class="release_meta"><div><dt>Released</dt><dd>{released}</dd></div></dl>
 </div>
</div>
"""

HEAD = '<div class="release_block release_head"><div class="release_row_first"><div class="release_title">Title</div></div></div>'


def page(*rows):
    return '<html><body>{0}{1}</body></html>'.format(HEAD, ''.join(rows))


def row(id_, title, size='1.5GB', released='Dec. 23, 2026, 8:50 p.m.'):
    return ROW.format(id=id_, title=title, size=size, released=released)


@pytest.fixture
def provider():
    return ShanaProjectProvider()


def test_the_header_row_is_not_a_result(provider):
    assert provider.parse(page(), 'RSS') == []


def test_a_result_row(provider):
    items = provider.parse(page(row(358814, '[Erai-raws] Show - 12 [1080p].mkv')), 'RSS')

    assert len(items) == 1
    assert items[0]['title'] == '[Erai-raws] Show - 12 [1080p].mkv'
    assert items[0]['link'] == 'https://www.shanaproject.com/download/358814/'
    assert items[0]['pubdate'] == datetime.datetime(2026, 12, 23, 20, 50, tzinfo=datetime.timezone.utc)
    assert (items[0]['seeders'], items[0]['leechers']) == (1, 0)


@pytest.mark.parametrize('size, expected', [
    ('82.52GB', 88605175316),
    ('7.67GB', 8235599790),
    ('329.7 MiB', 345715507),
    ('31.2 GiB', 33500744908),
])
def test_sizes_with_and_without_binary_units(provider, size, expected):
    items = provider.parse(page(row(1, 'Show - 01.mkv', size=size)), 'RSS')

    assert items[0]['size'] == pytest.approx(expected, abs=2)


@pytest.mark.parametrize('released, expected', [
    ('Dec. 23, 2026, 8:50 p.m.', datetime.datetime(2026, 12, 23, 20, 50)),
    ('Jan. 2, 2026, 8 a.m.', datetime.datetime(2026, 1, 2, 8, 0)),
    ('Sept. 5, 2026, noon', datetime.datetime(2026, 9, 5, 12, 0)),
    ('May 3, 2026, midnight', datetime.datetime(2026, 5, 3, 0, 0)),
    ('March 3, 2026, 12:05 a.m.', datetime.datetime(2026, 3, 3, 0, 5)),
])
def test_release_dates_in_the_sites_format(provider, released, expected):
    items = provider.parse(page(row(1, 'Show - 01.mkv', released=released)), 'RSS')

    assert items[0]['pubdate'].replace(tzinfo=None) == expected


def test_a_row_without_a_download_link_is_skipped(provider):
    broken = row(2, 'Broken - 01.mkv').replace('class="release_download" href="/download/2/"', 'class="other"')

    items = provider.parse(page(row(1, 'Show - 01.mkv'), broken, row(3, 'Show - 03.mkv')), 'RSS')

    assert [item['title'] for item in items] == ['Show - 01.mkv', 'Show - 03.mkv']
