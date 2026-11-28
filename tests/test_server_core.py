# coding=utf-8
"""Tests for the Medusa web server."""
from __future__ import unicode_literals

import errno
import os
import socket
import stat
import tempfile

from medusa.server import core

from mock.mock import MagicMock, Mock

import pytest


@pytest.fixture
def unix_socket_path():
    # macOS limits Unix socket paths to 104 bytes, which pytest's temp path can exceed.
    with tempfile.TemporaryDirectory(prefix='medusa-', dir='/tmp') as socket_dir:
        yield os.path.join(socket_dir, 'medusa.sock')


def test_bind_unix_socket_rejects_unsupported_platform(monkeypatch):
    monkeypatch.delattr(core.socket, 'AF_UNIX', raising=False)

    with pytest.raises(RuntimeError, match='not supported'):
        core._bind_unix_socket('/tmp/medusa.sock')


def test_remove_stale_unix_socket_preserves_regular_file(tmpdir):
    path = str(tmpdir.ensure('medusa.sock'))

    with pytest.raises(ValueError, match='is not a socket'):
        core._remove_stale_unix_socket(path)

    assert os.path.isfile(path)


def test_remove_stale_unix_socket_preserves_socket_on_unexpected_error(monkeypatch):
    path_stat = Mock(st_mode=stat.S_IFSOCK)
    probe = MagicMock()
    probe.__enter__.return_value = probe
    probe.connect.side_effect = OSError(errno.EACCES, 'Permission denied')
    unlink = Mock()

    monkeypatch.setattr(core.os, 'stat', Mock(return_value=path_stat))
    monkeypatch.setattr(core.socket, 'AF_UNIX', 1, raising=False)
    monkeypatch.setattr(core.socket, 'socket', Mock(return_value=probe))
    monkeypatch.setattr(core.os, 'unlink', unlink)

    with pytest.raises(OSError) as error:
        core._remove_stale_unix_socket('/tmp/medusa.sock')

    assert error.value.errno == errno.EACCES
    unlink.assert_not_called()


def test_remove_stale_unix_socket_removes_refused_socket(monkeypatch):
    path_stat = Mock(st_mode=stat.S_IFSOCK)
    probe = MagicMock()
    probe.__enter__.return_value = probe
    probe.connect.side_effect = OSError(errno.ECONNREFUSED, 'Connection refused')
    unlink = Mock()

    monkeypatch.setattr(core.os, 'stat', Mock(return_value=path_stat))
    monkeypatch.setattr(core.socket, 'AF_UNIX', 1, raising=False)
    monkeypatch.setattr(core.socket, 'socket', Mock(return_value=probe))
    monkeypatch.setattr(core.os, 'unlink', unlink)

    core._remove_stale_unix_socket('/tmp/medusa.sock')

    unlink.assert_called_once_with('/tmp/medusa.sock')


def test_remove_stale_unix_socket_preserves_active_socket(monkeypatch):
    path_stat = Mock(st_mode=stat.S_IFSOCK)
    probe = MagicMock()
    probe.__enter__.return_value = probe
    unlink = Mock()

    monkeypatch.setattr(core.os, 'stat', Mock(return_value=path_stat))
    monkeypatch.setattr(core.socket, 'AF_UNIX', 1, raising=False)
    monkeypatch.setattr(core.socket, 'socket', Mock(return_value=probe))
    monkeypatch.setattr(core.os, 'unlink', unlink)

    with pytest.raises(OSError) as error:
        core._remove_stale_unix_socket('/tmp/medusa.sock')

    assert error.value.errno == errno.EADDRINUSE
    unlink.assert_not_called()


def test_remove_owned_unix_socket_preserves_replacement_file(tmpdir):
    path = str(tmpdir.ensure('medusa.sock'))

    core._remove_owned_unix_socket(path, os.stat(path))

    assert os.path.isfile(path)


@pytest.mark.skipif(not hasattr(socket, 'AF_UNIX'), reason='Unix sockets are not supported')
def test_remove_stale_unix_socket(unix_socket_path):
    path = unix_socket_path
    stale_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale_socket.bind(path)
    stale_socket.close()

    core._remove_stale_unix_socket(path)

    assert not os.path.exists(path)


@pytest.mark.skipif(not hasattr(socket, 'AF_UNIX'), reason='Unix sockets are not supported')
def test_remove_stale_unix_socket_preserves_real_active_socket(unix_socket_path):
    path = unix_socket_path
    active_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    active_socket.bind(path)
    active_socket.listen(1)

    try:
        with pytest.raises(OSError) as error:
            core._remove_stale_unix_socket(path)

        assert error.value.errno == errno.EADDRINUSE
        assert os.path.exists(path)
    finally:
        active_socket.close()
        if os.path.exists(path):
            os.unlink(path)


@pytest.fixture
def asgi_server_options(tmp_path, monkeypatch):
    """Minimal server configuration without starting background media jobs."""
    from medusa import app
    monkeypatch.setattr(app, 'THEME_NAME', 'dark')
    monkeypatch.setattr(app, 'WEB_ROOT', '')
    monkeypatch.setattr(app, 'ROOT_DIRS', [])
    monkeypatch.setattr(app, 'CACHE_DIR', str(tmp_path / 'cache'))
    monkeypatch.setattr(app, 'WEB_COOKIE_SECRET', 'test-cookie-secret')
    monkeypatch.setattr(app, 'API_KEY', 'test-api-key')
    monkeypatch.setattr(app, 'WEB_USE_GZIP', True)
    monkeypatch.setattr(app, 'HANDLE_REVERSE_PROXY', False)
    return {'data_root': str(tmp_path), 'port': 0, 'host': '127.0.0.1',
            'enable_https': False, 'https_cert': '', 'https_key': ''}


def _wait_for_server(server):
    import time
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if server.server is not None and server.server.started:
            return
        if not server.is_alive():
            pytest.fail('Server stopped before accepting connections')
        time.sleep(0.01)
    pytest.fail('Server did not start within five seconds')


def test_fastapi_tcp_startup_and_graceful_shutdown(asgi_server_options):
    import httpx
    with socket.socket() as available:
        available.bind(('127.0.0.1', 0))
        asgi_server_options['port'] = available.getsockname()[1]
    server = core.AppWebServer(asgi_server_options)
    server.start()
    try:
        _wait_for_server(server)
        response = httpx.get('http://127.0.0.1:{}/openapi.json'.format(
            asgi_server_options['port']), trust_env=False)
        assert response.status_code == 200
        assert '/api/v2/series/{series_slug}' in response.json()['paths']
        assert response.headers['server'] == 'uvicorn'
    finally:
        server.shutDown()
    assert not server.is_alive()


@pytest.mark.skipif(not hasattr(socket, 'AF_UNIX'), reason='Unix sockets are not supported')
def test_fastapi_unix_socket_lifecycle(asgi_server_options, unix_socket_path):
    import httpx
    asgi_server_options['unix_socket'] = unix_socket_path
    server = core.AppWebServer(asgi_server_options)
    server.start()
    try:
        _wait_for_server(server)
        with httpx.Client(transport=httpx.HTTPTransport(uds=unix_socket_path),
                          base_url='http://localhost') as client:
            assert client.get('/openapi.json').status_code == 200
        assert stat.S_IMODE(os.stat(unix_socket_path).st_mode) == 0o660
    finally:
        server.shutDown()
    assert not server.is_alive()
    assert not os.path.exists(unix_socket_path)


def test_native_cors_preflight_and_auth_error_headers(asgi_server_options, monkeypatch):
    from fastapi.testclient import TestClient
    from medusa import app
    monkeypatch.setattr(app, 'APP_VERSION', 'test-version')
    server = core.AppWebServer(asgi_server_options)
    with TestClient(server.app) as client:
        preflight = client.options('/api/v2/series', headers={
            'Origin': 'https://client.example',
            'Access-Control-Request-Method': 'PATCH',
            'Access-Control-Request-Headers': 'X-Auth,Content-Type',
        })
        assert preflight.status_code == 200
        assert preflight.headers['Access-Control-Allow-Origin'] == '*'
        assert 'PATCH' in preflight.headers['Access-Control-Allow-Methods']
        assert preflight.headers['X-Medusa-Server'] == 'test-version'
        unauthorized = client.get('/api/v2/series', headers={'Origin': 'https://client.example'})
        assert unauthorized.status_code == 401
        assert unauthorized.headers['Access-Control-Allow-Origin'] == '*'
        assert 'Link' in unauthorized.headers['Access-Control-Expose-Headers']
        assert unauthorized.headers['X-Medusa-Server'] == 'test-version'


def test_occupied_port_reports_startup_failure(asgi_server_options):
    """Binding errors reach the caller without killing the process."""
    with socket.socket() as occupied:
        occupied.bind(('127.0.0.1', 0))
        occupied.listen(1)
        asgi_server_options['port'] = occupied.getsockname()[1]
        server = core.AppWebServer(asgi_server_options)
        server.start()
        try:
            with pytest.raises(RuntimeError, match='Could not start'):
                server.wait_until_ready()
            assert isinstance(server.startup_error, OSError)
        finally:
            server.shutDown()
        assert not server.is_alive()


@pytest.mark.skipif(not socket.has_ipv6, reason='IPv6 is unavailable')
def test_ipv6_wildcard_listener(asgi_server_options, monkeypatch):
    from medusa import app
    import httpx
    monkeypatch.setattr(app, 'WEB_IPV6', True)
    asgi_server_options['host'] = ''
    with socket.socket(socket.AF_INET6) as available:
        try:
            available.bind(('::1', 0))
        except OSError:
            pytest.skip('IPv6 loopback is unavailable')
        asgi_server_options['port'] = available.getsockname()[1]
    server = core.AppWebServer(asgi_server_options)
    server.start()
    try:
        server.wait_until_ready()
        response = httpx.get('http://[::1]:{}/openapi.json'.format(
            asgi_server_options['port']), trust_env=False)
        assert response.status_code == 200
    finally:
        server.shutDown()
    assert not server.is_alive()


@pytest.mark.parametrize('web_root', ['', '/medusa'])
def test_packaged_react_assets_and_legacy_frontend(asgi_server_options, tmp_path, monkeypatch,
                                                   web_root):
    from fastapi.testclient import TestClient
    from medusa import app
    assets = tmp_path / 'static' / 'web' / 'assets'
    assets.mkdir(parents=True)
    (assets / 'app.js').write_text('window.medusa = true;')
    (assets.parent / 'index.html').write_text(
        '<html lang="en"><head><script src="./assets/app.js"></script></head>'
        '<body><div id="root"></div></body></html>')
    monkeypatch.setattr(app, 'PROG_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'WEB_USERNAME', '')
    monkeypatch.setattr(app, 'WEB_PASSWORD', '')
    asgi_server_options['web_root'] = web_root
    server = core.AppWebServer(asgi_server_options)
    with TestClient(server.app) as client:
        asset = client.get(web_root + '/react/assets/app.js')
        assert asset.status_code == 200
        assert asset.text == 'window.medusa = true;'
        for path in ('/vue', '/vue/', '/vue/home'):
            page = client.get(web_root + path)
            assert page.status_code == 200
            assert web_root + '/react/assets/app.js' in page.text
            assert 'dist/build.js' not in page.text
        monkeypatch.setattr(app, 'WEB_USERNAME', 'admin')
        monkeypatch.setattr(app, 'WEB_PASSWORD', 'secret')
        unauthorized = client.get(web_root + '/vue', follow_redirects=False)
        assert unauthorized.status_code == 302
        assert unauthorized.headers['location'].startswith(web_root + '/login/')


@pytest.mark.parametrize('web_root', ['', '/medusa'])
def test_app_owned_routes_preserve_dependency_overrides_and_aliases(asgi_server_options,
                                                                   monkeypatch, web_root):
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    from medusa.server.api.v2 import stats
    from medusa.server.api.v2.base import require_api_auth
    from medusa.server.web.core.authentication import require_web_user
    expected = {'episodes': {'downloaded': 12, 'snatched': 2, 'total': 20},
                'shows': {'active': 3, 'total': 4}}
    monkeypatch.setattr(stats, 'overall_stats', lambda: expected)
    asgi_server_options['web_root'] = web_root
    server = core.AppWebServer(asgi_server_options)
    calls = []

    def authorized():
        calls.append(True)

    def forbidden():
        raise HTTPException(status_code=403)

    with TestClient(server.app) as client:
        assert client.get(web_root + '/api/v2/stats/').status_code == 401
        server.app.dependency_overrides[require_api_auth] = authorized
        for path in ('/api/v2/stats', '/api/v2/stats/', '/api/v2/stats/overall'):
            response = client.get(web_root + path)
            assert response.status_code == 200
            assert response.json() == expected
        assert len(calls) == 3
        # Body validation is still FastAPI's responsibility on aliases.
        response = client.post(web_root + '/api/v2/series/', json=[], follow_redirects=False)
        assert response.status_code == 422
        server.app.dependency_overrides[require_web_user] = forbidden
        for path in ('/robots_txt', '/robots.txt/', '/robots-txt'):
            assert client.get(web_root + path).status_code == 403
        schema = client.get(web_root + '/openapi.json').json()
        assert web_root + '/api/v2/stats' in schema['paths']
        assert web_root + '/api/v2/stats/' not in schema['paths']
