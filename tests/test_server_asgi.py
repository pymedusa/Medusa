"""Transport contracts for the FastAPI migration."""

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse
from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from medusa import app
from tests.test_server_core import unix_socket_path  # noqa: F401
from medusa.server.core import AppWebServer
from medusa.server.http import Application
from medusa.server.security import require_browser_session
from medusa.server.static import OptionalStaticFiles
from medusa.server.web.core.authentication import LoginHandler, LogoutHandler
from medusa.ws.handler import WebSocketUIHandler, clients


@pytest.fixture
def application(monkeypatch, tmp_path):
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'secret')
    monkeypatch.setattr(app, 'API_KEY', 'api-key')
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(app, 'WEB_ROOT', '')
    index = tmp_path / 'index.html'
    index.write_text('private shell')
    application = Application(cookie_secret='test-secret', login_url='/login')
    application.mount('/files', OptionalStaticFiles(directory=str(tmp_path)))

    @application.get('/private/', dependencies=[Depends(require_browser_session)])
    def private_shell():
        return FileResponse(index)

    application.add_handlers('.*', [('/login', LoginHandler), ('/logout', LogoutHandler)])
    application.add_api_websocket_route('/ws/ui', WebSocketUIHandler.serve)
    return application


def test_login_logout_and_tampered_cookie(application):
    assert isinstance(application, FastAPI)
    with TestClient(application, follow_redirects=False) as client:
        assert client.get('/private/').status_code == 302
        assert client.post('/login', data={'username': 'alice', 'password': 'wrong'}).status_code == 302
        assert app.SECURE_TOKEN not in client.cookies
        response = client.post('/login', data={'username': 'alice', 'password': 'secret'})
        assert 'HttpOnly' in response.headers['set-cookie']
        assert client.get('/private/').text == 'private shell'
        cookie = client.cookies.get(app.SECURE_TOKEN)
        client.cookies.clear()
        client.cookies.set(app.SECURE_TOKEN, cookie + 'tampered')
        assert client.get('/private/').status_code == 302
        client.cookies.clear()
        client.post('/login', data={'username': 'alice', 'password': 'secret'})
        client.get('/logout')
        assert client.get('/private/').status_code == 302


def test_websocket_authentication_delivery_and_cleanup(application):
    with TestClient(application) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('/ws/ui'):
                pass
        client.post('/login', data={'username': 'alice', 'password': 'secret'}, follow_redirects=False)
        with client.websocket_connect('/ws/ui') as websocket:
            async def broadcast():
                clients[-1].write_message('hello')
            client.portal.call(broadcast)
            assert websocket.receive_text() == 'hello'
        assert clients == []


def test_static_ranges_head_and_traversal(application, tmp_path):
    with TestClient(application) as client:
        response = client.get('/files/index.html', headers={'Range': 'bytes=0-6'})
        assert response.status_code == 206
        assert response.text == 'private'
        assert client.head('/files/index.html').content == b''
        cached = client.get('/files/index.html', headers={'If-None-Match': response.headers['etag']})
        assert cached.status_code == 304
        assert cached.content == b''
        assert client.get('/files/missing').status_code == 404
        assert client.get('/files/%2e%2e/secret').status_code == 404
        outside = tmp_path.parent / 'outside.txt'
        outside.write_text('secret')
        (tmp_path / 'link').symlink_to(outside)
        assert client.get('/files/link').status_code == 404


def test_unix_listener_lifecycle(monkeypatch, unix_socket_path):
    """Uvicorn closes its Unix socket and removes only the owned path."""
    import threading
    import time
    import os
    server = AppWebServer.__new__(AppWebServer)
    threading.Thread.__init__(server, daemon=True)
    server.options = {'port': 0, 'unix_socket': unix_socket_path}
    server.server = None
    server._unix_socket_stat = None
    server.enable_https = False
    server.app = Application([])
    server.start()
    try:
        deadline = time.monotonic() + 5
        while server.server is None or not server.server.started:
            assert server.is_alive() and time.monotonic() < deadline
            time.sleep(0.01)
        import httpx
        with httpx.Client(transport=httpx.HTTPTransport(uds=unix_socket_path)) as client:
            assert client.get('http://localhost/missing').status_code == 404
    finally:
        server.shutDown()
        server.join(timeout=5)
    assert not server.is_alive()
    assert not os.path.exists(unix_socket_path)


def test_complete_application_route_precedence_and_web_root(monkeypatch, tmp_path):
    monkeypatch.setattr(app, 'CACHE_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'WEB_ROOT', '')
    monkeypatch.setattr(app, 'WEB_USERNAME', '')
    monkeypatch.setattr(app, 'WEB_PASSWORD', '')
    monkeypatch.setattr(app, 'ROOT_DIRS', [])
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'THEME_NAME', 'slim')
    theme = tmp_path / app.THEME_NAME
    (theme / 'assets' / 'css').mkdir(parents=True)
    (theme / 'assets' / 'css' / 'app.css').write_text('body {}')
    options = dict(data_root=str(tmp_path), web_root='/medusa', enable_https=False,
                   https_cert='', https_key='')
    first, second = AppWebServer(options.copy()), AppWebServer(options.copy())
    assert [r.regex.pattern for r in first.app.handler_routes] == [r.regex.pattern for r in second.app.handler_routes]
    with TestClient(second.app, follow_redirects=False) as client:
        response = client.get('/medusa/api/v2/series', headers={'X-Api-Key': app.API_KEY})
        assert response.status_code == 200
        assert response.json() == []
        assert client.get('/medusa/css/app.css').text == 'body {}'
        assert client.get('/medusa/api/v2/missing', headers={'X-Api-Key': app.API_KEY}).status_code == 404
        assert client.get('/medusa/getkey').json()['success']
        assert client.get('/medusa/login').status_code == 302


def test_native_static_mounts_follow_theme_changes(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from medusa.config import change_theme
    from medusa.server.static import mount_static
    monkeypatch.setattr(app, 'DATA_ROOT', str(tmp_path))
    monkeypatch.setattr(app, 'THEME_NAME', 'slim')
    monkeypatch.setattr(app, 'THEME_DATA_ROOT', str(tmp_path / 'slim'))
    monkeypatch.setattr(app, 'CACHE_DIR', str(tmp_path / 'cache'))
    for name in ('slim', 'dark'):
        css = tmp_path / name / 'assets' / 'css'
        css.mkdir(parents=True)
        (css / 'app.css').write_text(name)
    application = Application()
    mount_static(application, '/medusa', None)
    monkeypatch.setattr(app, 'instance', SimpleNamespace(web_server=SimpleNamespace(app=application)))
    with TestClient(application) as client:
        assert client.get('/medusa/css/app.css').text == 'slim'
        assert client.get('/medusa/cache/images/missing.jpg').status_code == 404
        assert client.get('/medusa/videos/missing.mp4').status_code == 404
        assert change_theme('dark')
        assert client.get('/medusa/css/app.css').text == 'dark'
        assert client.get('/medusa/css/%2e%2e/%2e%2e/secret').status_code == 404
