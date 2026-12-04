# coding=utf-8
"""API failures, token refresh and alias searches using real HTTP request handling."""
from datetime import datetime, timedelta
from types import SimpleNamespace

from medusa.providers.torrent.json.rarbg import RarbgProvider
from medusa.providers.torrent.json.xthor import XthorProvider

import pytest


RARBG_ROW = {'title': 'Example.S01E02', 'download': 'magnet:?xt=urn:btih:' + 'a' * 40,
             'seeders': 5, 'leechers': 2, 'size': 1024, 'pubdate': '2026-12-02 12:00:00 +0000'}
XTHOR_ROW = {'name': 'Example.S01E02', 'download_link': 'https://example.test/download/42',
             'seeders': 5, 'leechers': 2, 'size': 1024}


@pytest.fixture
def rarbg(monkeypatch):
    provider = RarbgProvider()
    provider.token, provider.token_expires = 'valid-token', datetime.now() + timedelta(minutes=5)
    monkeypatch.setattr('medusa.providers.torrent.json.rarbg.time.sleep', lambda _: None)
    return provider


@pytest.fixture
def xthor(monkeypatch):
    provider = XthorProvider()
    provider.passkey = 'test-key'
    monkeypatch.setattr('medusa.providers.torrent.json.xthor.sleep', lambda _: None)
    return provider


@pytest.mark.parametrize('code', [4, 5, 8, 10, 12, 14, 20, 99])
def test_rarbg_api_errors_allow_next_alias_to_find_release(rarbg, requests_mock, code):
    endpoint = requests_mock.get(rarbg.urls['api'], [
        {'json': {'error': 'API error', 'error_code': code}}, {'json': {'torrent_results': [RARBG_ROW]}},
    ])
    results = rarbg.search({'Episode': ['Example', 'Alias']})
    assert len(results) == 1
    assert results[0]['title'] == 'Example.S01E02'
    assert results[0]['size'] == 1024
    assert [r.qs['search_string'][0] for r in endpoint.request_history] == ['example', 'alias']


@pytest.mark.parametrize('body,status', [('', 200), ('not json', 200), ('[]', 200), ('null', 200), ('error', 503)])
def test_rarbg_bad_search_response_does_not_escape_search(rarbg, requests_mock, body, status):
    endpoint = requests_mock.get(rarbg.urls['api'], text=body, status_code=status)
    assert rarbg.search({'RSS': ['']}) == []
    assert endpoint.call_count == 1


@pytest.mark.parametrize('body,status', [('[]', 200), ('null', 200), ('{"token":""}', 200), ('error', 503)])
def test_rarbg_invalid_login_stops_search(body, status, requests_mock):
    provider = RarbgProvider()
    endpoint = requests_mock.get(provider.urls['api'], text=body, status_code=status)
    assert provider.search({'RSS': ['']}) == []
    assert endpoint.call_count == 1
    assert not provider.token


def test_rarbg_refresh_between_queries_sends_new_token(rarbg, requests_mock, monkeypatch):
    now = datetime(2026, 12, 2, 12)
    times = iter([now, now + timedelta(minutes=6), now + timedelta(minutes=6)])

    class Clock(datetime):
        @classmethod
        def now(cls):
            return next(times)

    monkeypatch.setattr('medusa.providers.torrent.json.rarbg.datetime', SimpleNamespace(datetime=Clock, timedelta=timedelta))
    rarbg.token_expires = now + timedelta(minutes=5)
    endpoint = requests_mock.get(rarbg.urls['api'], [
        {'json': {'token': 'refreshed-token'}}, {'json': {'torrent_results': [RARBG_ROW]}},
    ])
    results = rarbg.search({'RSS': ['']})
    assert len(results) == 1
    assert endpoint.request_history[0].qs['get_token'] == ['get_token']
    assert endpoint.last_request.qs['token'] == ['refreshed-token']


def test_rarbg_rss_does_not_reuse_search_sort_or_mode(rarbg, requests_mock):
    rarbg.ranked, rarbg.sorting = True, 'seeders'
    endpoint = requests_mock.get(rarbg.urls['api'], json={'torrent_results': [RARBG_ROW]})
    results = rarbg.search({'Episode': ['Example'], 'RSS': ['']})
    assert len(results) == 2
    first, rss = endpoint.request_history
    assert first.qs['mode'] == ['search']
    assert first.qs['sort'] == ['seeders']
    assert rss.qs['mode'] == ['list']
    assert rss.qs['sort'] == ['last']
    assert rss.qs['ranked'] == ['1']


@pytest.mark.parametrize('code,expected_calls', [(1, 1), (2, 2), (99, 1)])
def test_xthor_only_no_results_error_continues_alias_search(xthor, code, expected_calls, requests_mock):
    endpoint = requests_mock.get(xthor.urls['search'], [
        {'json': {'error': {'code': code, 'descr': 'API error'}}},
        {'json': {'user': {'can_leech': True}, 'torrents': [XTHOR_ROW]}},
    ])
    results = xthor.search({'Episode': ['Example', 'Alias']})
    assert endpoint.call_count == expected_calls
    assert [r['title'] for r in results] == (['Example.S01E02'] if code == 2 else [])


@pytest.mark.parametrize('user', [{}, {'can_leech': False}])
def test_xthor_account_download_restriction_stops_search(xthor, user, requests_mock):
    endpoint = requests_mock.get(xthor.urls['search'], json={'user': user, 'torrents': [XTHOR_ROW]})
    assert xthor.search({'Episode': ['Example', 'Alias']}) == []
    assert endpoint.call_count == 1


def test_xthor_freeleech_and_rss_query_isolation(xthor, requests_mock):
    xthor.freeleech = True
    endpoint = requests_mock.get(xthor.urls['search'], json={'user': {'can_leech': True}, 'torrents': [XTHOR_ROW]})
    assert len(xthor.search({'Episode': ['Example'], 'RSS': ['']})) == 2
    first, rss = endpoint.request_history
    assert first.qs['search'] == ['example']
    assert rss.qs == {'passkey': ['test-key'], 'freeleech': ['1']}


@pytest.mark.parametrize('body,status', [('[]', 200), ('null', 200), ('error', 503)])
def test_xthor_bad_response_is_not_a_result(xthor, requests_mock, body, status):
    endpoint = requests_mock.get(xthor.urls['search'], text=body, status_code=status)
    assert xthor.search({'RSS': ['']}) == []
    assert endpoint.call_count == 1


def test_xthor_bad_counts_do_not_hide_next_release(xthor):
    bad = dict(XTHOR_ROW, seeders='invalid')
    results = xthor.parse({'torrents': [bad, XTHOR_ROW]}, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == 'Example.S01E02'
    assert results[0]['seeders'] == 5
