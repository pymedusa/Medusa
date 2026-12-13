# coding=utf-8
"""Size parsing for custom torrent RSS feeds."""

import feedparser

from medusa.helper import common
from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider

from mock import Mock

import pytest


@pytest.fixture
def provider():
    """Create a custom RSS provider without contacting the tracker."""
    return TorrentRssProvider('Size test', 'https://example.com/rss')


@pytest.mark.parametrize('size, expected', [
    ('1.62 GB', 1739461754),  # Reported in #7832.
    ('44.59 GB', 47878147932),  # Reported in #8858.
    ('1 B', 1),
    ('1.5 KB', 1536),
    ('1.5 MB', 1572864),
    ('1 TB', 1099511627776),
    ('1 PB', 1125899906842624),
    ('1.5GB', 1610612736),
    ('  1.5   gb  ', 1610612736),
    ('1.5\tMB', 1572864),
    ('0 GB', 0),
    ('0', 0),
    ('1024', 1024),
    ('9007199254740993', 9007199254740993),
    ('-1', -1),
])
def test_rss_size_in_bytes(provider, monkeypatch, size, expected):
    """Parse real RSS entries without logging integer-conversion errors."""
    log_error = Mock()
    monkeypatch.setattr(common.log, 'exception', log_error)
    feed = feedparser.parse(
        '<rss version="2.0"><channel><title>Example</title><item>'
        '<title>Better.Call.Saul.S05E04.720p.WEB.H264-XLF</title>'
        '<size>{0}</size></item></channel></rss>'.format(size)
    )

    assert provider._get_size(feed.entries[0]) == expected
    log_error.assert_not_called()


@pytest.mark.parametrize('item, expected', [
    ({'size': 1024}, 1024),
    ({'size': 0}, 0),
    ({'size': -1}, -1),
    ({}, -1),
    ({'size': None}, -1),
    ({'size': ''}, -1),
    ({'size': 'unknown'}, -1),
    ({'size': '1.62 XB'}, -1),
    ({'size': '-1 GB'}, -1),
    ({'size': '1 GB garbage'}, -1),
    ({'size': 'garbage 1 GB'}, -1),
    ({'size': 'NaN GB'}, -1),
    ({'size': 'inf GB'}, -1),
    ({'size': '1..5 GB'}, -1),
    ({'size': '9' * 400 + ' GB'}, -1),
])
def test_rss_size_missing_or_invalid(provider, item, expected):
    """Keep byte values and the unknown-size sentinel for malformed data."""
    assert provider._get_size(item) == expected
