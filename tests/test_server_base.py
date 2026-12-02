"""Native API routing, validation and dependency contracts."""
import inspect
import threading

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
import pytest

from medusa import app
from medusa.server.api.v2.base import APIController
from medusa.server.api.v2.routing import create_api_router, require_api_access
from medusa.server.core import get_apiv2_controllers
from medusa.server.http import create_application


class ExampleController(APIController):
    name = 'example'
    identifier = ('identifier', r'\d+')
    path_param = ('field', r'[a-z]+')

    def get(self, identifier, field):
        return self._ok(data={'identifier': identifier, 'field': field,
                              'thread': threading.current_thread().name})


@pytest.fixture
def native_app(monkeypatch):
    monkeypatch.setattr(app, 'API_KEY', 'test-api-key')
    application = create_application()
    application.include_router(create_api_router([ExampleController], '/api/v2'))
    return application


@pytest.mark.parametrize('suffix,identifier,field', [
    ('', None, None), ('/', None, None), ('/12', '12', None),
    ('/12/', '12', None), ('/12/title', '12', 'title'), ('/12/title/', '12', 'title'),
])
def test_native_optional_paths(native_app, suffix, identifier, field):
    with TestClient(native_app) as client:
        response = client.get('/api/v2/example' + suffix, headers={'X-Api-Key': 'test-api-key'})
        assert response.status_code == 200
        assert response.json()['identifier'] == identifier
        assert response.json()['field'] == field
        assert 'worker' in response.json()['thread'].lower()


def test_dependency_override_and_no_legacy_dispatch(native_app, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Native API must not construct a legacy handler')
    import medusa.server.http as http
    assert not hasattr(http, 'RequestHandler')
    assert not hasattr(native_app, 'dispatch')
    with TestClient(native_app) as client:
        assert client.get('/api/v2/example').status_code == 401
        native_app.dependency_overrides[require_api_access] = lambda: None
        assert client.get('/api/v2/example').status_code == 200


@pytest.mark.parametrize('path,status', [
    ('/example/abc', 422), ('/example/12/UPPER', 422),
    ('/example/12/title/extra', 404), ('/missing', 404), ('', 404), ('/', 404),
])
def test_native_path_validation(native_app, path, status):
    with TestClient(native_app) as client:
        assert client.get('/api/v2' + path, headers={'X-Api-Key': 'test-api-key'}).status_code == status


def test_methods_head_and_cors(native_app):
    with TestClient(native_app) as client:
        headers = {'X-Api-Key': 'test-api-key'}
        assert client.post('/api/v2/example', headers=headers).status_code == 405
        response = client.head('/api/v2/example', headers=headers)
        assert response.status_code == 200
        assert response.content == b''
        response = client.options('/api/v2/example', headers={
            'Origin': 'https://client.example', 'Access-Control-Request-Method': 'GET',
            'Access-Control-Request-Headers': 'X-Api-Key'})
        assert response.status_code == 200
        assert response.headers['access-control-allow-origin'] == '*'


def test_openapi_describes_all_resources_and_security():
    application = create_application()
    controllers = get_apiv2_controllers()
    router = create_api_router(controllers, '/api/v2')
    application.include_router(router)
    schema = application.openapi()
    assert schema['paths']['/api/v2/series/{series_slug}']['get']['parameters'][0]['in'] == 'path'
    assert schema['paths']['/api/v2/series']['get']['security']
    assert 'requestBody' in schema['paths']['/api/v2/authenticate']['post']
    assert 'LoginCredentials' in schema['components']['schemas']
    assert 'AccessToken' in schema['components']['schemas']
    for controller in controllers:
        assert any(controller.name in operation.get('tags', [])
                   for path in schema['paths'].values() for operation in path.values())
    assert all(isinstance(route, APIRoute) for route in router.routes)
    assert all(not inspect.iscoroutinefunction(route.endpoint) for route in router.routes)


def test_authenticated_schema_endpoint(native_app):
    with TestClient(native_app) as client:
        assert client.get('/api/v2/openapi.json').status_code == 401
        response = client.get('/api/v2/openapi.json', headers={'X-Api-Key': 'test-api-key'})
        assert response.status_code == 200
        assert '/api/v2/example/{identifier}' in response.json()['paths']


def test_login_models_and_jwt_dependencies(monkeypatch):
    from medusa.server.api.v2.auth import AuthHandler
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'secret')
    monkeypatch.setattr(app, 'APP_VERSION', 'test')
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(app, 'ENCRYPTION_SECRET', 'a sufficiently long test signing secret')
    application = create_application()
    application.include_router(create_api_router([AuthHandler, ExampleController], '/api/v2'))
    with TestClient(application) as client:
        assert client.post('/api/v2/authenticate', json={'username': 'alice'}).status_code == 422
        assert client.post('/api/v2/authenticate', json={
            'username': 'alice', 'password': 'secret', 'exp': 0}).status_code == 422
        assert client.post('/api/v2/authenticate', json={
            'username': 'alice', 'password': 'wrong'}).status_code == 401
        response = client.post('/api/v2/authenticate', json={'username': 'alice', 'password': 'secret'})
        assert response.status_code == 200
        token = response.json()['token']
        assert client.get('/api/v2/example', headers={'X-Auth': 'Bearer ' + token}).status_code == 200
        for headers in ({'X-Auth': 'not-a-bearer'}, {'X-Auth': 'Bearer bad-token'}, {'Authorization': 'Basic !!!'}):
            assert client.get('/api/v2/example', headers=headers).status_code == 401


def test_unexpected_api_error_keeps_json_envelope(native_app, monkeypatch):
    def broken(self, **kwargs):
        raise RuntimeError('private diagnostic')
    monkeypatch.setattr(ExampleController, 'get', broken)
    with TestClient(native_app, raise_server_exceptions=False) as client:
        response = client.get('/api/v2/example', headers={'X-Api-Key': 'test-api-key'})
        assert response.status_code == 500
        assert response.json() == {'error': 'Internal Server Error'}
