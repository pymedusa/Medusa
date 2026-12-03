# coding=utf-8
"""Regression coverage for scene-exception requests with missing shows."""

import json
from types import SimpleNamespace

from medusa import app as medusa_app
from medusa.indexers.config import INDEXER_TVDBV2
from medusa.server.web.home.handler import Home

from mock.mock import Mock

import pytest

from tornado.web import Application


@pytest.fixture
def scene_request(monkeypatch, app_config):
    """Exercise real identifier lookup while isolating scene data and XEM requests."""
    app_config('WEB_USERNAME', '')
    app_config('WEB_PASSWORD', '')
    app_config('showList', [])
    aliases = Mock(return_value={1: {'Example Alias'}})
    numbering = Mock(return_value={(1, 1): (2, 1)})
    errors = Mock()
    monkeypatch.setattr('medusa.server.web.home.handler.get_all_scene_exceptions', aliases)
    monkeypatch.setattr('medusa.server.web.home.handler.get_xem_numbering_for_show', numbering)
    monkeypatch.setattr('medusa.server.web.core.base.exception_handler.handle', errors)
    return SimpleNamespace(aliases=aliases, numbering=numbering, errors=errors)


@pytest.fixture
def app(scene_request):
    """Use the real legacy request dispatcher."""
    return Application([(r'/home(/?.*)', Home)])


@pytest.mark.gen_test
@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('query,message', [
    ('', 'Invalid show ID'),
    ('?showslug=', 'Invalid show ID'),
    ('?showslug=invalid', 'Invalid show ID'),
    ('?showslug=unknown123', 'Invalid show ID'),
    ('?showslug=tvdb123', 'Unable to find the specified show'),
])
async def test_missing_show_returns_json_error(http_client, base_url, scene_request, method, query, message):
    """Bad or stale identifiers must not become swallowed exceptions and empty responses."""
    options = {'method': method}
    if method == 'POST':
        options['body'] = ''
    response = await http_client.fetch(base_url + '/home/getSeasonSceneExceptions' + query, **options)

    assert response.code == 200
    assert json.loads(response.body) == {'status': 'error', 'message': message}
    scene_request.aliases.assert_not_called()
    scene_request.numbering.assert_not_called()
    scene_request.errors.assert_not_called()


@pytest.mark.gen_test
@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('empty', [False, True])
async def test_existing_show_preserves_scene_data(http_client, base_url, scene_request, monkeypatch, method, empty):
    """Valid shows retain the existing aliases and XEM response schema."""
    show = SimpleNamespace(indexer=INDEXER_TVDBV2, indexerid=123)
    monkeypatch.setattr(medusa_app, 'showList', [show])
    if empty:
        scene_request.aliases.return_value = {}
        scene_request.numbering.return_value = {}
    options = {'method': method}
    if method == 'POST':
        options['body'] = ''
    response = await http_client.fetch(base_url + '/home/getSeasonSceneExceptions?showslug=tvdb123', **options)

    assert response.code == 200
    assert json.loads(response.body) == {
        'seasonExceptions': {} if empty else {'1': ['Example Alias']},
        'xemNumbering': {} if empty else {'1': 2},
    }
    scene_request.aliases.assert_called_once_with(show)
    scene_request.numbering.assert_called_once_with(show, refresh_data=False)
    scene_request.errors.assert_not_called()
