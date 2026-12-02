"""Exercise proxy headers through the production Uvicorn server."""
from pathlib import Path
import socket
import time
from unittest.mock import Mock

import httpx
import pytest

from medusa import app
from medusa.server import core
from medusa.server.api.v2 import auth
from medusa.server.http import Application, RequestHandler
from medusa.server.web.core import authentication


class ClientAddressHandler(RequestHandler):
    def get(self):
        self.write({'ip': self.request.remote_ip})


@pytest.mark.parametrize('enable_https', [False, True])
@pytest.mark.parametrize('handle_reverse_proxy', [False, True])
def test_proxy_client_ip_and_failed_login_logs(monkeypatch, handle_reverse_proxy, enable_https):
    monkeypatch.setattr(app, 'HANDLE_REVERSE_PROXY', handle_reverse_proxy)
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'correct-password')
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(app, 'WEB_ROOT', '')
    api_log, web_log = Mock(), Mock()
    monkeypatch.setattr(auth, 'log', api_log)
    monkeypatch.setattr(authentication.logger, 'log', web_log)
    listener = socket.create_server(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    monkeypatch.setattr(core.socket, 'create_server', lambda *a, **kw: listener)
    server = core.AppWebServer.__new__(core.AppWebServer)
    import threading
    threading.Thread.__init__(server, daemon=True)
    server.server = None
    server.options = {'port': port, 'host': '127.0.0.1', 'theme_path': ''}
    server.enable_https = enable_https
    cert_dir = Path(__file__).parent / 'fixtures' / 'tls'
    server.https_cert = str(cert_dir / 'test.crt')
    server.https_key = str(cert_dir / 'test.key')
    server.app = Application()
    from medusa.server.api.v2.routing import create_api_router
    server.app.include_router(create_api_router([auth.AuthHandler], '/api/v2'))
    server.app.add_handlers('.*', [
        (r'/address', ClientAddressHandler),
        (r'/login', authentication.LoginHandler),
    ])
    server.start()
    try:
        deadline = time.monotonic() + 5
        while server.server is None or not server.server.started:
            assert server.is_alive() and time.monotonic() < deadline
            time.sleep(0.01)
        scheme = 'https' if enable_https else 'http'
        with httpx.Client(base_url=scheme + '://127.0.0.1:' + str(port), verify=False) as client:
            for headers, forwarded_ip in [
                ({'X-Forwarded-For': '203.0.113.42'}, '203.0.113.42'),
                ({'X-Real-IP': '203.0.113.43'}, '203.0.113.43'),
                ({'X-Forwarded-For': 'not-an-ip'}, '127.0.0.1'),
                ({}, '127.0.0.1'),
            ]:
                expected = forwarded_ip if handle_reverse_proxy else '127.0.0.1'
                assert client.get('/address', headers=headers).json()['ip'] == expected
                response = client.post('/api/v2/authenticate', headers=headers,
                                       json={'username': 'alice', 'password': 'wrong-password'})
                assert response.status_code == 401
                assert api_log.warning.call_args[0][1]['ip'] == expected
                response = client.post('/login', headers=headers,
                                       data={'username': 'alice', 'password': 'wrong-password'})
                assert response.status_code == 302
                assert web_log.call_args[0][0].endswith('from IP: ' + expected)
    finally:
        server.shutDown()
        server.join(timeout=5)
        listener.close()
    assert not server.is_alive()
