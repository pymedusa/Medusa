# coding=utf-8
"""TokyoToshokan publication dates must reflect the tracker metadata."""
from datetime import datetime, timezone

from medusa.providers.torrent.html.tokyotoshokan import TokyoToshokanProvider

import pytest


def release(metadata, title='Example - 01'):
    return ('<tr><td>Anime</td><td class="desc-top"><a href="https://example.test/1.torrent">'
            + title + '</a></td></tr><tr><td class="desc-bot">Submitter: user | Size: 1MB | '
            + metadata + '</td><td class="stats">S: 5 L: 2 C: 0 ID: 1</td></tr>')


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
@pytest.mark.parametrize('metadata,expected', [
    ('Date: 2017-11-16 15:47 UTC', datetime(2017, 11, 16, 15, 47, tzinfo=timezone.utc)),
    ('Date: 2017-11-15 12:04 UTC | Comment: updated 2026-12-04',
     datetime(2017, 11, 15, 12, 4, tzinfo=timezone.utc)),
    ('Date: 2024-02-29 00:00 UTC', datetime(2024, 2, 29, tzinfo=timezone.utc)),
    ('Date: <span>2019-02-15 19:14 UTC</span> | Comment: example',
     datetime(2019, 2, 15, 19, 14, tzinfo=timezone.utc)),
    ('Date: 2023-02-29 12:00 UTC', None),
    ('Date: 2019-02-15 25:14 UTC', None),
    ('Date: unavailable', None),
    ('Date: ', None),
    ('Date: 2019-02-15', None),
    ('Comment: Date: 2019-02-15 19:14 UTC', None),
    ('Comment: no publication date', None),
])
def test_dates_are_exact_and_bad_metadata_does_not_discard_results(mode, metadata, expected):
    provider = TokyoToshokanProvider()
    html = '<table class="listing">' + release(metadata) + release(
        'Date: 2020-01-02 03:04 UTC', title='Example - 02') + '</table>'
    results = provider.parse(html, mode)
    assert len(results) == 2
    assert results[0] == {
        'title': 'Example - 01', 'link': 'https://example.test/1.torrent',
        'size': 1048576, 'seeders': 5, 'leechers': 2, 'pubdate': expected,
    }
    assert results[1]['title'] == 'Example - 02'
    assert results[1]['pubdate'] == datetime(2020, 1, 2, 3, 4, tzinfo=timezone.utc)
