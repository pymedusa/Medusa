"""Native browser authentication, session compatibility and route regressions."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
from medusa.server.http import create_signed_value, decode_signed_value
from medusa.server.web.router import build_web_router
import pytest


@pytest.fixture
def client(app_config):
    for name, value in {
        'WEB_ROOT': '', 'WEB_USERNAME': 'alice', 'WEB_PASSWORD': 'password',
        'WEB_COOKIE_SECRET': 'session-secret', 'SECURE_TOKEN': 'medusa-session',
        'API_KEY': 'api-key', 'ENCRYPTION_SECRET': 'jwt-secret-at-least-thirty-two-bytes',
        'DEFAULT_PAGE': 'home', 'NOTIFY_ON_LOGIN': False,
    }.items():
        app_config(name, value)
    application = FastAPI()
    application.include_router(build_web_router())
    with TestClient(application) as connection:
        yield connection


def test_protected_page_redirects_and_token_requires_session(client):
    response = client.get('/token', follow_redirects=False)
    assert response.status_code == 302
    assert response.headers['location'].startswith('/login/?next=')
    assert client.post('/home/shutdown', follow_redirects=False).status_code == 403


def test_login_sets_compatible_cookie_and_logout_revokes_browser_session(client):
    response = client.post('/login/', data={'username': 'alice', 'password': 'password'}, follow_redirects=False)
    assert response.status_code == 302
    assert 'HttpOnly' in response.headers['set-cookie']
    assert client.get('/token').status_code == 200
    response = client.get('/logout/', follow_redirects=False)
    assert response.status_code == 302
    assert client.get('/token', follow_redirects=False).status_code == 302


def test_login_rejects_bad_password_and_external_redirect(client):
    response = client.post('/login/', data={'username': 'alice', 'password': 'incorrect', 'next': '//example.com'},
                           follow_redirects=False)
    assert response.headers['location'] == '/home/'
    assert 'set-cookie' not in response.headers
    assert client.get('/token', follow_redirects=False).status_code == 302


@pytest.mark.parametrize('version', [1, 2])
def test_existing_signed_cookie_remains_accepted(client, version):
    signed = create_signed_value('session-secret', 'medusa-session', 'api-key', version=version)
    client.cookies.set('medusa-session', signed.decode())
    assert client.get('/token').status_code == 200


@pytest.mark.parametrize('version', [1, 2])
def test_signed_cookies_reject_tampering_wrong_name_and_expiry(version):
    signed = create_signed_value('secret', 'session', 'value', version=version, clock=lambda: 100000)
    assert decode_signed_value('secret', 'session', signed, clock=lambda: 100001) == b'value'
    assert decode_signed_value('secret', 'other', signed, clock=lambda: 100001) is None
    assert decode_signed_value('secret', 'session', signed[:-1] + b'x', clock=lambda: 100001) is None
    assert decode_signed_value('secret', 'session', signed, clock=lambda: 100000 + 32 * 86400) is None
