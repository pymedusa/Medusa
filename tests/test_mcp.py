# coding=utf-8
"""Exercise MCP over HTTP, including opt-in and authentication boundaries."""

import json
from types import SimpleNamespace
from unittest.mock import patch

from medusa import app
from medusa.server.mcp import MCPHandler, PROTOCOL_VERSION

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application


class TestMCP(AsyncHTTPTestCase):
    """Run the real handler against a small library."""

    def get_app(self):
        """Mount beneath a web root, just like the application."""
        return Application([(r'/medusa/mcp/?', MCPHandler)])

    def setUp(self):
        """Isolate application settings and library state."""
        super().setUp()
        self.settings = patch.multiple(app, MCP_ENABLED=True, API_KEY='test-secret', showList=[
            SimpleNamespace(name='Beta', indexer=1, series_id=2, paused=True,
                            status='Ended', network='B', location='/private/library'),
            SimpleNamespace(name='Alpha', indexer=1, series_id=1, paused=False,
                            status='Continuing', network='A', location='/private/library'),
        ])
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def rpc(self, message, **headers):
        """Send an authenticated MCP request."""
        defaults = {'Authorization': 'Bearer test-secret', 'Content-Type': 'application/json',
                    'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': PROTOCOL_VERSION}
        defaults.update(headers)
        return self.fetch('/medusa/mcp', method='POST', headers=defaults, body=json.dumps(message))

    def request(self, method, params=None):
        """Decode a successful JSON-RPC exchange."""
        response = self.rpc({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})
        assert response.code == 200
        return json.loads(response.body)

    def test_lifecycle(self):
        """Negotiate a supported version and accept initialized notifications."""
        result = self.request('initialize', {'protocolVersion': 'future-version', 'capabilities': {},
                                             'clientInfo': {'name': 'test', 'version': '1'}})['result']
        assert result['protocolVersion'] == PROTOCOL_VERSION
        assert result['capabilities'] == {'tools': {}}
        response = self.rpc({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        assert response.code == 202
        assert response.body == b''
        assert self.request('ping')['result'] == {}
        assert len(self.request('tools/list')['result']['tools']) == 2

    def test_library_tools(self):
        """Return summary counts, stable pages, and case-insensitive filtering."""
        summary = self.request('tools/call', {'name': 'library_summary'})['result']
        assert summary['structuredContent'] == {'shows': 2, 'paused': 1}
        result = self.request('tools/call', {'name': 'list_shows', 'arguments': {'limit': 1}})['result']
        page = result['structuredContent']
        assert page['shows'][0]['name'] == 'Alpha'
        assert page['nextOffset'] == 1
        assert 'location' not in result['content'][0]['text']
        assert json.loads(result['content'][0]['text']) == page
        page = self.request('tools/call', {'name': 'list_shows', 'arguments': {'offset': 1}})['result']['structuredContent']
        assert page['shows'][0]['name'] == 'Beta'
        assert page['nextOffset'] is None
        page = self.request('tools/call', {'name': 'list_shows', 'arguments': {'query': 'ALP'}})['result']['structuredContent']
        assert page['total'] == 1

    def test_disabled(self):
        """Deny even authenticated access unless explicitly enabled."""
        with patch.object(app, 'MCP_ENABLED', False):
            assert self.rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}).code == 404

    def test_authentication_and_origin(self):
        """Reject missing/wrong keys and cross-origin browser calls."""
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        for token in ('', 'Bearer wrong', 'Basic test-secret', 'Bearer ü'):
            response = self.rpc(message, Authorization=token)
            assert response.code == 401
            assert response.headers['WWW-Authenticate'] == 'Bearer'
            assert response.headers['Cache-Control'] == 'no-store'
        with patch.object(app, 'API_KEY', ''):
            assert self.rpc(message).code == 401
        assert self.rpc(message, Origin='https://evil.example').code == 403
        assert self.rpc(message, Origin='null').code == 403
        assert self.rpc(message, Origin=self.get_url('').rstrip('/')).code == 200

    def test_invalid_messages(self):
        """Malformed envelopes and arguments produce bounded protocol errors."""
        for message in ([], None, {}, {'jsonrpc': '1.0', 'method': 'ping', 'id': 1},
                        {'jsonrpc': '2.0', 'method': 'ping', 'id': True}):
            assert json.loads(self.rpc(message).body)['error']['code'] == -32600
        assert self.request('unknown')['error']['code'] == -32601
        assert self.request('initialize')['error']['code'] == -32602
        for arguments in ([], {'limit': True}, {'limit': 101}, {'offset': -1}, {'query': 123}, {'secret': True}):
            assert self.request('tools/call', {'name': 'list_shows', 'arguments': arguments})['error']['code'] == -32602
        assert self.request('tools/call', {'name': 'delete_show'})['error']['code'] == -32602

    def test_transport(self):
        """Enforce HTTP media types, version, size, and unsupported streaming."""
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}
        assert self.rpc(message, **{'MCP-Protocol-Version': 'invalid'}).code == 400
        assert self.rpc(message, **{'Content-Type': 'text/plain'}).code == 415
        assert self.rpc(message, Accept='text/html').code == 406
        assert self.rpc(dict(message, padding='x' * 65536)).code == 413
        response = self.fetch('/medusa/mcp', headers={'Authorization': 'Bearer test-secret'})
        assert response.code == 405
        assert response.headers['Allow'] == 'POST'
        response = self.fetch('/medusa/mcp', method='POST', body='{', headers={
            'Authorization': 'Bearer test-secret', 'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
        })
        assert json.loads(response.body)['error']['code'] == -32700
