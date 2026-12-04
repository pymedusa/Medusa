# coding=utf-8
"""Malformed private tracker rows and relative publication dates."""
from copy import deepcopy
from datetime import datetime
from importlib import import_module

from bs4 import BeautifulSoup

import pytest

from tests.providers.test_additional_search_contracts import DATE, TITLE, response


def provider_for(name):
    return type(import_module('medusa.providers.torrent.html.' + name).provider)()


@pytest.mark.parametrize('name', ['hdspace', 'avistaz', 'cinemaz'])
@pytest.mark.parametrize('damage', ['empty-title', 'missing-download', 'missing-date-cell', 'truncated'])
def test_bad_private_tracker_row_does_not_hide_following_good_row(name, damage):
    provider = provider_for(name)
    html = BeautifulSoup(response(name), 'html.parser')
    valid = html.find_all('tr')[1]
    bad = deepcopy(valid)
    if damage == 'empty-title':
        node = bad.find('td', align='left').a if name == 'hdspace' else bad.find(class_='torrent-filename')
        node.string = ''
    elif damage == 'missing-download':
        node = bad.find('td', width='20').a if name == 'hdspace' else bad.find(class_='torrent-download-icon')
        del node['href']
    elif damage == 'missing-date-cell':
        node = bad.find_all('td', class_='lista', align='center')[3] if name == 'hdspace' else bad.find('span', title=DATE)
        node.decompose()
    else:
        for cell in list(bad.find_all('td'))[1:]:
            cell.decompose()
    valid.insert_before(bad)
    results = provider.parse(str(html), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['size'] == 1024


@pytest.mark.parametrize('seeds,minimum,expected', [('4', 5, 0), ('5', 5, 1), ('invalid', 1, 0)])
def test_hdspace_seed_filter_does_not_invent_available_seeders(seeds, minimum, expected):
    provider = provider_for('hdspace')
    provider.minseed = minimum
    html = response('hdspace').replace('class="seedy"><a>5', 'class="seedy"><a>' + seeds)
    results = provider.parse(html, 'Episode')
    assert len(results) == expected
    if results:
        assert results[0]['seeders'] == 5


@pytest.mark.parametrize('label,day', [('Today', 3), ('Yesterday', 2), ('yesterday', 2)])
def test_hdspace_relative_date_is_case_insensitive(label, day, monkeypatch):
    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 3, 18, tzinfo=tz)

    monkeypatch.setattr('medusa.providers.generic_provider.datetime', FixedTime)
    html = response('hdspace').replace(DATE, '<b>' + label + '</b> at 12:34:56')
    results = provider_for('hdspace').parse(html, 'Episode')
    assert len(results) == 1
    assert results[0]['pubdate'].isoformat() == '2026-12-{0:02d}T12:34:56+00:00'.format(day)


@pytest.mark.parametrize('body', ['', '<html>Maintenance</html>', '<table><tr><th>Name</th></tr></table>'])
def test_hdspace_empty_table_is_not_a_result(body):
    assert provider_for('hdspace').parse(body, 'RSS') == []
