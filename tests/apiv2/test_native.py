"""Exercise native routing, authentication, and response contracts together."""
import subprocess
import sys
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import jwt
from medusa import app as medusa_app
from medusa.server.api.v2.series import Series
import pytest


@pytest.fixture
def native_client(app, monkeypatch):
    """Use actual registered API operations while keeping database work isolated."""
    monkeypatch.setattr(medusa_app, 'API_KEY', 'native-test-key')
    monkeypatch.setattr(medusa_app, 'WEB_USERNAME', 'user')
    monkeypatch.setattr(medusa_app, 'WEB_PASSWORD', 'password')
    monkeypatch.setattr(medusa_app, 'ENCRYPTION_SECRET', 'native-api-test-secret')
    monkeypatch.setattr(medusa_app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(Series, 'find_series', lambda **kwargs: [])
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.mark.parametrize('headers,params,status', [
    ({}, {}, 401),
    ({'X-Api-Key': 'wrong'}, {}, 401),
    ({}, {'api_key': '非ASCII'}, 401),
    ({'X-Api-Key': 'native-test-key'}, {}, 200),
    ({}, {'api_key': 'native-test-key'}, 200),
    ({'Authorization': 'Basic malformed'}, {}, 401),
])
def test_authentication_contract(native_client, headers, params, status):
    response = native_client.get('/series', headers=headers, params=params)
    assert response.status_code == status
    if status == 401:
        assert 'error' in response.json()


@pytest.mark.parametrize('header', ['x-auth', 'Authorization'])
def test_bearer_authentication(native_client, header):
    token = jwt.encode({'exp': int(time.time()) + 60}, medusa_app.ENCRYPTION_SECRET, algorithm='HS256')
    response = native_client.get('/series', headers={header: 'Bearer ' + token})
    assert response.status_code == 200
    assert response.json() == []


def test_expired_token(native_client):
    token = jwt.encode({'exp': int(time.time()) - 60}, medusa_app.ENCRYPTION_SECRET, algorithm='HS256')
    response = native_client.get('/series', headers={'x-auth': 'Bearer ' + token})
    assert response.status_code == 401
    assert response.json() == {'error': 'Token has expired.'}


def test_basic_authentication(native_client):
    assert native_client.get('/series', auth=('user', 'password')).status_code == 200
    assert native_client.get('/series', auth=('user', 'wrong')).status_code == 401


def test_pagination_headers_and_trailing_slash(native_client):
    for path in ('/series', '/series/'):
        response = native_client.get(path, headers={'X-Api-Key': 'native-test-key'})
        assert response.status_code == 200
        assert response.json() == []
        assert response.headers['X-Pagination-Count'] == '0'
        assert response.headers['X-Pagination-Page'] == '1'
        assert 'rel="first"' in response.headers['Link']


@pytest.mark.parametrize('query', ['page=0', 'page=abc', 'limit=0', 'limit=1001'])
def test_invalid_pagination(native_client, query):
    response = native_client.get('/series?' + query, headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 400
    assert 'error' in response.json()


@pytest.mark.parametrize('method,path', [
    ('PATCH', '/config/main'),
    ('POST', '/massedit'),
    ('POST', '/massupdate'),
    ('POST', '/series/changeindexer'),
    ('POST', '/system/operation'),
])
@pytest.mark.parametrize('body', [None, [], ['invalid']])
def test_missing_or_wrong_body_is_client_error(native_client, method, path, body):
    response = native_client.request(method, path, json=body, headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code in (400, 422), response.text


def test_invalid_json_is_client_error(native_client):
    response = native_client.post('/massedit', content='{bad', headers={
        'X-Api-Key': 'native-test-key', 'Content-Type': 'application/json',
    })
    assert response.status_code == 422


def test_search_without_body_remains_supported(native_client, monkeypatch):
    monkeypatch.setattr(medusa_app, 'daily_search_scheduler', SimpleNamespace(forceRun=lambda: True))
    response = native_client.put('/search/daily', headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 202
    assert response.json() == 'Daily search started'


def test_plain_controller_results_are_json(native_client, monkeypatch):
    from medusa.server.api.v2.search import SearchHandler
    monkeypatch.setattr(SearchHandler, 'get', lambda self, identifier: {'results': []})
    response = native_client.get('/search/tvdb123', headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 200
    assert response.json() == {'results': []}


def test_server_import_does_not_load_tornado():
    """Neither installed nor vendored packages may reintroduce Tornado dependencies."""
    script = '''
import importlib.abc
import sys
class RejectTornado(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('tornado', 'tornroutes'):
            raise AssertionError('Unexpected Tornado import: ' + fullname)
sys.meta_path.insert(0, RejectTornado())
import medusa.__main__
import medusa.server.core
import medusa.ws
'''
    result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('body', [
    {'type': 'RESTART'}, {'type': 'SHUTDOWN', 'pid': None},
    {'type': 'CHECKOUT_BRANCH'}, {'type': 'BACKUPTOZIP'}, {'type': 'RESTOREFROMZIP'},
])
def test_system_operation_arguments_are_validated(native_client, body):
    response = native_client.post('/system/operation', json=body, headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 422


def test_series_null_id_is_rejected(native_client):
    response = native_client.post('/series', json={'id': None}, headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 422


def test_optional_internal_body(native_client, monkeypatch):
    from medusa.server.api.v2.internal import InternalHandler
    monkeypatch.setattr(InternalHandler, 'resource_delete_scene_exceptions', lambda self: self._ok())
    response = native_client.post('/internal/deleteSceneExceptions', headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 200


def test_recommendation_refresh_without_body(native_client, monkeypatch):
    queued = []
    monkeypatch.setattr(medusa_app, 'generic_queue_scheduler', SimpleNamespace(
        action=SimpleNamespace(add_recommended_show_update=queued.append),
    ))
    response = native_client.post('/recommended/imdb', headers={'X-Api-Key': 'native-test-key'})
    assert response.status_code == 202
    assert len(queued) == 1
