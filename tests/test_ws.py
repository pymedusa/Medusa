# coding=utf-8
"""Tests for medusa/ws/*.py."""
from __future__ import unicode_literals

import json

from medusa import ws

import pytest


@pytest.mark.parametrize('p', [
    {  # p0
        'event': 'notification',
        'data': {
            'title': 'Medusa',
            'body': 'Welcome',
            'type': 'notice',
            'hash': 1234
        }
    },
])
def test_message_class(p):
    """Keep the established event envelope and JSON representation."""
    # Given
    event = p['event']
    data = p['data']
    expected = {
        'event': event,
        'data': data
    }

    # When
    msg = ws.Message(event, data)

    # Then
    assert expected == msg.content
    assert json.dumps(expected) == msg.json()


@pytest.fixture
def websocket_client(monkeypatch):
    """Serve the real notification endpoint without starting schedulers."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from medusa import app
    from medusa.ws.handler import clients, websocket_ui

    monkeypatch.setattr(app, 'WEB_USERNAME', '')
    monkeypatch.setattr(app, 'WEB_PASSWORD', '')
    monkeypatch.setattr(app, 'WEB_COOKIE_SECRET', 'websocket-test-secret')
    application = FastAPI()
    application.add_api_websocket_route('/ws/ui', websocket_ui)
    with TestClient(application) as client:
        yield client
    assert not clients


def test_worker_notification_delivery(websocket_client):
    """Scheduler threads can notify all clients without touching ASGI I/O."""
    from concurrent.futures import ThreadPoolExecutor

    with websocket_client.websocket_connect('/ws/ui') as first:
        with websocket_client.websocket_connect('/ws/ui') as second:
            with ThreadPoolExecutor(max_workers=1) as executor:
                executor.submit(ws.Message('notification', {'body': 'hello'}).push).result(timeout=5)
            expected = {'event': 'notification', 'data': {'body': 'hello'}}
            assert first.receive_json() == expected
            assert second.receive_json() == expected


def test_notification_order(websocket_client):
    """A connection receives queued notifications in the order sent."""
    with websocket_client.websocket_connect('/ws/ui') as connection:
        for value in range(5):
            ws.Message('progress', value).push()
        assert [connection.receive_json()['data'] for _ in range(5)] == list(range(5))


def test_websocket_requires_valid_session(websocket_client, monkeypatch):
    """Configured authentication rejects missing and tampered cookies."""
    from medusa import app
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setattr(app, 'WEB_USERNAME', 'user')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'password')
    for cookie in ('', 'medusa_user=tampered'):
        with pytest.raises(WebSocketDisconnect):
            with websocket_client.websocket_connect('/ws/ui', headers={'cookie': cookie}):
                pytest.fail('Unauthenticated websocket was accepted')


def test_websocket_accepts_http_session(websocket_client, monkeypatch):
    """Cookies issued by the HTTP adapter also authenticate live updates."""
    from medusa import app
    from medusa.server.http import create_signed_value

    monkeypatch.setattr(app, 'WEB_USERNAME', 'user')
    monkeypatch.setattr(app, 'WEB_PASSWORD', 'password')
    signed = create_signed_value(app.WEB_COOKIE_SECRET, app.SECURE_TOKEN, 'api-key')
    if isinstance(signed, bytes):
        signed = signed.decode('utf-8')
    with websocket_client.websocket_connect('/ws/ui', headers={'cookie': '{}={}'.format(app.SECURE_TOKEN, signed)}) as connection:
        ws.Message('authenticated', True).push()
        assert connection.receive_json() == {'event': 'authenticated', 'data': True}


def test_notification_after_disconnect(websocket_client):
    """Worker notifications after disconnect have no stale clients to send to."""
    from medusa.ws.handler import clients

    with websocket_client.websocket_connect('/ws/ui'):
        pass
    assert not clients
    ws.Message('ignored', None).push()


def test_no_subscribers_skips_json_and_lazy_payload(monkeypatch):
    """Offline updates do not build model payloads or call the JSON encoder."""
    from unittest.mock import Mock
    from medusa.ws import handler

    monkeypatch.setattr(handler, 'clients', [])
    payload = Mock(side_effect=AssertionError('Unnecessary payload generation'))
    encode = Mock(side_effect=AssertionError('Unnecessary JSON encoding'))
    monkeypatch.setattr(ws.json, 'dumps', encode)
    assert not ws.Message.lazy('episodeUpdated', payload).push()
    assert not ws.Message('notification', {'body': 'unused'}).push()
    payload.assert_not_called()
    encode.assert_not_called()
    assert not ws.has_clients()


def test_closed_subscribers_do_not_trigger_payload_generation(monkeypatch):
    """Overflowed or disconnected clients are excluded before producing data."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from medusa.ws import handler

    monkeypatch.setattr(handler, 'clients', [SimpleNamespace(closed=True)])
    payload = Mock()
    assert not ws.Message.lazy('episodeUpdated', payload).push()
    payload.assert_not_called()
    assert not ws.has_clients()


def test_lazy_payload_is_resolved_once_for_all_subscribers(websocket_client):
    """Broadcasting preserves the exact envelope and shares one payload evaluation."""
    from unittest.mock import Mock

    payload = Mock(return_value={'title': 'Updated', 'body': 'Message'})
    message = ws.Message.lazy('notification', payload)
    with websocket_client.websocket_connect('/ws/ui') as first:
        with websocket_client.websocket_connect('/ws/ui') as second:
            assert ws.has_clients()
            assert message.push()
            expected = {'event': 'notification', 'data': payload.return_value}
            assert first.receive_json() == second.receive_json() == expected
            assert message.content == expected
            payload.assert_called_once_with()


def test_lazy_json_fallback_does_not_evaluate_payload_twice(websocket_client):
    """Special values retain the existing fallback encoder without rebuilding data."""
    from datetime import date
    from unittest.mock import Mock

    payload = Mock(return_value={'date': date(2026, 11, 28)})
    with websocket_client.websocket_connect('/ws/ui') as connection:
        ws.Message.lazy('custom', payload).push()
        assert connection.receive_json() == {'event': 'custom', 'data': {'date': '2026-11-28'}}
    payload.assert_called_once_with()


@pytest.mark.parametrize('connected', [False, True])
def test_lazy_push_releases_factory_captures(monkeypatch, connected):
    """Neither an idle message nor the outgoing queue retains its operation object."""
    import gc
    import weakref
    from types import SimpleNamespace
    from medusa.ws import handler

    class Operation:
        """Represent a large queue operation captured by an event factory."""

    sent = []
    subscribers = [SimpleNamespace(closed=False, write_message=sent.append)] if connected else []
    monkeypatch.setattr(handler, 'clients', subscribers)
    operation = Operation()
    reference = weakref.ref(operation)
    message = ws.Message.lazy('update', lambda operation=operation: {'type': type(operation).__name__})
    del operation
    assert reference() is not None
    message.push()
    gc.collect()
    assert reference() is None
    assert message._data_factory is None
    assert len(sent) == int(connected)
    if connected:
        assert json.loads(sent[0]) == {'event': 'update', 'data': {'type': 'Operation'}}
