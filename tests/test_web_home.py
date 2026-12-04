# coding=utf-8
"""Regression tests for home-page routing and query arguments."""

from unittest.mock import Mock

from medusa.server.web.home.handler import Home

import pytest

from medusa.server.http import create_application


HOME_BODY = '<main>Medusa home</main>'


@pytest.fixture
def home_render(monkeypatch, app_config):
    """Render a known shell and detect exceptions swallowed by the dispatcher."""
    app_config('WEB_USERNAME', '')
    app_config('WEB_PASSWORD', '')
    template = Mock()
    template.render.return_value = HOME_BODY
    exceptions = Mock()
    monkeypatch.setattr('medusa.server.web.home.handler.PageTemplate', Mock(return_value=template))
    monkeypatch.setattr('medusa.exception_handler.handle', exceptions)
    return template, exceptions


@pytest.fixture
def app(home_render):
    """Exercise the actual Home dispatcher through a local ASGI application."""
    from medusa.server.web.routing import create_page_router
    application = create_application()
    application.include_router(create_page_router(services=[('/home', Home)]))
    return application


@pytest.mark.asyncio
@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('query', ['', '0=value', 'unrelated=value', '0=first&0=second'])
async def test_home_renders_with_query_arguments(http_client, base_url, home_render, method, query):
    """Unused query arguments must not prevent either HTTP method from rendering."""
    template, exceptions = home_render
    url = base_url + '/home/' + ('?' + query if query else '')
    options = {'method': method}
    if method == 'POST':
        options['body'] = ''

    response = await http_client.fetch(url, **options)

    assert response.code == 200
    assert response.body == HOME_BODY.encode('utf-8')
    template.render.assert_called_once_with()
    exceptions.assert_not_called()


@pytest.mark.asyncio
async def test_home_renders_with_form_arguments(http_client, base_url, home_render):
    """POST form fields reach the same dispatcher without becoming render arguments."""
    template, exceptions = home_render

    response = await http_client.fetch(
        base_url + '/home/', method='POST', body='0=first&0=second',
        headers={'Content-Type': 'application/x-www-form-urlencoded'})

    assert response.code == 200
    assert response.body == HOME_BODY.encode('utf-8')
    template.render.assert_called_once_with()
    exceptions.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('route', ['settings', 'path-kwargs/', 'path.args', 'request', 'current_user', 'unknown-page'])
async def test_non_callable_routes_render_page_fallback(http_client, base_url, home_render, monkeypatch, method, route):
    """Handler data attributes must use the same fallback as unknown routes."""
    template, exceptions = home_render
    fallback = Mock()
    fallback.render.return_value = '<main>Page fallback</main>'
    monkeypatch.setattr('medusa.server.web.core.base.PageTemplate', Mock(return_value=fallback))
    dispatch = Mock()
    assert not hasattr(Home, 'async_call')
    options = {'method': method}
    if method == 'POST':
        options['body'] = 'unused=value'

    response = await http_client.fetch(base_url + '/home/' + route, **options)

    assert response.code == 200
    assert response.body == b'<main>Page fallback</main>'
    fallback.render.assert_called_once_with()
    template.render.assert_not_called()
    dispatch.assert_not_called()
SHOW_ACTIONS = ['refreshShow', 'togglePause', 'deleteShow', 'updateShow', 'subtitleShow']


@pytest.fixture
def show_actions(monkeypatch, app_config):
    """Use real parsing and show lookup while observing all action side effects."""
    show = Mock(indexer=1, indexerid=123, slug='tvdb123', paused=False)
    show.name = 'Example'
    app_config('showList', [show])
    app_config('WEB_ROOT', '')
    app_config('CPU_PRESET', 'DISABLED')
    app_config('TRASH_REMOVE_SHOW', False)
    recent = [{'showSlug': 'tvdb123'}, {'showSlug': 'tvdb456'}]
    app_config('SHOWS_RECENT', recent)
    queue = Mock()
    app_config('show_queue_scheduler', Mock(action=queue))
    notifications = Mock()
    monkeypatch.setattr('medusa.server.web.home.handler.ui.notifications', notifications)
    return show, queue, notifications, recent


@pytest.mark.asyncio
@pytest.mark.parametrize('method', ['GET', 'POST'])
@pytest.mark.parametrize('action', SHOW_ACTIONS)
@pytest.mark.parametrize('slug, message', [
    (None, 'Invalid show ID'),
    ('', 'Invalid show ID'),
    ('undefined', 'Invalid show ID'),
    ('tvdb', 'Invalid show ID'),
    ('unknown123', 'Invalid show ID'),
    ('tvdb999', 'Unable to find the specified show (indexer 1, series 999)'),
])
async def test_show_action_rejects_invalid_or_missing_show(http_client, base_url, home_render, show_actions, method, action, slug, message):
    """Bad requests render an error without queueing work, modifying shows, or crashing."""
    from medusa import app as medusa_app

    template, exceptions = home_render
    show, queue, notifications, recent = show_actions
    query = '' if slug is None else '?showslug=' + slug
    options = {'method': method}
    if method == 'POST':
        options['body'] = ''

    response = await http_client.fetch(base_url + '/home/' + action + query, **options)

    assert response.code == 200
    template.render.assert_called_once_with(message=message, subject='Error', title='')
    exceptions.assert_not_called()
    assert queue.mock_calls == []
    assert notifications.mock_calls == []
    show.save_to_db.assert_not_called()
    assert show.paused is False
    assert medusa_app.SHOWS_RECENT == recent


@pytest.mark.asyncio
@pytest.mark.parametrize('action', SHOW_ACTIONS)
async def test_valid_show_action_preserves_behavior(http_client, base_url, home_render, show_actions, action):
    """Valid requests retain their queue operations, notifications, and redirects."""
    from medusa import app as medusa_app

    template, exceptions = home_render
    show, queue, notifications, recent = show_actions

    response = await http_client.fetch(
        base_url + '/home/' + action + '?showslug=tvdb123', follow_redirects=False, raise_error=False)

    if action == 'deleteShow':
        assert response.code == 200
        queue.removeShow.assert_called_once_with(show, False)
        notifications.message.assert_called_once_with('Example has been deleted (media untouched)')
        assert medusa_app.SHOWS_RECENT == [recent[1]]
    else:
        assert response.code == 302
        assert response.headers['Location'] == '/home/displayShow?showslug=tvdb123'
        assert medusa_app.SHOWS_RECENT == recent
        if action == 'refreshShow':
            queue.refreshShow.assert_called_once_with(show, force=True)
        elif action == 'togglePause':
            assert show.paused is True
            show.save_to_db.assert_called_once_with()
            notifications.message.assert_called_once_with('Example has been paused')
            assert queue.mock_calls == []
        elif action == 'updateShow':
            queue.updateShow.assert_called_once_with(show)
        else:
            queue.download_subtitles.assert_called_once_with(show)
    template.render.assert_not_called()
    exceptions.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('action', SHOW_ACTIONS)
async def test_show_action_rejects_duplicate_shows(http_client, base_url, home_render, show_actions, app_config, action):
    """Render a lookup error when the requested show is ambiguous."""
    template, exceptions = home_render
    show, queue, notifications, _ = show_actions
    app_config('showList', [show, Mock(indexer=1, indexerid=123)])

    response = await http_client.fetch(base_url + '/home/' + action + '?showslug=tvdb123', follow_redirects=False)

    assert response.code == 200
    template.render.assert_called_once_with(message='Multiple shows match (indexer 1, series 123)', subject='Error', title='')
    exceptions.assert_not_called()
    assert queue.mock_calls == []
    assert notifications.mock_calls == []


@pytest.mark.asyncio
async def test_rescan_queue_error_preserves_notification_and_redirect(http_client, base_url, home_render, show_actions):
    """A known queue rejection still notifies the user and returns to the existing show."""
    from medusa.helper.exceptions import CantRefreshShowException

    template, exceptions = home_render
    show, queue, notifications, _ = show_actions
    queue.refreshShow.side_effect = CantRefreshShowException('Already being rescanned', (1, 123))

    response = await http_client.fetch(
        base_url + '/home/refreshShow?showslug=tvdb123', follow_redirects=False, raise_error=False)

    assert response.code == 302
    assert response.headers['Location'] == '/home/displayShow?showslug=tvdb123'
    queue.refreshShow.assert_called_once_with(show, force=True)
    notifications.error.assert_called_once_with('Unable to rescan this show.', 'Already being rescanned (indexer 1, series 123)')
    template.render.assert_not_called()
    exceptions.assert_not_called()
