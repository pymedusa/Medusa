"""Native FastAPI contracts for v1 commands and browser endpoints."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from medusa import app
from medusa.server.api.v1 import core as v1
from medusa.server.api.v1.routing import create_v1_router
from medusa.server.http import create_application
from medusa.server.web.core.authentication import create_auth_router
from medusa.server.web.core.token import create_token_router
from medusa.server.web.core.calendar import create_calendar_router, CalendarHandler


@pytest.fixture
def native_web(monkeypatch):
    monkeypatch.setattr(app, 'API_KEY', 'test-key')
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'secret')
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(app, 'ENCRYPTION_SECRET', 'a sufficiently long test encryption secret')
    application = create_application(cookie_secret='test-signing-secret', login_url='/medusa/login/')
    application.include_router(create_v1_router('/medusa'))
    application.include_router(create_auth_router('/medusa'))
    application.include_router(create_token_router('/medusa'))
    application.include_router(create_calendar_router('/medusa'))
    from medusa.server.web.routing import create_page_router
    application.include_router(create_page_router('/medusa', services=[]))
    return application


@pytest.mark.parametrize('path', ['/api/test-key', '/api/test-key/', '/api/v1/test-key', '/api/v1/test-key/'])
def test_v1_native_command_routes(native_web, path):
    assert type(native_web) is FastAPI
    with TestClient(native_web) as client:
        response = client.get('/medusa' + path)
        assert response.status_code == 200
        assert response.json()['result'] == 'success'
        assert response.json()['data']['api_version'] == 7
        assert client.get('/medusa/api/invalid-key').status_code == 403
        assert client.post('/medusa' + path).status_code == 405
        head = client.head('/medusa' + path)
        assert head.status_code == 200
        assert head.content == b''


def test_v1_command_context_is_request_scoped(native_web, monkeypatch):
    class Command:
        def __init__(self, args, kwargs):
            pass

        def run(self):
            return {'client': self.rh.request.client.host}

    monkeypatch.setitem(v1.function_mapper, 'test-context', Command)
    with TestClient(native_web) as client:
        response = client.get('/medusa/api/test-key?cmd=test-context')
        assert response.status_code == 200
        assert response.json() == {'client': 'testclient'}
        assert not hasattr(Command, 'rh')


def test_native_forms_token_and_logout(native_web):
    with TestClient(native_web, follow_redirects=False) as client:
        assert client.get('/medusa/token').status_code == 302
        assert client.post('/medusa/login', data={'username': 'alice'}).status_code == 422
        response = client.post('/medusa/login', data={'username': 'alice', 'password': 'secret', 'next': '//elsewhere'})
        assert response.status_code == 302
        assert response.headers['location'].startswith('/medusa/')
        assert 'httponly' in response.headers['set-cookie'].lower()
        assert client.get('/medusa/token').status_code == 200
        client.get('/medusa/logout')
        assert client.get('/medusa/token').status_code == 302


def test_native_calendar_policy(native_web, monkeypatch):
    monkeypatch.setattr(CalendarHandler, 'calendar', lambda self, future, past: f'{future}:{past}')
    monkeypatch.setattr(app, 'CALENDAR_UNPROTECTED', False)
    with TestClient(native_web, follow_redirects=False) as client:
        assert client.get('/medusa/calendar').status_code == 302
        monkeypatch.setattr(app, 'CALENDAR_UNPROTECTED', True)
        response = client.get('/medusa/calendar?future=4&past=2')
        assert response.text == '4:2'
        assert response.headers['content-type'].startswith('text/calendar')
        assert client.get('/medusa/calendar?future=invalid').status_code == 422


def test_browser_and_v1_schema(native_web):
    paths = native_web.openapi()['paths']
    assert '/medusa/api/{api_key}' in paths
    assert '/medusa/api/v1/{api_key}' in paths
    assert 'requestBody' in paths['/medusa/login']['post']
    assert paths['/medusa/calendar']['get']['parameters'][0]['schema']['type'] == 'integer'
    assert not hasattr(native_web, 'handler_routes')
    assert not hasattr(native_web, 'add_handlers')



@pytest.mark.parametrize('destination,expected', [
    ('/medusa/config/general/', '/medusa/config/general/'),
    ('//elsewhere', '/medusa/home/'),
    ('https://elsewhere/', '/medusa/home/'),
])
def test_login_preserves_query_destination(native_web, destination, expected):
    """The browser posts to the current URL with next in its query string."""
    with TestClient(native_web, follow_redirects=False) as client:
        response = client.post('/medusa/login', params={'next': destination},
                               data={'username': 'alice', 'password': 'secret'})
        assert response.status_code == 302
        assert response.headers['location'] == expected
