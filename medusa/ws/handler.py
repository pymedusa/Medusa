"""ASGI WebSocket transport for UI events."""
import asyncio
import logging
from types import SimpleNamespace

from fastapi import WebSocket

from medusa import app
from medusa.server.http import RequestHandler

from starlette.websockets import WebSocketDisconnect

clients = []
backlogged_msgs = []


class WebSocketUIHandler:
    """Deliver queued UI events through an authenticated ASGI WebSocket."""

    def __init__(self, websocket):
        self.websocket = websocket
        self.queue = asyncio.Queue()

    def write_message(self, message, binary=False):
        """Enqueue a UI event on the server event loop."""
        self.queue.put_nowait((message, binary))

    async def send_messages(self):
        """Send queued events in order until disconnected."""
        while True:
            message, binary = await self.queue.get()
            if binary:
                await self.websocket.send_bytes(message)
            else:
                await self.websocket.send_text(message)

    @staticmethod
    async def serve(websocket: WebSocket):
        """Authenticate a connection and clean up its sender when it closes."""
        request = SimpleNamespace(cookies=websocket.cookies)
        handler = RequestHandler(websocket.app, request)
        if app.WEB_USERNAME and app.WEB_PASSWORD and not handler.get_secure_cookie(app.SECURE_TOKEN):
            await websocket.close(code=1008)
            return
        await websocket.accept()
        client = WebSocketUIHandler(websocket)
        clients.append(client)
        for message in backlogged_msgs[:]:
            client.write_message(message)
            backlogged_msgs.remove(message)
        sender = asyncio.create_task(client.send_messages())
        try:
            while True:
                message = await websocket.receive_text()
                logging.getLogger(__name__).debug('WebSocket received message: %s', message)
        except WebSocketDisconnect:
            pass
        finally:
            clients.remove(client)
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
