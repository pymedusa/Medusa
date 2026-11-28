# coding=utf-8
"""ASGI WebSocket connections and thread-safe UI notification delivery."""

import asyncio
import contextlib
import logging
import threading

from medusa import app
from medusa.logger.adapters.style import BraceAdapter

from starlette.websockets import WebSocket, WebSocketDisconnect


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

clients = []
backlogged_msgs = []
_clients_lock = threading.Lock()


def broadcast(message):
    """Schedule notification delivery from any application worker thread."""
    with _clients_lock:
        connected = tuple(clients)
    for client in connected:
        client.write_message(message)


class WebSocketUIHandler:
    """Keep each connection's I/O on its owning ASGI event loop."""

    def __init__(self, websocket):
        self.websocket = websocket
        self.loop = asyncio.get_running_loop()
        self.messages = asyncio.Queue()
        self.closed = False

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
        """Enqueue a message safely, including from scheduler threads."""
        if self.closed or self.loop.is_closed():
            return
        try:
            self.loop.call_soon_threadsafe(self._enqueue, message, binary)
        except RuntimeError:
            # Shutdown may close the loop after the check above.
            return

    def _enqueue(self, message, binary):
        if not self.closed:
            self.messages.put_nowait((message, binary))

    async def _send_messages(self):
        try:
            while True:
                message, binary = await self.messages.get()
                if binary:
                    await self.websocket.send_bytes(message)
                else:
                    await self.websocket.send_text(message)
        except (WebSocketDisconnect, RuntimeError, OSError):
            self.closed = True
            # Wake the receive side when a transport fails during a send.
            with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                await self.websocket.close()

    async def run(self):
        """Authenticate, accept, and clean up a live UI connection."""
        if not self.get_current_user():
            await self.websocket.close(code=1008)
            return
        await self.websocket.accept()
        with _clients_lock:
            clients.append(self)
        sender = asyncio.create_task(self._send_messages())
        try:
            while True:
                message = await self.websocket.receive()
                if message['type'] == 'websocket.disconnect':
                    break
                remote = self.websocket.client
                log.debug('WebSocket received message from {client}: {message}', {
                    'client': remote.host if remote else 'unknown',
                    'message': message.get('text', message.get('bytes')),
                })
        except (WebSocketDisconnect, RuntimeError, OSError):
            pass
        finally:
            self.closed = True
            with _clients_lock:
                if self in clients:
                    clients.remove(self)
            sender.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sender


async def websocket_ui(websocket: WebSocket):
    """Serve the existing UI WebSocket protocol through FastAPI."""
    await WebSocketUIHandler(websocket).run()
