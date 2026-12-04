# coding=utf-8
"""Authentication state and provider discovery/order contracts."""
from datetime import datetime, timedelta

from medusa import providers
from medusa.helper.exceptions import AuthException
from medusa.providers.generic_provider import GenericProvider
from medusa.providers.torrent.json.privatehd import PrivateHDProvider
from medusa.providers.torrent.json.rarbg import RarbgProvider

import pytest


@pytest.mark.parametrize('body,status,success', [('Welcome', 200, True), ('Please LOGIN', 200, False), ('', 200, False), ('error', 500, False)])
def test_cookie_login_clears_failed_session_and_caches_success(requests_mock, body, status, success):
    provider = GenericProvider('Test')
    provider.url = 'https://example.test/'
    provider.enable_cookies = True
    provider.required_cookies = ('uid', 'pass')
    provider.cookies = 'uid=42; pass=secret=='
    endpoint = requests_mock.get(provider.url, text=body, status_code=status)
    assert provider.cookie_login('login') is success
    if success:
        assert provider.session.cookies.get_dict() == {'uid': '42', 'pass': 'secret=='}
        assert provider.cookie_login('login') is True
        assert endpoint.call_count == 1
    else:
        assert provider.session.cookies.get_dict() == {}


def test_cookie_login_with_missing_cookie_does_not_contact_provider(requests_mock):
    provider = GenericProvider('Test')
    provider.enable_cookies = True
    provider.required_cookies = ('uid', 'pass')
    provider.cookies = 'uid=42'
    assert provider.cookie_login('login') is False
    assert not requests_mock.called


@pytest.mark.parametrize('body,raises,success', [({'token': 'test-token'}, False, True), ({}, False, False), ({'message': 'Invalid credentials'}, True, False)])
def test_privatehd_login_token_and_error(requests_mock, body, raises, success):
    provider = PrivateHDProvider()
    provider.pid, provider.username, provider.password = 'pid', 'test-user', 'test-pass'
    endpoint = requests_mock.post(provider.urls['login'], json=body)
    if raises:
        with pytest.raises(AuthException, match='Invalid credentials'):
            provider.login()
    else:
        assert provider.login() is success
        if success:
            assert provider._token == 'test-token'
    assert endpoint.last_request.text == 'pid=pid&username=test-user&password=test-pass'


def test_rarbg_reuses_valid_token_and_refreshes_expired_token(requests_mock):
    provider = RarbgProvider()
    provider.token = 'old-token'
    provider.token_expires = datetime.now() + timedelta(minutes=5)
    endpoint = requests_mock.get(provider.urls['api'], json={'token': 'new-token'})
    assert provider.login() is True
    assert not endpoint.called
    provider.token_expires = datetime.now() - timedelta(seconds=1)
    assert provider.login() is True
    assert provider.token == 'new-token'
    assert endpoint.last_request.qs['get_token'] == ['get_token']
    assert provider.token_expires > datetime.now() + timedelta(minutes=13)


@pytest.mark.parametrize('body', ['invalid json', '{}'])
def test_rarbg_invalid_token_response_does_not_cache_token(requests_mock, body):
    provider = RarbgProvider()
    requests_mock.get(provider.urls['api'], text=body)
    assert provider.login() is False
    assert provider.token is None
    assert provider.token_expires is None


def test_registry_priorities_enabled_providers_and_custom_types(app_config):
    entries = [GenericProvider(name) for name in ['Disabled', 'Enabled', 'Custom NZB', 'Custom RSS', 'Custom Torznab']]
    entries[1].enabled = True
    for setting, value in [('providerList', entries[:2]), ('newznabProviderList', entries[2:3]),
                           ('torrentRssProviderList', entries[3:4]), ('torznab_providers_list', entries[4:]),
                           ('PROVIDER_ORDER', ['custom_rss', 'removed_provider'])]:
        app_config(setting, value)
    assert providers.sorted_provider_list() == [entries[3], entries[1], entries[0], entries[2], entries[4]]
    assert providers.get_provider_class('custom_torznab') is entries[4]
    assert providers.get_provider_class('missing') is None
    assert set(providers.sorted_provider_list(randomize=True)) == set(entries)


def test_registry_loads_unique_builtins_and_resolves_names_case_insensitively():
    builtins = providers.make_provider_list()
    assert builtins
    assert len({p.get_id() for p in builtins}) == len(builtins)
    assert providers.get_provider_module('HDBITS').provider.name == 'HDBits'
    with pytest.raises(Exception, match="Can't find"):
        providers.get_provider_module('missing-provider')
