# coding=utf-8
"""Regression tests for Pushover failures interrupting post-processing."""

import socket
import ssl
from http.client import HTTPException, IncompleteRead, RemoteDisconnected
from urllib.parse import parse_qs

from medusa import app, notifiers
from medusa.notifiers import pushover

from mock import Mock

import pytest


@pytest.fixture
def connection(monkeypatch):
    """Use a fake HTTPS connection and explicit notification settings."""
    for name, value in {
        'USE_PUSHOVER': True,
        'PUSHOVER_NOTIFY_ONDOWNLOAD': True,
        'PUSHOVER_USERKEY': 'test-user',
        'PUSHOVER_APIKEY': 'test-token',
        'PUSHOVER_DEVICE': ['phone'],
        'PUSHOVER_SOUND': 'default',
        'PUSHOVER_PRIORITY': 1,
    }.items():
        monkeypatch.setattr(app, name, value)
    conn = Mock()
    conn.getresponse.return_value.status = 200
    conn.getresponse.return_value.read.return_value = b'{"status":1}'
    monkeypatch.setattr(pushover, 'HTTPSConnection', Mock(return_value=conn))
    monkeypatch.setattr(pushover, 'log', Mock())
    return conn


@pytest.mark.parametrize('stage', ['request', 'getresponse'])
@pytest.mark.parametrize('error', [
    RemoteDisconnected('Remote end closed connection without response'),
    ssl.SSLEOFError('EOF occurred in violation of protocol'),
    socket.timeout('timed out'),
    HTTPException('invalid HTTP response'),
])
def test_transport_errors_return_failure_and_close(connection, stage, error):
    """Both sending and reading failures must be contained within the notifier."""
    getattr(connection, stage).side_effect = error

    assert pushover.Notifier().test_notify() is False
    connection.close.assert_called_once()
    connection.request.assert_called_once()


def test_connection_setup_error_returns_failure(connection):
    """TLS setup can fail before the connection is available."""
    pushover.HTTPSConnection.side_effect = ssl.SSLError('TLS setup failed')

    assert pushover.Notifier().test_notify() is False
    connection.request.assert_not_called()
    pushover.log.warning.assert_called_once()


def test_connection_close_error_returns_failure(connection):
    """A socket error during cleanup must also stay inside the notifier."""
    connection.close.side_effect = OSError('socket close failed')

    assert pushover.Notifier().test_notify() is False
    connection.getresponse.return_value.close.assert_called_once()
    connection.close.assert_called_once()
    pushover.log.warning.assert_called_once()


def test_truncated_acknowledgement_closes_response_and_connection(connection):
    """A disconnect can also occur after the server sends HTTP 200."""
    response = connection.getresponse.return_value
    response.read.side_effect = IncompleteRead(b'{"status":')

    assert pushover.Notifier().test_notify() is False
    response.close.assert_called_once()
    connection.close.assert_called_once()
    connection.request.assert_called_once()


@pytest.mark.parametrize('body', [b'{"status":0}', b'{}', b'[]', b'not JSON'])
def test_unacknowledged_message_returns_failure(connection, body):
    """HTTP 200 requires a positive Pushover acknowledgement."""
    connection.getresponse.return_value.read.return_value = body

    assert pushover.Notifier().test_notify() is False
    connection.request.assert_called_once()
    connection.getresponse.return_value.close.assert_called_once()
    connection.close.assert_called_once()


@pytest.mark.parametrize('error', [RemoteDisconnected('disconnected'), ssl.SSLEOFError('unexpected EOF')])
def test_other_download_notifiers_continue(connection, monkeypatch, error):
    """Exercise the actual dispatcher path from both issue reports."""
    connection.getresponse.side_effect = error
    later_notifier = Mock()
    monkeypatch.setattr(notifiers, 'notifiers', [pushover.Notifier(), later_notifier])
    episode = Mock()
    episode.pretty_name_with_quality.return_value = 'Example - S01E01'

    notifiers.notify_download(episode)

    later_notifier.notify_download.assert_called_once_with(episode)
    connection.close.assert_called_once()


@pytest.mark.parametrize('status,expected', [(200, True), (400, False), (401, False), (404, False), (429, False), (503, False)])
def test_http_status_handling_is_bounded(connection, status, expected):
    """HTTP errors must close the connection and must not recursively resend."""
    connection.getresponse.return_value.status = status

    assert pushover.Notifier().test_notify() is expected
    connection.request.assert_called_once()
    connection.getresponse.return_value.close.assert_called_once()
    connection.close.assert_called_once()


def test_success_preserves_payload_and_uses_timeout(connection):
    """Successful sends retain Unicode, user settings, and a finite socket timeout."""
    assert pushover.Notifier()._send_pushover(' épisode téléchargé ', 'Medusa') is True

    pushover.HTTPSConnection.assert_called_once_with('api.pushover.net:443', timeout=30)
    method, path, body, headers = connection.request.call_args.args
    assert (method, path) == ('POST', '/1/messages.json')
    payload = parse_qs(body)
    assert payload['message'] == ['épisode téléchargé']
    assert payload['title'] == ['Medusa']
    assert payload['token'] == ['test-token']
    assert payload['user'] == ['test-user']
    assert payload['device'] == ['phone']
    assert payload['priority'] == ['1']
    assert payload['retry'] == ['60']
    assert payload['expire'] == ['3600']
    assert headers == {'Content-type': 'application/x-www-form-urlencoded'}
    connection.close.assert_called_once()


def test_disabled_notifications_do_not_connect(connection, monkeypatch):
    """Normal notifications still honor the enable setting."""
    monkeypatch.setattr(app, 'USE_PUSHOVER', False)

    assert pushover.Notifier()._notify_pushover('Title', 'Message') is False
    pushover.HTTPSConnection.assert_not_called()
