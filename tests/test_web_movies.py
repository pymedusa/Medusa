"""Movie deep links render the existing authenticated application shell."""

from unittest.mock import Mock

from medusa.server.web.core.base import Movies

import pytest

from tornado.web import Application

from tornroutes import route


def test_movie_route_precedes_catch_all_in_production_order():
    """The server reverses decorator registration order when building its router."""
    handler = next(item.handler_class for item in reversed(route.get_routes()) if item.regex.match('/movies/a-movie-uuid'))
    assert handler is Movies


@pytest.fixture
def app(monkeypatch, app_config):
    """Exercise the web route with real cookie authentication."""
    app_config('WEB_USERNAME', 'user')
    app_config('WEB_PASSWORD', 'password')
    app_config('WEB_ROOT', '')
    template = Mock()
    template.render.return_value = '<main>Medusa shell</main>'
    monkeypatch.setattr('medusa.server.web.core.base.PageTemplate', Mock(return_value=template))
    return Application([(r'/movies(?:/.*)?', Movies)], login_url='/login', cookie_secret='test-secret')


@pytest.mark.gen_test
@pytest.mark.parametrize('path', ['/movies', '/movies/add', '/movies/a-movie-uuid'])
async def test_movie_pages_require_login(app, http_client, base_url, path):
    """Loading a movie URL directly must not bypass the web login."""
    response = await http_client.fetch(base_url + path, follow_redirects=False, raise_error=False)
    assert response.code == 302
    assert response.headers['Location'].startswith('/login')


@pytest.mark.gen_test
@pytest.mark.parametrize('path', ['/movies', '/movies/add', '/movies/a-movie-uuid'])
async def test_movie_deep_links_render_shell(app, http_client, base_url, app_config, path):
    """Direct URLs, including UUID detail routes, use the Vue shell."""
    app_config('WEB_USERNAME', '')
    app_config('WEB_PASSWORD', '')
    response = await http_client.fetch(base_url + path)
    assert response.code == 200
    assert response.body == b'<main>Medusa shell</main>'
