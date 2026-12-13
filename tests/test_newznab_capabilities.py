# coding=utf-8
"""Newznab capabilities use real parsing with isolated HTTP transport."""
from dogpile.cache import make_region

from medusa.providers.nzb import newznab

import pytest

import requests_mock


CAPS = """<?xml version="1.0" encoding="UTF-8"?>
<caps>
  <searching><tv-search available="yes" supportedParams="q,season,ep,tvdbid" /></searching>
  <categories>
    <category id="5000" name="TV"><subcat id="5040" name="HD" /><subcat id="5070" name="Anime" /></category>
    <category id="7000" name="Other"><subcat id="7030" name="Anime" /></category>
  </categories>
</caps>"""
CATEGORIES = [
    {'id': '5000', 'name': 'TV'}, {'id': '5040', 'name': 'HD'},
    {'id': '5070', 'name': 'Anime'}, {'id': '7030', 'name': 'Anime'},
]
PARAMS = ['q', 'season', 'ep', 'tvdbid']
URL = 'https://provider.example.invalid/'


@pytest.fixture
def transport(monkeypatch):
    region = make_region().configure('dogpile.cache.memory')
    monkeypatch.setattr(newznab, 'memory_cache', region, raising=False)
    with requests_mock.Mocker() as mocker:
        yield mocker


def provider(name='Fixture', url=URL, key='fixture-key'):
    return newznab.NewznabProvider(name, url, api_key=key)


def test_repeated_lookups_across_instances_share_capabilities(transport):
    transport.get(URL + 'api', text=CAPS)
    for name in ('First', 'Second', 'Third'):
        current = provider(name)
        result = current.get_capabilities()
        assert result._asdict() == {
            'success': True, 'categories': CATEGORIES, 'params': PARAMS,
            'message': 'Success getting categories and params for: ' + name,
        }
        assert current.cap_tv_search == PARAMS
        assert current.params is True
    assert transport.call_count == 1


def test_params_only_lookup_populates_full_capabilities(transport):
    transport.get(URL + 'api', text=CAPS)
    result = provider().get_capabilities(just_params=True)
    assert result._asdict() == {
        'success': True, 'categories': [], 'params': PARAMS,
        'message': 'Success getting params for: Fixture',
    }
    assert provider().get_capabilities().categories == CATEGORIES
    assert transport.call_count == 1


def test_api_category_requests_share_cache(transport):
    from types import SimpleNamespace

    from medusa.server.api.v2.providers import ProvidersHandler

    transport.get(URL + 'api', text=CAPS)
    handler = SimpleNamespace(_created=lambda data: data)
    data = {'name': 'Fixture', 'url': URL, 'apikey': 'fixture-key'}
    first = ProvidersHandler._get_categories(handler, 'newznab', data)
    second = ProvidersHandler._get_categories(handler, 'newznab', data)
    assert first == second == {'result': {
        'success': True, 'categories': CATEGORIES, 'params': PARAMS,
        'message': 'Success getting categories and params for: Fixture',
    }}
    assert transport.call_count == 1


@pytest.mark.parametrize('changed', ['url', 'key'])
def test_settings_changes_use_separate_entries(transport, changed):
    transport.get(requests_mock.ANY, text=CAPS)
    current = provider()
    assert current.get_capabilities().params == PARAMS
    if changed == 'url':
        current.url = URL + 'second/'
    else:
        current.api_key = 'replacement-key'
    transport.get(requests_mock.ANY, text=CAPS.replace('tvdbid', 'imdbid'))
    assert current.get_capabilities().params == ['q', 'season', 'ep', 'imdbid']
    assert provider().get_capabilities().params == PARAMS
    assert transport.call_count == 2


def test_cached_results_cannot_be_mutated_by_callers(transport):
    transport.get(URL + 'api', text=CAPS)
    current = provider()
    result = current.get_capabilities()
    result.categories[0]['name'] = 'Changed'
    result.params.clear()
    current.cap_tv_search.append('Changed')
    cached = provider().get_capabilities()
    assert cached.categories == CATEGORIES
    assert cached.params == PARAMS
    assert transport.call_count == 1


@pytest.mark.parametrize('body,status', [('', 200), ('<error code="100" />', 200), (CAPS, 503)])
def test_failed_responses_are_not_cached(transport, body, status):
    transport.get(URL + 'api', [{'text': body, 'status_code': status}, {'text': CAPS}])
    failed = provider().get_capabilities()
    assert failed.success is False
    assert failed.categories == []
    assert failed.params == []
    success = provider().get_capabilities()
    assert success.success is True
    assert success.categories == CATEGORIES
    assert success.params == PARAMS
    assert transport.call_count == 2


def test_missing_credentials_do_not_return_cached_success(transport):
    transport.get(URL + 'api', text=CAPS)
    current = provider()
    assert current.get_capabilities().success
    current.api_key = ''
    assert current.get_capabilities()._asdict() == {
        'success': False, 'categories': [], 'params': [],
        'message': 'Provider requires auth and your key is not set',
    }
    assert transport.call_count == 1


def test_public_provider_does_not_send_authentication(transport):
    transport.get(URL + 'api', text=CAPS)
    assert provider(key='0').get_capabilities().success
    assert provider(key='0').get_capabilities().success
    assert transport.last_request.qs == {'t': ['caps']}
    assert transport.call_count == 1


@pytest.mark.parametrize('searching', ['', '<searching><tv-search available="no" /></searching>'])
def test_successful_empty_parameters_are_cached_without_stale_state(transport, searching):
    transport.get(URL + 'api', text='<caps>' + searching + '<categories /></caps>')
    for _ in range(2):
        current = provider()
        current.cap_tv_search = ['stale']
        current.params = True
        assert current.get_capabilities()._asdict() == {
            'success': True, 'categories': [], 'params': [],
            'message': 'Success getting categories and params for: Fixture',
        }
        assert current.cap_tv_search == []
        assert current.params is False
    assert transport.call_count == 1


def test_capabilities_expire_after_one_day(transport, monkeypatch):
    from dogpile import lock as dogpile_lock
    from dogpile.cache import region as dogpile_region
    from mock.mock import Mock

    clock = Mock()
    clock.time.return_value = 1000
    monkeypatch.setattr(dogpile_region, 'time', clock)
    monkeypatch.setattr(dogpile_lock, 'time', clock)
    transport.get(URL + 'api', [{'text': CAPS}, {'text': CAPS.replace('tvdbid', 'imdbid')}])
    assert provider().get_capabilities().params == PARAMS
    clock.time.return_value += 24 * 60 * 60 - 1
    assert provider().get_capabilities().params == PARAMS
    assert transport.call_count == 1
    clock.time.return_value += 2
    assert provider().get_capabilities().params == ['q', 'season', 'ep', 'imdbid']
    assert transport.call_count == 2


def test_concurrent_lookups_share_one_fetch(transport):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    transport.get(URL + 'api', text=CAPS)
    barrier = Barrier(4)

    def lookup():
        current = provider()
        barrier.wait(timeout=5)
        return current.get_capabilities()._asdict()

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(lookup) for _ in range(4)]
        results = [future.result(timeout=5) for future in futures]
    assert all(result == results[0] for result in results)
    assert results[0]['categories'] == CATEGORIES
    assert results[0]['params'] == PARAMS
    assert transport.call_count == 1


def test_older_inflight_lookup_cannot_overwrite_new_configuration(transport, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from requests import Response

    started = Event()
    release = Event()
    current = provider()

    def get(url, params):
        key = params['apikey']
        if key == 'fixture-key':
            started.set()
            assert release.wait(timeout=5)
        response = Response()
        response.status_code = 200
        response._content = (CAPS if key == 'fixture-key' else CAPS.replace('tvdbid', 'imdbid')).encode('utf-8')
        return response

    monkeypatch.setattr(current.session, 'get', get)
    with ThreadPoolExecutor(max_workers=1) as executor:
        old = executor.submit(current.get_capabilities)
        try:
            assert started.wait(timeout=5)
            current.api_key = 'replacement-key'
            assert current.get_capabilities().params == ['q', 'season', 'ep', 'imdbid']
        finally:
            release.set()
        assert old.result(timeout=5).params == PARAMS
    assert current.cap_tv_search == ['q', 'season', 'ep', 'imdbid']
    assert provider(key='replacement-key').get_capabilities().params == ['q', 'season', 'ep', 'imdbid']
    assert provider().get_capabilities().params == PARAMS
    assert transport.call_count == 0


def test_fetch_exception_does_not_poison_cache_or_hold_lookup_lock(transport, monkeypatch):
    from mock.mock import Mock
    from requests.exceptions import ConnectionError

    current = provider()
    monkeypatch.setattr(current.session, 'get', Mock(side_effect=ConnectionError('Unavailable')))
    with pytest.raises(ConnectionError, match='Unavailable'):
        current.get_capabilities()
    transport.get(URL + 'api', text=CAPS)
    assert provider().get_capabilities().categories == CATEGORIES
    assert provider().get_capabilities().params == PARAMS
    assert transport.call_count == 1
