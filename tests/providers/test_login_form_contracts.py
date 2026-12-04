# coding=utf-8
"""CSRF form handling using real local HTTP responses."""
from medusa.helper.exceptions import AuthException
from medusa.providers.torrent.html.avistaz import AvistaZProvider
from medusa.providers.torrent.html.cinemaz import CinemaZProvider

import pytest


@pytest.fixture(params=[AvistaZProvider, CinemaZProvider])
def provider(request):
    result = request.param()
    result.username, result.password = 'test-user', 'test-password'
    return result


@pytest.mark.parametrize('body,status', [('', 200), ('<html>Maintenance</html>', 200), ('unavailable', 500),
                                         ('<input name="_token">', 200), ('<input name="_token" value="">', 200)])
def test_missing_login_form_never_submits_credentials(provider, requests_mock, body, status):
    endpoint = requests_mock.get(provider.urls['login'], text=body, status_code=status)
    assert provider.login() is False
    assert requests_mock.call_count == endpoint.call_count == 1


@pytest.mark.parametrize('body,status,expected', [('Welcome', 200, True), ('These credentials do not match our records.', 200, False),
                                                  ('', 200, False), ('unavailable', 500, False)])
def test_login_submits_csrf_and_checks_auth_response(provider, requests_mock, body, status, expected):
    requests_mock.get(provider.urls['login'], text='<input name="_token" value="csrf-123">')
    endpoint = requests_mock.post(provider.urls['login'], text=body, status_code=status)
    assert provider.login() is expected
    assert endpoint.last_request.text == '_token=csrf-123&email_username=test-user&password=test-password&remember=1&submit=Login'


def test_missing_credentials_raise_auth_error(provider):
    provider.password = None
    with pytest.raises(AuthException):
        provider._check_auth()
    provider.password = 'test-password'
    assert provider._check_auth() is True


PASSWORD_FORMS = {
    'alpharatio': ({'username': 'test user', 'password': 'pass&word', 'login': 'submit', 'remember_me': 'on'}, 'Invalid Username/password'),
    'tvroad': ({'username': 'test user', 'password': 'pass&word'}, 'Désolé, Les Identifiants Saisis Sont Incorrects.'),
    'hdspace': ({'uid': 'test user', 'pwd': 'pass&word', 'submit': 'Confirm'}, 'Automatic log off after 15 minutes inactivity'),
    'hdtorrents': ({'uid': 'test user', 'pwd': 'pass&word', 'submit': 'Confirm'}, 'You need cookies enabled to log in.'),
    'torrentbytes': ({'username': 'test user', 'password': 'pass&word', 'login': 'Log in!'}, 'Username or password incorrect'),
    'nebulance': ({'username': 'test user', 'password': 'pass&word', 'keeplogged': 'on', 'login': 'Login'}, 'Password Incorrect'),
    'gimmepeers': ({'username': 'test user', 'password': 'pass&word', 'ssl': 'yes'}, 'Username or password incorrect!'),
    'pretome': ({'username': 'test user', 'password': 'pass&word', 'login_pin': '1234'}, 'Username or password incorrect'),
    'nordicbits': ({'username': 'test user', 'password': 'pass&word', 'use_ssl': '1', 'perm_ssl': '1'}, 'Login failed'),
}


@pytest.mark.parametrize('name', PASSWORD_FORMS)
@pytest.mark.parametrize('outcome', ['success', 'bad-password', 'empty', 'unavailable'])
def test_password_login_encodes_credentials_and_reports_failure(name, outcome, requests_mock):
    from importlib import import_module
    from urllib.parse import parse_qs

    adapter = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    adapter.username, adapter.password, adapter.pin = 'test user', 'pass&word', '1234'
    payload, invalid_password = PASSWORD_FORMS[name]
    text = {'success': 'Welcome back', 'bad-password': invalid_password, 'empty': '', 'unavailable': 'Server error'}[outcome]
    endpoint = requests_mock.post(adapter.urls['login'], text=text, status_code=500 if outcome == 'unavailable' else 200)
    assert adapter.login() is (outcome == 'success')
    assert parse_qs(endpoint.last_request.text) == {key: [value] for key, value in payload.items()}
    assert endpoint.call_count == 1


@pytest.mark.parametrize('name', PASSWORD_FORMS)
def test_existing_authenticated_cookie_avoids_password_submission(name, requests_mock):
    from importlib import import_module

    adapter = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    adapter.session.cookies.set('uid', '42')
    assert adapter.login() is True
    assert not requests_mock.called


def test_alpharatio_return_to_login_page_is_not_authentication(requests_mock):
    from medusa.providers.torrent.html.alpharatio import AlphaRatioProvider

    provider = AlphaRatioProvider()
    requests_mock.post(provider.urls['login'], text='<title>Login :: AlphaRatio.cc</title>')
    assert provider.login() is False


@pytest.mark.parametrize('outcome', ['success', 'wrong-password', 'empty', 'unavailable'])
def test_ncore_login_requires_successful_response_and_encodes_form(outcome, requests_mock):
    from urllib.parse import parse_qs

    from medusa.providers.torrent.json.ncore import NcoreProvider

    provider = NcoreProvider()
    provider.username, provider.password = 'test user', 'pass&word'
    # A non-authentication cookie must not suppress login.
    provider.session.cookies.set('language', 'en')
    body = {'success': 'Welcome', 'wrong-password': 'Wrong username or password!', 'empty': '', 'unavailable': 'Error'}[outcome]
    endpoint = requests_mock.post(provider.urls['login'], text=body, status_code=500 if outcome == 'unavailable' else 200)
    assert provider.login() is (outcome == 'success')
    assert parse_qs(endpoint.last_request.text) == {
        'nev': ['test user'], 'pass': ['pass&word'], 'ne_leptessen_ki': ['1'], 'submitted': ['1'],
        'set_lang': ['en'], 'submit': ['Access!'],
    }


def test_ncore_authenticated_nick_skips_login(requests_mock):
    from medusa.providers.torrent.json.ncore import NcoreProvider

    provider = NcoreProvider()
    provider.session.cookies.set('nick', 'test-user')
    assert provider.login() is True
    assert not requests_mock.called


@pytest.mark.parametrize('body,status,expected', [('torrents.php', 200, True), ('Login', 200, False), ('', 200, False),
                                                  ('torrents.php', 500, False)])
def test_archetorrent_checks_authenticated_landing_page(body, status, expected, requests_mock):
    from urllib.parse import parse_qs

    from medusa.providers.torrent.html.archetorrent import ArcheTorrentProvider

    provider = ArcheTorrentProvider()
    provider.username, provider.password = 'test user', 'pass&word'
    login = requests_mock.post(provider.urls['login'], text='Redirecting')
    requests_mock.get(provider.url, text=body, status_code=status)
    assert provider.login() is expected
    assert parse_qs(login.last_request.text) == {'username': ['test user'], 'password': ['pass&word'], 'returnto': ['/index.php']}
    assert [r.method for r in requests_mock.request_history] == ['POST', 'GET']


@pytest.mark.parametrize('name', ['elitetracker', 'torrentleech'])
@pytest.mark.parametrize('outcome', ['success', 'bad-password', 'unavailable', 'empty'])
def test_remaining_tracker_login_forms(name, outcome, requests_mock):
    from importlib import import_module
    from urllib.parse import parse_qs

    module = 'json' if name == 'torrentleech' else 'html'
    provider = type(import_module('medusa.providers.torrent.' + module + '.' + name).provider)()
    provider.username, provider.password = 'test user', 'pass&word'
    error = '<title>Login :: TorrentLeech.org</title>' if name == 'torrentleech' else "Une erreur s'est produite!"
    body = {'success': 'Welcome', 'bad-password': error, 'unavailable': 'Error', 'empty': ''}[outcome]
    endpoint = requests_mock.post(provider.urls['login'], text=body, status_code=503 if outcome == 'unavailable' else 200)
    assert provider.login() is (outcome == 'success')
    sent = parse_qs(endpoint.last_request.text)
    assert sent['username'] == ['test user']
    assert sent['password'] == ['pass&word']
    if name == 'torrentleech':
        assert sent['remember_me'] == ['on']
    else:
        assert sent['returnto'] == ['/browse.php']


def test_torrentleech_only_member_cookie_avoids_login(requests_mock):
    from medusa.providers.torrent.json.torrentleech import TorrentLeechProvider

    provider = TorrentLeechProvider()
    provider.session.cookies.set('language', 'en')
    endpoint = requests_mock.post(provider.urls['login'], text='Welcome')
    assert provider.login() is True
    assert endpoint.call_count == 1
    provider.session.cookies.set('member_id', '42')
    assert provider.login() is True
    assert endpoint.call_count == 1
