"""Bound Tornado worker bursts and stalled writes without changing its handshake."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from medusa import app, ws
from medusa.ws import handler
from medusa.ws.handler import WebSocketUIHandler

from tornado.httpclient import HTTPRequest
from tornado.testing import AsyncHTTPTestCase, gen_test
from tornado.web import Application, create_signed_value
from tornado.websocket import WebSocketHandler, websocket_connect


class Socket(WebSocketUIHandler):
    """Keep real queue behavior with a controlled transport."""

    def __init__(self):
        """Initialize transport recording without an HTTP request."""
        self.ws_connection = Mock()
        self.close_codes = []

    def close(self, code=None, reason=None):
        """Record the close handshake."""
        self.close_codes.append(code)


class TestOutbox(IsolatedAsyncioTestCase):
    """Exercise producer concurrency and completion accounting."""

    async def asyncTearDown(self):
        """Release every test connection and sender."""
        for client in list(handler.clients):
            client.on_close()
            await asyncio.gather(client._sender, return_exceptions=True)

    async def test_thread_burst_has_one_wakeup_and_bounded_storage(self):
        """Producers cannot fill the event loop with per-message callbacks."""
        socket = Socket()
        socket.open()
        socket.max_pending_messages = 32
        callbacks = []
        with patch.object(socket.loop, 'call_soon_threadsafe', callbacks.append):
            with ThreadPoolExecutor(max_workers=8) as pool:
                accepted = list(pool.map(lambda _: socket.enqueue_message('x' * 16), range(10000)))
        self.assertEqual(sum(accepted), 32)
        self.assertEqual(len(callbacks), 1)
        self.assertTrue(socket.closed)
        self.assertEqual(socket._close_code, 1013)
        self.assertFalse(socket.messages)
        self.assertEqual(socket._pending_bytes, 0)

    async def test_multibyte_budget(self):
        """Byte limits use UTF-8 size rather than character count."""
        socket = Socket()
        socket.open()
        socket.max_pending_bytes = 3
        self.assertTrue(socket.enqueue_message('é'))
        self.assertFalse(socket.enqueue_message('é'))
        self.assertEqual(socket._pending_bytes, 0)

    async def test_stalled_inflight_send_counts_and_times_out(self):
        """An in-flight write retains its budget until it finishes."""
        socket = Socket()
        socket.open()
        socket.send_timeout = 0.01
        entered = asyncio.Event()

        async def send(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        with patch.object(WebSocketHandler, 'write_message', send):
            self.assertTrue(socket.enqueue_message('payload'))
            await entered.wait()
            self.assertFalse(socket.messages)
            self.assertEqual(socket._pending_count, 1)
            self.assertEqual(socket._pending_bytes, 7)
            await asyncio.wait_for(socket._sender, 1)
        self.assertEqual(socket.close_codes, [1013])
        self.assertEqual(socket._pending_count, 0)

    async def test_fifo_success_releases_budget(self):
        """Text and binary payloads retain ordering and release capacity."""
        socket = Socket()
        socket.open()
        delivered = []
        done = asyncio.Event()

        async def send(_, message, binary=False):
            delivered.append((message, binary))
            if len(delivered) == 2:
                done.set()

        with patch.object(WebSocketHandler, 'write_message', send):
            socket.enqueue_message('text')
            socket.enqueue_message(b'bytes', binary=True)
            await done.wait()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        self.assertEqual(delivered, [('text', False), (b'bytes', True)])
        self.assertEqual(socket._pending_count, 0)
        self.assertEqual(socket._pending_bytes, 0)


class TestTornadoWebSocket(AsyncHTTPTestCase):
    """Exercise real Tornado cookies, handshake, and wire envelopes."""

    def get_app(self):
        """Mount the production handler on an isolated local test server."""
        return Application([(r'/ws/ui', WebSocketUIHandler)], cookie_secret='test-secret', login_url='/login')

    def setUp(self):
        """Isolate authentication state."""
        self.settings = patch.multiple(app, WEB_USERNAME='', WEB_PASSWORD='', SECURE_TOKEN='session')
        self.settings.start()
        super().setUp()

    def tearDown(self):
        """Restore global authentication settings."""
        super().tearDown()
        self.settings.stop()

    def url(self):
        """Return the socket endpoint."""
        return self.get_url('/ws/ui').replace('http:', 'ws:')

    @gen_test
    async def test_lazy_payload_shared_and_disconnect_cleanup(self):
        """Workers serialize once for all subscribed clients."""
        first = await websocket_connect(self.url())
        second = await websocket_connect(self.url())
        factory = Mock(return_value={'value': 42})
        self.assertTrue(ws.Message.lazy('update', factory).push())
        self.assertEqual(json.loads(await first.read_message()), {'event': 'update', 'data': {'value': 42}})
        self.assertEqual(json.loads(await second.read_message()), {'event': 'update', 'data': {'value': 42}})
        factory.assert_called_once_with()
        first.close()
        second.close()
        await asyncio.sleep(0.02)
        self.assertFalse(ws.has_clients())
        factory.reset_mock()
        self.assertFalse(ws.Message.lazy('update', factory).push())
        factory.assert_not_called()

    @gen_test
    async def test_signed_session_required(self):
        """Keep Tornado's authenticated upgrade and secure-cookie validation."""
        app.WEB_USERNAME, app.WEB_PASSWORD = 'user', 'password'
        with self.assertRaises(Exception):
            await websocket_connect(self.url())
        signed = create_signed_value('test-secret', 'session', 'user').decode()
        client = await websocket_connect(HTTPRequest(self.url(), headers={'Cookie': 'session=' + signed}))
        ws.Message('authenticated', True).push()
        self.assertEqual(json.loads(await client.read_message()), {'event': 'authenticated', 'data': True})
        client.close()
        await asyncio.sleep(0.02)
