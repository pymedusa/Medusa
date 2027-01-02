# coding=utf-8
"""Regression tests for Speed.cd search responses."""
from __future__ import unicode_literals

from unittest.mock import Mock

from medusa.providers.torrent.html.speedcd import SpeedCDProvider

import pytest


RESULTS = (
    '<table><tr><th>Header</th></tr><tr>'
    '<td></td>'
    '<td><a href="/t/123">Example.Show.S01E01.720p</a>'
    '<span class="elapsedDate" title="Saturday, December 12, 2026 at 12:00pm"></span></td>'
    '<td></td><td><a href="/download/123">Download</a></td><td></td>'
    '<td>1.00GB</td><td></td><td>5</td><td>1</td></tr></table>'
)


def make_response(content):
    """Create a response with the given decoded JSON."""
    response = Mock(text='response')
    response.json.return_value = content
    return response


@pytest.fixture
def provider():
    """Use the real parser with an isolated HTTP session and no live account."""
    instance = SpeedCDProvider()
    instance.login = Mock(return_value=True)
    instance.session = Mock()
    instance.minseed = 0
    return instance


@pytest.mark.parametrize('content', [
    {},
    {'error': 'message'},
    {'Fs': None},
    {'Fs': []},
    {'Fs': [[0, [0]]]},
    [],
    None,
])
def test_search_skips_response_without_results(provider, content):
    good = make_response({'Fs': [[0, [0, [0, RESULTS]]]]})
    provider.session.post.side_effect = [make_response(content), good]

    results = provider.search({'Episode': ['Example Show S01E01', 'Example Show 1x01']})

    assert provider.session.post.call_count == 2
    assert [result['title'] for result in results] == ['Example.Show.S01E01.720p']
    assert results[0]['link'] == 'https://speed.cd/download/123'
