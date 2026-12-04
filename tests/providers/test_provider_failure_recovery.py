# coding=utf-8
"""Credential and transport failures must not be reported as successful searches."""
from importlib import import_module

from medusa.providers.torrent.json.animebytes import AnimeBytes
from medusa.providers.torrent.json.torrentday import TorrentDayProvider
from medusa.providers.torrent.json.xthor import XthorProvider
from medusa.providers.torrent.rss.nyaa import NyaaProvider

import pytest

from requests_mock import ANY

from tests.providers.test_animebytes_contracts import response


@pytest.mark.parametrize('name', ['hdspace', 'pretome'])
@pytest.mark.parametrize('valid', [True, False])
def test_required_credentials_are_checked(name, valid):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    provider.username = 'user'
    provider.password = 'secret' if valid else ''
    provider.pin = '1234'
    assert provider._check_auth() is valid
    if not valid:
        assert provider.find_search_results(None, [object()], 'eponly') == {}


def test_xthor_calls_authentication_check_before_search(monkeypatch, requests_mock):
    provider = XthorProvider()
    checked = []

    def denied():
        checked.append(True)
        return False

    monkeypatch.setattr(provider, '_check_auth', denied)
    assert provider.search({'Episode': ['Example']}) == []
    assert checked == [True]
    assert not requests_mock.called


def test_torrentday_failed_login_prevents_search(monkeypatch, requests_mock):
    provider = TorrentDayProvider()
    monkeypatch.setattr(provider, 'login', lambda: False)
    assert provider.search({'Episode': ['Example']}) == []
    assert not requests_mock.called


def test_torrentday_rejects_excessively_large_json_integer(monkeypatch, requests_mock):
    provider = TorrentDayProvider()
    monkeypatch.setattr(provider, 'login', lambda: True)
    requests_mock.get(ANY, text='[{"t":' + '9' * 5000 + '}]')
    assert provider.search({'Episode': ['Example']}) == []


def test_nyaa_feed_failure_is_not_a_result(monkeypatch):
    provider = NyaaProvider()
    monkeypatch.setattr(provider.cache, 'get_rss_feed', lambda *args, **kwargs: None)
    assert provider.search({'RSS': ['']}) == []


@pytest.mark.parametrize('groups', [None, []])
def test_animebytes_empty_groups_have_no_results(groups):
    assert AnimeBytes().parse({'Groups': groups}, 'Episode') == []


def test_animebytes_episode_search_rejects_old_unseeded_release():
    provider = AnimeBytes()
    provider.minseed = 1
    assert provider.parse(response(seeders=0, age=2), 'Episode') == []


def test_animebytes_unrecognized_edition_is_not_invented_as_episode():
    assert AnimeBytes().parse(response(edition='Unrecognized'), 'Episode') == []


def test_yggtorrent_connection_failure_during_login_is_false(requests_mock):
    from medusa.providers.torrent.html.yggtorrent import YggtorrentProvider
    from requests.exceptions import ConnectionError

    provider = YggtorrentProvider()
    provider.urls = {'auth': 'https://example.test/account', 'login': 'https://example.test/login'}
    requests_mock.get(provider.urls['login'], text='Login form')
    requests_mock.post(provider.urls['login'], exc=ConnectionError('unavailable'))
    assert provider.login() is False
