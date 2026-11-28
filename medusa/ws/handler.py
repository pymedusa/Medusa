# coding=utf-8
"""ASGI WebSocket connections and thread-safe UI notification delivery."""

import asyncio
import contextlib
import logging
import threading
from collections import deque

from medusa import app
from medusa.logger.adapters.style import BraceAdapter

from starlette.websockets import WebSocket, WebSocketDisconnect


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
        client.write_message(message)
    return True


def broadcast(message):
    """Schedule a pre-serialized notification from any application worker thread."""
    return broadcast_lazy(lambda: message)


class WebSocketUIHandler:
    """Keep each connection's I/O on its owning ASGI event loop."""

    max_pending_messages = 256
    max_pending_bytes = 2 * 1024 * 1024
    send_timeout = 10.0
    close_timeout = 1.0

    def __init__(self, websocket):
        """Create a bounded outbox owned by this connection and its event loop."""
        self.websocket = websocket
        self.loop = asyncio.get_running_loop()
        self.messages = deque()
        self.closed = False
        self._buffer_lock = threading.Lock()
        self._pending_count = 0
        self._pending_bytes = 0
        self._wake_pending = False
        self._available = asyncio.Event()
        self._close_code = 1000

    def get_current_user(self):
        """Use the same signed session cookie as the HTTP UI."""
        if not (app.WEB_USERNAME and app.WEB_PASSWORD):
            return True
        from medusa.server.http import decode_signed_value
        return decode_signed_value(
            app.WEB_COOKIE_SECRET, app.SECURE_TOKEN,
            self.websocket.cookies.get(app.SECURE_TOKEN),
        )

    def write_message(self, message, binary=False):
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
                send = self.websocket.send_bytes if binary else self.websocket.send_text
                await asyncio.wait_for(send(message), timeout=self.send_timeout)
                with self._buffer_lock:
                    if not self.closed:
                        self._pending_count -= 1
                        self._pending_bytes -= size
        except (asyncio.TimeoutError, WebSocketDisconnect, RuntimeError, OSError):
            with self._buffer_lock:
                self._stop_locked(1013)
        finally:
            with self._buffer_lock:
                self._stop_locked(self._close_code)
            with contextlib.suppress(asyncio.TimeoutError, WebSocketDisconnect, RuntimeError, OSError):
                await asyncio.wait_for(self.websocket.close(code=self._close_code), timeout=self.close_timeout)

    async def _receive_messages(self):
        while True:
            message = await self.websocket.receive()
            if message['type'] == 'websocket.disconnect':
                return
            remote = self.websocket.client
            log.debug('WebSocket received message from {client}: {message}', {
                'client': remote.host if remote else 'unknown',
                'message': message.get('text', message.get('bytes')),
            })

    async def run(self):
        """Authenticate and end both tasks when either side closes or stalls."""
        if not self.get_current_user():
            await self.websocket.close(code=1008)
            return
        await self.websocket.accept()
        with _clients_lock:
            clients.append(self)
        sender = asyncio.create_task(self._send_messages())
        receiver = asyncio.create_task(self._receive_messages())
        try:
            done, _ = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (asyncio.CancelledError, WebSocketDisconnect, RuntimeError, OSError):
            pass
        finally:
            with self._buffer_lock:
                self._stop_locked(self._close_code)
            with _clients_lock:
                if self in clients:
                    clients.remove(self)
            sender.cancel()
            receiver.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.gather(sender, receiver, return_exceptions=True)


async def websocket_ui(websocket: WebSocket):
    """Serve the existing UI WebSocket protocol through FastAPI."""
    await WebSocketUIHandler(websocket).run()
