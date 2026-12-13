# coding=utf-8
"""Regression tests for incomplete BinSearch responses."""

import logging
from datetime import datetime

from medusa.init.logconfig import standard_logger
from medusa.providers.nzb.binsearch import BinSearchProvider

import pytest


@pytest.fixture
def provider(caplog, monkeypatch):
    """Create an independent provider for each search."""
    # Legacy tests initialize logging with propagation disabled.
    logger = standard_logger('medusa.providers.nzb.binsearch')
    monkeypatch.setattr(logger, 'handlers', [caplog.handler])
    caplog.set_level(logging.WARNING, logger=logger.name)
    return BinSearchProvider()


@pytest.fixture(params=['RSS', 'Episode'])
def mode(request):
    """Exercise both daily and episode search layouts."""
    return request.param


@pytest.fixture
def result_table(mode):
    """Provide one downloadable result in the appropriate layout."""
    return """<table class="xMenuT">
        <tr>{extra_header}<th></th><th>Subject</th><th>{date_header}</th></tr>
        <tr>{extra_cell}<td><input type="checkbox" name="12345"></td>
        <td>[1/1] - "Example.Show.S01E02.720p.WEB-DL.nzb"
        collection size: 12.50&nbsp;MB, parts available: 1 / 1</td>
        <td>{date}</td></tr>
        </table>""".format(
        extra_header='' if mode == 'RSS' else '<th></th>',
        extra_cell='' if mode == 'RSS' else '<td>1</td>',
        date_header='Date' if mode == 'RSS' else 'Age',
        date='2023-10-15' if mode == 'RSS' else '1 day',
    )


@pytest.mark.parametrize('form', [
    '',
    '<form method="get" action="/index.php">',
    '<form method="post">',
    '<form method="post" action="">',
    '<form method="post" action="   ">',
])
def test_unusable_download_form(provider, mode, result_table, form, caplog):
    """Skip results without a usable download form and explain why."""
    assert provider.parse(form + result_table, mode) == []
    assert 'download form' in caplog.text


def test_error_page(provider, mode, caplog):
    """An upstream error page must not abort the search with a TypeError."""
    assert provider.parse('<html><body>Service temporarily unavailable</body></html>', mode) == []
    assert 'download form' in caplog.text


def test_valid_results(provider, mode, result_table):
    """Preserve titles, download URLs, sizes and publication dates."""
    results = provider.parse('<form method="post" action="/fcgi/nzb.fcgi?server=2">'
                             + result_table + '</form>', mode)

    assert len(results) == 1
    result = results[0]
    assert result['title'] == 'Example.Show.S01E02.720p.WEB-DL'
    assert result['link'] == 'https://www.binsearch.info/fcgi/nzb.fcgi?server=2|nzb_id=12345'
    assert result['size'] == 13107200
    assert isinstance(result['pubdate'], datetime)
    if mode == 'RSS':
        assert result['pubdate'].date().isoformat() == '2023-10-15'


@pytest.mark.parametrize('table', ['', '<table class="xMenuT"><tr><th>Subject</th></tr></table>'])
def test_no_results(provider, mode, table, caplog):
    """A valid form without result rows remains an ordinary empty search."""
    assert provider.parse('<form method="post" action="/fcgi/nzb.fcgi">' + table + '</form>', mode) == []
    assert 'download form' not in caplog.text


def test_search_continues_after_error_page(provider, mode, result_table, requests_mock):
    """Retain results from later requests after an unusable HTTP 200 response."""
    url = provider.urls['rss' if mode == 'RSS' else 'search']
    requests_mock.get(url, [
        {'text': '<html><body>Service temporarily unavailable</body></html>'},
        {'text': '<form method="post" action="/fcgi/nzb.fcgi">' + result_table + '</form>'},
    ])

    results = provider.search({mode: ['Example Show S01E02']})

    assert requests_mock.call_count == 2
    assert len(results) == 1
    assert results[0]['link'] == 'https://www.binsearch.info/fcgi/nzb.fcgi|nzb_id=12345'
