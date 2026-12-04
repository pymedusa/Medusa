# coding=utf-8
"""Multi-step logins must validate every response before submitting credentials."""
from importlib import import_module
from urllib.parse import parse_qs

import pytest


FORMS = {
    'abnormal': '<input value="csrf-123" name="__RequestVerificationToken">',
    'morethantv': '<input name="token" value="csrf-123">',
    'tvchaosuk': '<meta name="csrf-token" content="csrf-123">\n'
                 '<input type="hidden" name="_captcha" value="captcha-123" />\n'
                 '<input type="hidden" name="nonce" value="1234" />',
}


def adapter(name):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    provider.username, provider.password = 'test-user', 'test-password'
    return provider


@pytest.mark.parametrize('name', FORMS)
@pytest.mark.parametrize('outcome', ['success', 'wrong-password', 'empty', 'unavailable'])
def test_csrf_login_submits_challenge_and_checks_response(name, outcome, requests_mock):
    provider = adapter(name)
    requests_mock.get(provider.urls['login'], text=FORMS[name])
    errors = {'abnormal': 'Erreur lors du login.', 'morethantv': 'Invalid username or password',
              'tvchaosuk': 'These credentials do not match our records'}
    body = {'success': 'Welcome', 'wrong-password': errors[name], 'empty': '', 'unavailable': 'unavailable'}[outcome]
    endpoint = requests_mock.post(provider.urls['login'], text=body, status_code=500 if outcome == 'unavailable' else 200)
    assert provider.login() is (outcome == 'success')
    sent = parse_qs(endpoint.last_request.text)
    assert sent['Username' if name == 'abnormal' else 'username'] == ['test-user']
    assert sent['Password' if name == 'abnormal' else 'password'] == ['test-password']
    assert sent[{'abnormal': '__RequestVerificationToken', 'morethantv': 'token', 'tvchaosuk': '_token'}[name]] == ['csrf-123']
    if name == 'tvchaosuk':
        assert sent['_captcha'] == ['captcha-123']
        assert sent['nonce'] == ['1234']


@pytest.mark.parametrize('name', FORMS)
@pytest.mark.parametrize('body,status', [('', 200), ('<html>Maintenance</html>', 200), ('unavailable', 500)])
def test_missing_challenge_stops_login(name, body, status, requests_mock):
    provider = adapter(name)
    requests_mock.get(provider.urls['login'], text=body, status_code=status)
    assert provider.login() is False
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('form', ['<input name="__RequestVerificationToken">', '<input name="__RequestVerificationToken" value="">'])
def test_abnormal_empty_csrf_token_never_submits_password(form, requests_mock):
    provider = adapter('abnormal')
    requests_mock.get(provider.urls['login'], text=form)
    assert provider.login() is False
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('form', ["<input value='csrf-123' name='token'>", '<input name="token" type="hidden" value="csrf-123">'])
def test_morethantv_accepts_valid_html_attribute_order_and_quotes(form, requests_mock):
    provider = adapter('morethantv')
    requests_mock.get(provider.urls['login'], text=form)
    endpoint = requests_mock.post(provider.urls['login'], text='Welcome')
    assert provider.login() is True
    assert parse_qs(endpoint.last_request.text)['token'] == ['csrf-123']


@pytest.mark.parametrize('status', [401, 500])
def test_animetorrents_failed_bootstrap_does_not_submit_password(status, requests_mock):
    provider = adapter('animetorrents')
    requests_mock.get(provider.urls['login'], status_code=status, text='error')
    assert provider.login() is False
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('body,expected', [('Welcome', True), (' Login', False), ('', False)])
def test_animetorrents_login_checks_final_response(body, expected, requests_mock):
    provider = adapter('animetorrents')
    requests_mock.get(provider.urls['login'], text='Login form')
    endpoint = requests_mock.post(provider.urls['login'], text=body)
    assert provider.login() is expected
    assert parse_qs(endpoint.last_request.text) == {'username': ['test-user'], 'password': ['test-password'],
                                                    'form': ['login'], 'rememberme[]': ['1']}


@pytest.mark.parametrize('body,status,expected', [('OK', 200, True), ('Banned', 200, False), ('MaxAttempts', 200, False),
                                                  ('Wrong password', 200, False), ('', 200, False), ('OK', 500, False)])
def test_hebits_login_result_codes(body, status, expected, requests_mock):
    provider = adapter('hebits')
    endpoint = requests_mock.post(provider.urls['login'], text=body, status_code=status)
    assert provider.login() is expected
    assert parse_qs(endpoint.last_request.text) == {'username': ['test-user'], 'password': ['test-password']}


@pytest.mark.parametrize('body,status,expected', [('test-user', 200, True), ('invalid password', 200, False),
                                                  ('test-user', 500, False)])
def test_speedcd_validates_second_checkpoint(body, status, expected, requests_mock):
    provider = adapter('speedcd')
    first = requests_mock.post(provider.urls['checkpoint1'], text=r'<input name=\"a\" value=\"challenge\" type=\"hidden\">')
    second = requests_mock.post(provider.urls['checkpoint2'], text=body, status_code=status)
    assert provider.login() is expected
    assert parse_qs(first.last_request.text) == {'username': ['test-user']}
    assert parse_qs(second.last_request.text) == {'pwd': ['test-password'], 'a': ['challenge']}


@pytest.mark.parametrize('body,status', [('', 200), ('No challenge', 200), ('error', 500)])
def test_speedcd_missing_challenge_stops_before_password(body, status, requests_mock):
    provider = adapter('speedcd')
    requests_mock.post(provider.urls['checkpoint1'], text=body, status_code=status)
    assert provider.login() is False
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('username,body,expected', [('user[1]', 'Welcome user[1]', True), ('a.b', 'Welcome aXb', False)])
def test_speedcd_treats_username_as_literal_text(username, body, expected, requests_mock):
    provider = adapter('speedcd')
    provider.username = username
    requests_mock.post(provider.urls['checkpoint1'], text=r'<input name=\"a\" value=\"challenge\" type=\"hidden\">')
    requests_mock.post(provider.urls['checkpoint2'], text=body)
    assert provider.login() is expected
