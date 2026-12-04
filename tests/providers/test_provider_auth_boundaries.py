# coding=utf-8
"""Provider-specific cookie prompts, credentials and API authentication failures."""
import json
from importlib import import_module

from medusa.helper.exceptions import AuthException

import pytest

from requests_mock import ANY


COOKIE_LOGINS = {
    'beyondhd': ('html', 'Login now'), 'bithdtv': ('html', 'login failed'), 'iptorrents': ('html', 'sign in'),
    'scenetime': ('html', 'log in'), 'torrenting': ('html', 'sign in'), 'torrentday': ('json', 'sign In'),
}


def make_provider(name, kind='html'):
    return type(import_module('medusa.providers.torrent.' + kind + '.' + name).provider)()


@pytest.mark.parametrize('name', COOKIE_LOGINS)
@pytest.mark.parametrize('outcome', ['success', 'login-page', 'http-error'])
def test_tracker_cookie_login_checks_actual_prompt_and_clears_failed_session(name, outcome, requests_mock):
    kind, prompt = COOKIE_LOGINS[name]
    provider = make_provider(name, kind)
    names = ['remember_web_test'] if name == 'beyondhd' else provider.required_cookies
    provider.cookies = '; '.join(key + '=test-value==' for key in names)
    endpoint = requests_mock.get(ANY, text=prompt if outcome == 'login-page' else 'Welcome', status_code=503 if outcome == 'http-error' else 200)
    assert provider.login() is (outcome == 'success')
    assert endpoint.call_count == 1
    assert all(key + '=test-value==' in endpoint.last_request.headers['Cookie'] for key in names)
    if outcome != 'success':
        assert provider.session.cookies.get_dict() == {}
    elif name != 'beyondhd':
        assert provider.login() is True
        assert endpoint.call_count == 1


def test_beyondhd_requires_a_real_remember_cookie_before_request(requests_mock):
    provider = make_provider('beyondhd')
    provider.cookies = 'uid=42; pass=secret'
    assert provider.login() is False
    assert not requests_mock.called


@pytest.mark.parametrize('name', ['animetorrents', 'hdtorrents', 'morethantv', 'nebulance'])
@pytest.mark.parametrize('missing', ['username', 'password'])
def test_private_tracker_missing_credentials_fail_before_search(name, missing, requests_mock):
    provider = make_provider(name)
    provider.username, provider.password = 'test-user', 'test-password'
    assert provider._check_auth() is True
    setattr(provider, missing, '')
    with pytest.raises(AuthException, match='missing'):
        provider.find_search_results(None, [], 'eponly')
    assert not requests_mock.called


@pytest.mark.parametrize('name', ['norbits', 'hdbits'])
@pytest.mark.parametrize('missing', ['username', 'passkey'])
def test_private_api_credential_guard(name, missing, requests_mock):
    provider = make_provider(name, 'json')
    provider.username, provider.passkey = 'test-user', 'test-key'
    assert provider._check_auth() is True
    setattr(provider, missing, '')
    if name == 'norbits':
        with pytest.raises(AuthException, match='missing'):
            provider.find_search_results(None, [], 'eponly')
    else:
        assert provider.search({'RSS': ['']}) == []
    assert not requests_mock.called


@pytest.mark.parametrize('body', [{'status': 401}, {'message': 'Invalid API key'}, [], None])
def test_bitcannon_auth_failure_stops_remaining_alias_requests(body, requests_mock):
    provider = make_provider('bitcannon', 'json')
    endpoint = requests_mock.get(ANY, text=json.dumps(body))
    assert provider.search({'Episode': ['Example', 'Alias']}) == []
    assert endpoint.call_count == 1


def test_norbits_server_auth_error_stops_alias_requests(requests_mock):
    provider = make_provider('norbits', 'json')
    provider.username, provider.passkey = 'test-user', 'test-key'
    endpoint = requests_mock.post(provider.urls['search'], json={'status': 3, 'message': 'Invalid credentials'})
    assert provider.search({'Episode': ['Example', 'Alias']}) == []
    assert endpoint.call_count == 1
    assert endpoint.last_request.json()['passkey'] == 'test-key'


@pytest.mark.parametrize('body,status,raises', [('not json', 200, True), ('null', 200, True), ('[]', 200, True),
                                                ('{"token": ""}', 200, False), ('{"token": 42}', 200, False),
                                                ('{"token": "test-token"}', 503, True)])
def test_privatehd_invalid_token_response_cannot_authenticate(body, status, raises, requests_mock):
    provider = make_provider('privatehd', 'json')
    requests_mock.post(provider.urls['login'], text=body, status_code=status)
    if raises:
        with pytest.raises(AuthException):
            provider.login()
    else:
        assert provider.login() is False
    assert not getattr(provider, '_token', None)
