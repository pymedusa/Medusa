# coding=utf-8
"""Tornado WebSocket connections and thread-safe UI notification delivery."""

import asyncio
import logging
import threading
from collections import deque

from medusa import app
from medusa.logger.adapters.style import BraceAdapter

from tornado.web import authenticated
from tornado.websocket import WebSocketClosedError, WebSocketHandler


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

clients = []
backlogged_msgs = []
_clients_lock = threading.Lock()


def has_clients():
    """Whether a live UI connection can currently receive an update."""
    with _clients_lock:
        return any(not client.closed for client in clients)


def broadcast_lazy(make_message):
    """Serialize once for a subscriber snapshot, or skip the work entirely."""
    with _clients_lock:
        connected = tuple(client for client in clients if not client.closed)
    if not connected:
        return False
    message = make_message()
    for client in connected:
        client.enqueue_message(message)
    return True


def broadcast(message):
    """Schedule a pre-serialized notification from any application worker thread."""
    return broadcast_lazy(lambda: message)


class WebSocketUIHandler(WebSocketHandler):
    """Deliver bounded notifications on the owning Tornado event loop."""

    max_pending_messages = 256
    max_pending_bytes = 2 * 1024 * 1024
    send_timeout = 10.0
    close_timeout = 1.0

    def open(self, *args, **kwargs):
        """Create a bounded outbox owned by this connection and its event loop."""
        self.loop = asyncio.get_running_loop()
        self.messages = deque()
        self.closed = False
        self._buffer_lock = threading.Lock()
        self._pending_count = 0
        self._pending_bytes = 0
        self._wake_pending = False
        self._available = asyncio.Event()
        self._close_code = 1000

        self._close_handle = None
        with _clients_lock:
            clients.append(self)
        self._sender = self.loop.create_task(self._send_messages())
        pending = list(backlogged_msgs)
        backlogged_msgs.clear()
        for message in pending:
            self.enqueue_message(message)

    def check_origin(self, origin):
        """Allow alternate origins."""
        return True

    def get_current_user(self):
        """Overwrite the RequestHandlers method."""
        if app.WEB_USERNAME and app.WEB_PASSWORD:
            return self.get_secure_cookie(app.SECURE_TOKEN)
        return True

    @authenticated
    def get(self, *args, **kwargs):
        """Get function, to add the authenticated decorator to it."""
        return super(WebSocketUIHandler, self).get(*args, **kwargs)

    def enqueue_message(self, message, binary=False):
        """Bound messages before scheduling at most one pending loop wakeup."""
        size = len(message) if binary else len(message.encode('utf-8'))
        with self._buffer_lock:
            if self.closed or self.loop.is_closed():
                return False
            if (self._pending_count >= self.max_pending_messages
                    or size > self.max_pending_bytes - self._pending_bytes):
                self._stop_locked(1013)
                accepted = False
            else:
                self.messages.append((message, binary, size))
                # Include the in-flight send until it completes, not just the deque.
                self._pending_count += 1
                self._pending_bytes += size
                accepted = True
            if not self._wake_pending:
                self._wake_pending = True
                try:
                    self.loop.call_soon_threadsafe(self._notify)
                except RuntimeError:
                    self._stop_locked(1001)
                    return False
            return accepted

    def _notify(self):
        with self._buffer_lock:
            self._wake_pending = False
        self._available.set()

    def _stop_locked(self, code):
        self.closed = True
        self._close_code = code
        self.messages.clear()
        self._pending_count = 0
        self._pending_bytes = 0

    async def _next_message(self):
        while True:
            with self._buffer_lock:
                if self.closed:
                    return None
                if self.messages:
                    return self.messages.popleft()
                self._available.clear()
            await self._available.wait()

    async def _send_messages(self):
        try:
            while True:
                pending = await self._next_message()
                if pending is None:
                    break
                message, binary, size = pending
                await asyncio.wait_for(super().write_message(message, binary=binary), timeout=self.send_timeout)
                with self._buffer_lock:
                    if not self.closed:
                        self._pending_count -= 1
                        self._pending_bytes -= size
        except (asyncio.TimeoutError, WebSocketClosedError, RuntimeError, OSError):
            with self._buffer_lock:
                self._stop_locked(1013)
        finally:
            with self._buffer_lock:
                self._stop_locked(self._close_code)
            if self.ws_connection is not None:
                self.close(code=self._close_code)
                self._close_handle = self.loop.call_later(self.close_timeout, self._abort_connection)

    def _abort_connection(self):
        """Release a transport whose peer does not finish the close handshake."""
        if self.ws_connection is not None:
            self.ws_connection.stream.close()

    def on_close(self):
        """Release queued payloads, registration, and the sender task."""
        if not hasattr(self, '_buffer_lock'):
            return
        with self._buffer_lock:
            self._stop_locked(self._close_code)
        with _clients_lock:
            if self in clients:
                clients.remove(self)
        if self._close_handle is not None:
            self._close_handle.cancel()
        self._sender.cancel()

    def on_message(self, message):
        """Received a message from the client."""
        log.debug('WebSocket received message from {client}: {message}',
                  {'client': self.request.remote_ip, 'message': message})

    def data_received(self, chunk):
        """Received a streamed data chunk from the client."""
        super(WebSocketUIHandler, self).data_received(chunk)

    def __repr__(self):
        """Client representation."""
        return '<{name} Client: {ip}>'.format(
            name=type(self).__name__, ip=self.request.remote_ip)
