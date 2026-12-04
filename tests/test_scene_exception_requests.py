# coding=utf-8
"""Regression coverage for scene-exception requests with missing shows."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from medusa import app as medusa_app
from medusa.indexers.config import INDEXER_TVDBV2
from medusa.server.http import create_application
from medusa.server.web.home.handler import Home
from medusa.server.web.routing import create_page_router

from mock.mock import Mock

import pytest


@pytest.fixture
def scene_request(monkeypatch, app_config):
    """Exercise real identifier lookup while isolating scene data and XEM requests."""
    app_config('WEB_USERNAME', '')
    app_config('WEB_PASSWORD', '')
    app_config('showList', [])
    aliases = Mock(return_value={1: {'Example Alias'}})
    numbering = Mock(return_value={(1, 1): (2, 1)})
    monkeypatch.setattr('medusa.server.web.home.handler.get_all_scene_exceptions', aliases)
    monkeypatch.setattr('medusa.server.web.home.handler.get_xem_numbering_for_show', numbering)
    return SimpleNamespace(aliases=aliases, numbering=numbering)


@pytest.fixture
def client(scene_request):
    """Use the real native page routes."""
    application = create_application(cookie_secret='test-secret', login_url='/login/')
    application.include_router(create_page_router(services=[('/home', Home)]))
    with TestClient(application) as client:
        yield client


@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('query,message', [
    ('', 'Invalid show ID'),
    ('?showslug=', 'Invalid show ID'),
    ('?showslug=invalid', 'Invalid show ID'),
    ('?showslug=unknown123', 'Invalid show ID'),
    ('?showslug=tvdb123', 'Unable to find the specified show'),
])
def test_missing_show_returns_json_error(client, scene_request, method, query, message):
    """Bad or stale identifiers must not become swallowed exceptions and empty responses."""
    options = {'method': method}
    if method == 'POST':
        options['content'] = ''
    response = client.request(url='/home/getSeasonSceneExceptions' + query, **options)

    assert response.status_code == 200
    assert response.json() == {'status': 'error', 'message': message}
    scene_request.aliases.assert_not_called()
    scene_request.numbering.assert_not_called()


@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('empty', [False, True])
def test_existing_show_preserves_scene_data(client, scene_request, monkeypatch, method, empty):
    """Valid shows retain the existing aliases and XEM response schema."""
    show = SimpleNamespace(indexer=INDEXER_TVDBV2, indexerid=123)
    monkeypatch.setattr(medusa_app, 'showList', [show])
    if empty:
        scene_request.aliases.return_value = {}
        scene_request.numbering.return_value = {}
    options = {'method': method}
    if method == 'POST':
        options['content'] = ''
    response = client.request(url='/home/getSeasonSceneExceptions?showslug=tvdb123', **options)

    assert response.status_code == 200
    assert response.json() == {
        'seasonExceptions': {} if empty else {'1': ['Example Alias']},
        'xemNumbering': {} if empty else {'1': 2},
    }
    scene_request.aliases.assert_called_once_with(show)
    scene_request.numbering.assert_called_once_with(show, refresh_data=False)
