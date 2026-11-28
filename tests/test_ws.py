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
