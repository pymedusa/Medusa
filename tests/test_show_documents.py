"""Show-specific HTML documents keep HTTP resource semantics and web authentication."""
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from medusa.server.web.router import build_web_router


@pytest.fixture
def documents(app_config, monkeypatch, document_application):
    for name, value in {'WEB_USERNAME': '', 'WEB_PASSWORD': '', 'WEB_ROOT': ''}.items():
        app_config(name, value)
    monkeypatch.setattr('medusa.server.web.show_document.render_frontend', lambda: '<html><div id="root"></div></html>')
    finder = Mock(side_effect=lambda identifier: object() if identifier.id == 83 else None)
    monkeypatch.setattr('medusa.server.web.show_document.Series.find_by_identifier', finder)
    with TestClient(document_application, raise_server_exceptions=False) as client:
        yield client, finder


@pytest.fixture(scope='module')
def document_application():
    application = FastAPI()
    application.include_router(build_web_router())
    return application


@pytest.mark.parametrize('page', ['displayShow', 'editShow', 'snatchSelection', 'testRename'])
@pytest.mark.parametrize('query', ['', '?showslug=', '?showslug=bad', '?showslug=tvmaze83suffix',
                                   '?showslug=tvmaze0', '?showslug=tvmaze83&showslug=tvmaze84',
                                   '?showslug=unknown83', '?showslug=tvmaze999999999'])
def test_missing_or_malformed_show_document_is_html_404(documents, page, query):
    client, finder = documents
    response = client.get('/home/' + page + query)
    assert response.status_code == 404
    assert 'text/html' in response.headers['content-type']
    assert '<div id="root">' in response.text
    if query != '?showslug=tvmaze999999999':
        finder.assert_not_called()


@pytest.mark.parametrize('page', ['displayShow', 'editShow', 'snatchSelection', 'testRename'])
@pytest.mark.parametrize('suffix', ['', '/'])
def test_existing_show_document_and_head_are_successful(documents, page, suffix):
    client, _ = documents
    url = '/home/' + page + suffix + '?showslug=tvmaze83&season=1&episode=2'
    get = client.get(url)
    head = client.head(url)
    assert get.status_code == head.status_code == 200
    assert head.content == b''
    assert head.headers['content-length'] == get.headers['content-length']


def test_show_lookup_failure_stays_500(documents):
    client, finder = documents
    finder.side_effect = RuntimeError('Unexpected lookup failure')
    assert client.get('/home/displayShow?showslug=tvmaze83').status_code == 500


def test_prefixed_documents_authenticate_before_show_lookup(documents, app_config):
    _, finder = documents
    app_config('WEB_ROOT', '/medusa')
    app_config('WEB_USERNAME', 'user')
    app_config('WEB_PASSWORD', 'password')
    application = FastAPI()
    application.include_router(build_web_router('/medusa'))
    with TestClient(application) as client:
        response = client.get('/medusa/home/displayShow?showslug=', follow_redirects=False)
        assert response.status_code == 302
        assert response.headers['location'].startswith('/medusa/login/')
        finder.assert_not_called()
        app_config('WEB_USERNAME', '')
        app_config('WEB_PASSWORD', '')
        assert client.get('/medusa/home/displayShow?showslug=').status_code == 404
        assert client.get('/medusa/home/displayShow?showslug=tvmaze83').status_code == 200
