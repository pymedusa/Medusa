# coding=utf-8
"""Account API authentication must not accept malformed JSON as a login."""
from medusa.providers.torrent.html.yggtorrent import YggtorrentProvider

import pytest


@pytest.fixture
def account():
    provider = YggtorrentProvider()
    provider.urls = {'auth': 'https://example.test/account', 'login': 'https://example.test/login'}
    provider.session.cookies.set('ygg_', 'test-session')
    return provider


@pytest.mark.parametrize('body,status,expected', [
    ('{"nickname":"tester"}', 200, True), ('{"nickname":""}', 200, False), ('{}', 200, False),
    ('<html>login</html>', 200, False), ('null', 200, False), ('[]', 200, False),
    ('{"nickname":"tester"}', 401, False), ('error', 500, False),
])
def test_account_response_requires_valid_identity(account, requests_mock, body, status, expected):
    requests_mock.get(account.urls['auth'], text=body, status_code=status)
    assert account._is_authenticated() is expected


def test_no_session_does_not_request_account(account, requests_mock):
    account.session.cookies.clear()
    assert account._is_authenticated() is False
    assert not requests_mock.called


@pytest.mark.parametrize('status,authenticated', [(200, True), (200, False), (401, False), (500, False)])
def test_login_requires_account_verification_after_submission(account, requests_mock, status, authenticated):
    account.username, account.password = 'test-user', 'test-password'
    requests_mock.get(account.urls['auth'], [{'json': {}}, {'json': {'nickname': 'tester'} if authenticated else {}}])
    requests_mock.get(account.urls['login'], text='Login form')
    endpoint = requests_mock.post(account.urls['login'], status_code=status, text='Login response')
    assert account.login() is authenticated
    assert endpoint.last_request.text == 'id=test-user&pass=test-password'


def test_valid_session_avoids_password_submission(account, requests_mock):
    requests_mock.get(account.urls['auth'], json={'nickname': 'tester'})
    assert account.login() is True
    assert requests_mock.call_count == 1
