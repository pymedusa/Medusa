"""Behavioral coverage for the browser action routes migrated to FastAPI."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from medusa.server.web.router import build_web_router


@pytest.fixture
def client(app_config):
    app_config('WEB_USERNAME', '')
    app_config('WEB_PASSWORD', '')
    app_config('WEB_ROOT', '')
    application = FastAPI()
    application.include_router(build_web_router())
    with TestClient(application) as connection:
        yield connection


@pytest.mark.parametrize('path', ['/browser', '/browser/', '/browser/index', '/browser/index/'])
def test_file_browser_index_aliases_preserve_json_and_cache_headers(client, monkeypatch, path):
    folders = [{'name': 'Shows', 'path': '/tv/Shows'}]
    monkeypatch.setattr('medusa.server.web.core.file_browser.list_folders', lambda *args: folders)
    response = client.get(path)
    assert response.status_code == 200
    assert response.json() == folders
    assert response.headers['content-type'] == 'application/json'
    assert response.headers['cache-control'] == 'max-age=0,no-cache,no-store'
    assert int(response.headers['content-length']) == len(response.content)


@pytest.mark.parametrize('path', ['/robots.txt', '/robots.txt/', '/robots-txt', '/robots-txt/', '/robots_txt/'])
def test_normalized_action_aliases_keep_plain_text_media_type(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.text == 'User-agent: *\nDisallow: /'
    assert response.headers['content-type'] == 'text/plain'


def test_native_redirect_keeps_location_status_and_correct_length(client, app_config):
    app_config('DEFAULT_PAGE', 'home')
    response = client.get('/', follow_redirects=False)
    assert response.status_code == 302
    assert response.headers['location'] == '/home/'
    assert int(response.headers['content-length']) == len(response.content) == 0


def test_head_retains_get_content_length(client):
    get_response = client.get('/robots.txt')
    head_response = client.head('/robots.txt')
    assert head_response.content == b''
    assert head_response.headers['content-length'] == get_response.headers['content-length']
    assert head_response.headers['content-type'] == get_response.headers['content-type']


def test_prefixed_authentication_redirects_and_session(app_config):
    for name, value in {
        'WEB_ROOT': '/medusa', 'WEB_USERNAME': 'user', 'WEB_PASSWORD': 'password',
        'WEB_COOKIE_SECRET': 'cookie-secret', 'SECURE_TOKEN': 'session',
        'API_KEY': 'key', 'ENCRYPTION_SECRET': 'long-enough-secret-for-jwt-signatures',
        'DEFAULT_PAGE': 'home', 'NOTIFY_ON_LOGIN': False,
    }.items():
        app_config(name, value)
    application = FastAPI()
    application.include_router(build_web_router('/medusa'))
    with TestClient(application) as client:
        response = client.get('/medusa/token', follow_redirects=False)
        assert response.status_code == 302
        assert response.headers['location'] == '/medusa/login/?next=%2Fmedusa%2Ftoken'
        response = client.post('/medusa/login/', data={'username': 'user', 'password': 'password'},
                               follow_redirects=False)
        assert response.headers['location'] == '/medusa/home/'
        assert client.get('/medusa/token').status_code == 200
        response = client.get('/medusa/logout/', follow_redirects=False)
        assert response.headers['location'] == '/medusa/login/'
        assert client.get('/medusa/token', follow_redirects=False).status_code == 302


def test_boolean_action_uses_native_json_response(client, monkeypatch):
    monkeypatch.setattr('medusa.server.web.config.post_processing.rarfile.custom_check', lambda *args: None, raising=False)
    response = client.get('/config/postProcessing/is-rar.supported/')
    assert response.status_code == 200
    assert response.json() is True
    assert response.headers['content-type'] == 'application/json'
