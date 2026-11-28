"""Native API routing preserves optional paths and validates path parameters."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from medusa.server.api.v2.base import ApiController, require_api_auth
from medusa.server.api.v2.router import build_api_router


class Resource(ApiController):
    name = 'foo'
    identifier = ('first', '[a-z]+')
    path_param = ('second', '[0-9]+')

    def get(self, first=None, second=None):
        return self._ok({'first': first, 'second': second})


@pytest.fixture
def client():
    application = FastAPI()
    application.dependency_overrides[require_api_auth] = lambda: None
    application.include_router(build_api_router([Resource], prefix=''))
    with TestClient(application, follow_redirects=False) as client:
        yield client


@pytest.mark.parametrize('suffix,expected', [
    ('', {'first': None, 'second': None}),
    ('/', {'first': None, 'second': None}),
    ('/bar', {'first': 'bar', 'second': None}),
    ('/bar/', {'first': 'bar', 'second': None}),
    ('/bar/123', {'first': 'bar', 'second': '123'}),
    ('/bar/123/', {'first': 'bar', 'second': '123'}),
])
def test_optional_paths(client, suffix, expected):
    response = client.get('/foo' + suffix)
    assert response.status_code == 200
    assert response.json() == expected


@pytest.mark.parametrize('path,status', [
    ('/foo/123', 422), ('/foo/bar/abc', 422), ('/foo/bar/123/more', 404),
])
def test_invalid_paths(client, path, status):
    assert client.get(path).status_code == status


def test_native_openapi(client):
    schema = client.get('/openapi.json').json()
    parameters = schema['paths']['/foo/{first}/{second}']['get']['parameters']
    assert {p['name'] for p in parameters if p['in'] == 'path'} == {'first', 'second'}
    assert schema['paths']['/foo']['get']['operationId']
