# coding=utf-8
"""Exercise proxy headers through Medusa's real HTTP server startup."""

import asyncio
import json
import os

from medusa import app
from medusa.server import core
from medusa.server.api.v2 import auth
from medusa.server.web.core import authentication

from mock.mock import Mock

import pytest

import tornado
from tornado.httpclient import AsyncHTTPClient
from tornado.ioloop import IOLoop
from tornado.netutil import bind_sockets
from tornado.web import Application, RequestHandler


class ClientAddressHandler(RequestHandler):
    """Expose the address seen by request handlers."""

    def get(self):
        """Return the resolved client address."""
        self.write({'ip': self.request.remote_ip})


@pytest.mark.parametrize('enable_https', [False, True])
@pytest.mark.parametrize('handle_reverse_proxy', [False, True])
def test_proxy_client_ip_and_failed_login_logs(monkeypatch, enable_https, handle_reverse_proxy):
    """Only enabled proxy handling uses forwarded addresses, including login logs."""
    monkeypatch.setattr(app, 'HANDLE_REVERSE_PROXY', handle_reverse_proxy)
    monkeypatch.setattr(app, 'WEB_USERNAME', 'alice')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'correct-password')
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', False)
    monkeypatch.setattr(app, 'WEB_ROOT', '')
    api_log = Mock()
    web_log = Mock()
    monkeypatch.setattr(auth, 'log', api_log)
    monkeypatch.setattr(authentication.logger, 'log', web_log)

    # Run production startup on an ephemeral port without blocking in IOLoop.start.
    sockets = bind_sockets(0, address='127.0.0.1')
    port = sockets[0].getsockname()[1]
    monkeypatch.setattr(core.HTTPServer, 'listen', lambda server, *args: server.add_sockets(sockets))
    monkeypatch.setattr(core, 'IOLoop', Mock())
    server = core.AppWebServer.__new__(core.AppWebServer)
    server.server = None
    server.options = {'port': port, 'host': '127.0.0.1', 'theme_path': ''}
    server.enable_https = enable_https
    cert_dir = os.path.join(os.path.dirname(tornado.__file__), 'test')
    server.https_cert = os.path.join(cert_dir, 'test.crt')
    server.https_key = os.path.join(cert_dir, 'test.key')
    server.app = Application([
        (r'/address', ClientAddressHandler),
        (r'/authenticate', auth.AuthHandler),
        (r'/login', authentication.LoginHandler),
    ])
    scheme = 'https' if enable_https else 'http'
    base_url = '{0}://127.0.0.1:{1}'.format(scheme, port)

    async def check_requests():
        client = AsyncHTTPClient(force_instance=True)
        try:
            for headers, forwarded_ip in [
                ({'X-Forwarded-For': '203.0.113.42'}, '203.0.113.42'),
                ({'X-Real-IP': '203.0.113.43'}, '203.0.113.43'),
                ({'X-Forwarded-For': 'not-an-ip'}, '127.0.0.1'),
                ({}, '127.0.0.1'),
            ]:
                expected = forwarded_ip if handle_reverse_proxy else '127.0.0.1'
                response = await client.fetch(base_url + '/address', headers=headers, validate_cert=False)
                assert json.loads(response.body)['ip'] == expected

                response = await client.fetch(
                    base_url + '/authenticate', method='POST',
                    headers=dict(headers, **{'Content-Type': 'application/json'}),
                    body=json.dumps({'username': 'alice', 'password': 'wrong-password'}),
                    validate_cert=False, raise_error=False,
                )
                assert response.code == 401
                assert api_log.warning.call_args[0][1]['ip'] == expected

                response = await client.fetch(
                    base_url + '/login', method='POST', headers=headers,
                    body='username=alice&password=wrong-password', follow_redirects=False,
                    validate_cert=False, raise_error=False,
                )
                assert response.code == 302
                assert web_log.call_args[0][0].endswith('from IP: ' + expected)
        finally:
            client.close()

    try:
        previous_loop = asyncio.get_event_loop()
    except RuntimeError:
        previous_loop = None
    loop = None
    try:
        server.run()
        loop = IOLoop.current()
        loop.run_sync(check_requests)
    finally:
        if server.server is not None:
            server.server.stop()
            if loop is not None:
                loop.run_sync(server.server.close_all_connections)
        for sock in sockets:
            sock.close()
        if loop is not None:
            loop.close(all_fds=True)
        asyncio.set_event_loop(previous_loop)
