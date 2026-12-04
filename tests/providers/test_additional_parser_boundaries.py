# coding=utf-8
"""Malformed fields must not hide the following well-formed tracker result."""
from copy import deepcopy
from importlib import import_module

from bs4 import BeautifulSoup

import pytest

from tests.providers.test_html_contracts import TITLE, document
from tests.providers.test_json_contracts import CASES, make_adapter, payload


@pytest.mark.parametrize('name,field', [('privatehd', 'file_name'), ('theoldschool', 'name'), ('torrentday', 'name')])
def test_empty_release_name_does_not_hide_following_json_result(name, field):
    _, provider = make_adapter(name)
    bad = deepcopy(CASES[name][0])
    (bad['attributes'] if name == 'theoldschool' else bad)[field] = ''
    results = provider.parse(payload(name, [bad, deepcopy(CASES[name][0])]), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['link'] == CASES[name][3]


@pytest.mark.parametrize('name', ['bithdtv', 'nebulance', 'elitetracker'])
def test_freeleech_rejects_paid_release(name):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    body = document(name)
    assert len(provider.parse(body, 'Episode')) == 1
    provider.freeleech = True
    assert provider.parse(body, 'Episode') == []


def test_elitetracker_removes_tracker_prefix_from_search_result():
    from medusa.providers.torrent.html.elitetracker import EliteTrackerProvider

    body = document('elitetracker').replace(TITLE, 'French prefix ' + TITLE)
    results = EliteTrackerProvider().parse(body, 'Episode', keywords='Example S01E02')
    assert len(results) == 1
    assert results[0]['title'] == TITLE


def test_yggtorrent_invalid_torrent_id_does_not_hide_next_row():
    from medusa.providers.torrent.html.yggtorrent import YggtorrentProvider

    provider = YggtorrentProvider()
    provider.urls['download'] = 'https://example.test/download?id={0}'
    soup = BeautifulSoup(document('yggtorrent', seeds=(5, 5)), 'html.parser')
    soup.find_all('tr')[1].find('a')['href'] = 'https://example.test/login'
    results = provider.parse(str(soup), 'Episode')
    assert len(results) == 1
    assert results[0]['link'] == 'https://example.test/download?id=42'


def test_pretome_explicit_empty_search_message():
    from medusa.providers.torrent.html.pretome import PretomeProvider

    assert PretomeProvider().parse('<h2>No .torrents fit this filter criteria</h2>', 'Episode') == []


@pytest.mark.parametrize('status', [200, 503])
def test_hdtorrents_missing_download_table_does_not_crash(monkeypatch, requests_mock, status):
    from medusa.providers.torrent.html.hdtorrents import HDTorrentsProvider
    from requests_mock import ANY

    provider = HDTorrentsProvider()
    monkeypatch.setattr(provider, 'login', lambda: True)
    requests_mock.get(ANY, text='<html>maintenance</html>', status_code=status)
    assert provider.search({'Episode': ['Example S01E02']}) == []


def test_rarbg_empty_title_is_skipped_even_when_download_exists():
    from medusa.providers.torrent.json.rarbg import RarbgProvider

    assert RarbgProvider().parse({'torrent_results': [{'title': '', 'download': 'https://example.test/42'}]}, 'Episode') == []


@pytest.mark.parametrize('kind', ['newznab', 'torznab', 'anizb'])
def test_empty_feed_title_is_not_accepted_as_a_release(kind):
    from medusa.providers.nzb.anizb import Anizb
    from medusa.providers.nzb.newznab import NewznabProvider
    from medusa.providers.torrent.torznab.torznab import TorznabProvider
    from tests.providers.test_znab_contracts import feed

    provider = {'newznab': lambda: NewznabProvider('Example'),
                'torznab': lambda: TorznabProvider('Example'), 'anizb': Anizb}[kind]()
    assert provider.parse(feed(kind, title=''), 'Episode') == []
