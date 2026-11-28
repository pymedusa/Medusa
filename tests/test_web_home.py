"""Regression tests for home-page shell arguments through native FastAPI routes."""
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from medusa.server.web.router import build_web_router
import pytest

HOME_BODY = '<main>Medusa home</main>'


@pytest.fixture
def home_client(monkeypatch, app_config):
    app_config('WEB_USERNAME', '')
    app_config('WEB_PASSWORD', '')
    template = Mock()
    template.render.return_value = HOME_BODY
    monkeypatch.setattr('medusa.server.web.home.handler.PageTemplate', Mock(return_value=template))
    application = FastAPI()
    application.include_router(build_web_router())
    with TestClient(application) as client:
        yield client, template


@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('query', ['', '0=value', 'unrelated=value', '0=first&0=second'])
def test_home_renders_with_query_arguments(home_client, method, query):
    client, template = home_client
    response = client.request(method, '/home/' + ('?' + query if query else ''))
    assert response.status_code == 200
    assert response.text == HOME_BODY
    template.render.assert_called_once_with()


def test_home_renders_with_form_arguments(home_client):
    client, template = home_client
    response = client.post('/home/', content='0=first&0=second',
                           headers={'Content-Type': 'application/x-www-form-urlencoded'})
    assert response.status_code == 200
    assert response.text == HOME_BODY
    template.render.assert_called_once_with()
