"""Bound worker-thread scheduling, in-flight sends, and stalled socket cleanup."""
import asyncio
import contextlib
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from medusa.ws.handler import WebSocketUIHandler, clients

import pytest


@pytest.mark.anyio
async def test_thread_burst_bounds_payloads_and_pending_loop_callbacks():
    """A paused event loop cannot accumulate one callback per producer event."""
    handler = WebSocketUIHandler(None)
    handler.max_pending_messages = 32
    handler.max_pending_bytes = 1024
    callbacks = []
    handler.loop = SimpleNamespace(is_closed=lambda: False, call_soon_threadsafe=lambda callback: callbacks.append(callback))
    with ThreadPoolExecutor(max_workers=8) as executor:
        accepted = list(executor.map(lambda _: handler.write_message('x' * 16), range(10000)))
    assert sum(accepted) == 32
    assert len(callbacks) == 1
    assert handler.closed
    assert handler._close_code == 1013
    assert not handler.messages
    assert handler._pending_count == handler._pending_bytes == 0


@pytest.mark.anyio
async def test_byte_limit_counts_utf8_bytes_before_scheduling():
    """Multibyte strings and oversized individual messages cannot exceed the budget."""
    handler = WebSocketUIHandler(None)
    handler.max_pending_bytes = 3
    callbacks = []
    handler.loop = SimpleNamespace(is_closed=lambda: False, call_soon_threadsafe=lambda callback: callbacks.append(callback))
    assert handler.write_message('é')
    assert handler._pending_bytes == 2
    assert not handler.write_message('é')
    assert handler.closed and handler._pending_bytes == 0
    assert len(callbacks) == 1


class StalledSocket:
    """A transport which accepts but never finishes a send or receive."""

    def __init__(self, stall_close=False):
        """Expose lifecycle events without any real transport."""
        self.accepted = asyncio.Event()
        self.sending = asyncio.Event()
        self.receive_cancelled = asyncio.Event()
        self.close_codes = []
        self.stall_close = stall_close

    async def accept(self):
        """Record acceptance."""
        self.accepted.set()

    async def receive(self):
        """Wait for cancellation when the independent sender times out."""
        try:
            await asyncio.Event().wait()
        finally:
            self.receive_cancelled.set()

    async def send_text(self, message):
        """Simulate a client that has stopped reading."""
        self.sending.set()
        await asyncio.Event().wait()

    async def close(self, code=1000):
        """Optionally stall closure too, to verify cleanup has its own deadline."""
        self.close_codes.append(code)
        if self.stall_close:
            await asyncio.Event().wait()


@pytest.mark.anyio
@pytest.mark.parametrize('stall_close', [False, True])
async def test_stalled_send_closes_and_cancels_receive(monkeypatch, stall_close):
    """A hung send cannot keep its receive task, registration, or payload alive."""
    socket = StalledSocket(stall_close)
    handler = WebSocketUIHandler(socket)
    handler.send_timeout = handler.close_timeout = 0.01
    monkeypatch.setattr(handler, 'get_current_user', lambda: True)
    task = asyncio.create_task(handler.run())
    await socket.accepted.wait()
    handler.write_message('payload')
    await asyncio.wait_for(socket.sending.wait(), timeout=1)
    assert not handler.messages  # Already popped, but still counts against both budgets.
    assert handler._pending_count == 1
    assert handler._pending_bytes == len('payload')
    await asyncio.wait_for(task, timeout=1)
    assert socket.close_codes == [1013]
    assert socket.receive_cancelled.is_set()
    assert handler not in clients
    assert handler.closed and handler._pending_count == handler._pending_bytes == 0


@pytest.mark.anyio
async def test_inflight_message_uses_count_budget(monkeypatch):
    """Popping a message for transmission does not permit another full queue."""
    socket = StalledSocket()
    handler = WebSocketUIHandler(socket)
    handler.max_pending_messages = 1
    handler.send_timeout = handler.close_timeout = 0.01
    monkeypatch.setattr(handler, 'get_current_user', lambda: True)
    task = asyncio.create_task(handler.run())
    await socket.accepted.wait()
    assert handler.write_message('first')
    await asyncio.wait_for(socket.sending.wait(), timeout=1)
    assert not handler.write_message('second')
    await asyncio.wait_for(task, timeout=1)
    assert socket.close_codes == [1013]


@pytest.mark.anyio
async def test_successful_text_and_binary_sends_release_budgets():
    """FIFO delivery preserves bytes/text and frees capacity after each completed send."""
    delivered = []
    complete = asyncio.Event()

    async def send(value):
        delivered.append(value)
        if len(delivered) == 2:
            complete.set()

    async def close(code):
        pass

    socket = SimpleNamespace(send_text=send, send_bytes=send, close=close)
    handler = WebSocketUIHandler(socket)
    task = asyncio.create_task(handler._send_messages())
    await asyncio.to_thread(handler.write_message, 'hello')
    await asyncio.to_thread(handler.write_message, b'bytes', True)
    await asyncio.wait_for(complete.wait(), timeout=1)
    for _ in range(10):
        if handler._pending_count == 0:
            break
        await asyncio.sleep(0)
    assert delivered == ['hello', b'bytes']
    assert handler._pending_count == handler._pending_bytes == 0
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
