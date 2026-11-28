"""The generated client consumes the native stats response model."""
from fastapi import FastAPI
from fastapi.exceptions import ResponseValidationError
from fastapi.testclient import TestClient
import pytest

from medusa.server.api.v2.base import require_api_auth
from medusa.server.api.v2.router import build_api_router
from medusa.server.api.v2 import stats


@pytest.fixture
def client():
    application = FastAPI()
    application.dependency_overrides[require_api_auth] = lambda: None
    application.include_router(build_api_router([stats.StatsHandler]))
    with TestClient(application) as connection:
        yield connection


def test_stats_schema_and_aliases_preserve_payload(client, monkeypatch):
    expected = {'episodes': {'downloaded': 12, 'snatched': 2, 'total': 20},
                'shows': {'active': 3, 'total': 4}}
    monkeypatch.setattr(stats, 'overall_stats', lambda: expected)
    for path in ('/api/v2/stats', '/api/v2/stats/', '/api/v2/stats/overall'):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers['content-type'] == 'application/json'
        assert response.json() == expected
    schema = client.get('/openapi.json').json()
    response_schema = schema['paths']['/api/v2/stats']['get']['responses']['200']
    assert response_schema['content']['application/json']['schema'] == {
        '$ref': '#/components/schemas/OverallStatistics',
    }
    assert schema['components']['schemas']['OverallStatistics']['required'] == ['episodes', 'shows']


def test_stats_response_is_validated_by_fastapi(client, monkeypatch):
    monkeypatch.setattr(stats, 'overall_stats', lambda: {'shows': {'total': 'invalid'}})
    with pytest.raises(ResponseValidationError):
        client.get('/api/v2/stats')
