# coding=utf-8
"""Kodi transport and version detection regressions."""

from medusa import app
from medusa.notifiers.kodi import Notifier
from medusa.server.web.home.handler import Home

import pytest


@pytest.mark.parametrize('host, base', [
    ('kodi.test:8080', 'http://kodi.test:8080'),
    ('http://kodi.test:8080', 'http://kodi.test:8080'),
    ('https://kodi.test', 'https://kodi.test'),
    ('https://kodi.test:8443/kodi/', 'https://kodi.test:8443/kodi'),
    ('https://[::1]:8443', 'https://[::1]:8443'),
])
def test_notification_preserves_url(requests_mock, host, base):
    """The web test sends both JSON-RPC POSTs directly to the configured URL."""
    requests_mock.post(base + '/jsonrpc', [
        {'json': {'jsonrpc': '2.0', 'id': 1, 'result': {'version': {'major': 12, 'minor': 0, 'patch': 0}}}},
        {'json': {'jsonrpc': '2.0', 'id': '1', 'result': 'OK'}},
    ])
    result = Home.testKODI(host, 'user', 'pass')
    assert 'sent successfully' in result
    assert len(requests_mock.request_history) == 2
    version, notification = requests_mock.request_history
    assert version.json() == {'jsonrpc': '2.0', 'method': 'JSONRPC.Version', 'id': 1}
    assert notification.json() == {
        'jsonrpc': '2.0', 'method': 'GUI.ShowNotification', 'id': '1',
        'params': {'title': 'Test Notification', 'message': 'Testing KODI notifications from Medusa', 'image': app.LOGO_URL},
    }
    assert all(request.headers['Authorization'] == 'Basic dXNlcjpwYXNz' for request in requests_mock.request_history)


@pytest.mark.parametrize('response', [
    {'description': 'JSON-RPC API of XBMC', 'methods': {}, 'types': {}},
    {'error': {'code': -32601, 'message': 'Method not found'}},
    {'result': {}}, {'result': None}, {'result': 'OK'},
    {'result': {'version': {}}}, {'result': {'version': '12'}},
    {'result': {'version': True}}, {'result': {'version': -1}},
    [], ['unexpected'], None,
])
def test_invalid_version_stops_notification(requests_mock, response):
    """Unexpected JSON must fail without raising or sending a notification."""
    requests_mock.post('http://kodi.test/jsonrpc', json=response)
    assert Notifier().test_notify('kodi.test', 'user', 'pass') == 'kodi.test:False'
    assert len(requests_mock.request_history) == 1


@pytest.mark.parametrize('version', [6, {'major': 12, 'minor': 0, 'patch': 0}])
def test_version_formats(requests_mock, version):
    """Both historical integer and object API versions remain supported."""
    requests_mock.post('http://kodi.test/jsonrpc', json={'result': {'version': version}})
    assert Notifier()._get_kodi_version('kodi.test', 'user', 'pass') == (6 if version == 6 else 12)


def test_save_preserves_kodi_urls(monkeypatch):
    """Legacy settings retain schemes for later scheduled notifications."""
    import inspect
    from types import SimpleNamespace
    from unittest.mock import Mock

    from medusa.server.web.config import notifications

    saved_app = SimpleNamespace(**vars(app))
    saved_app.instance = Mock()
    saved_app.PLEX_SERVER_PASSWORD = ''
    saved_app.PLEX_CLIENT_PASSWORD = ''
    saved_app.CONFIG_FILE = '/tmp/config.ini'
    monkeypatch.setattr(notifications, 'app', saved_app)
    monkeypatch.setattr(notifications.ui, 'notifications', Mock())
    # Isolate the unrelated obsolete Trakt configuration hook.
    monkeypatch.setattr(notifications.config, 'change_USE_TRAKT', Mock(), raising=False)
    save = notifications.ConfigNotifications.saveNotifications
    arguments = {name: '' for name in inspect.signature(save).parameters if name != 'self'}
    for name in ('trakt_method_add', 'trakt_default_indexer', 'trakt_timeout'):
        arguments[name] = '0'
    arguments['kodi_host'] = ' https://kodi.test:8443/proxy/ , , kodi.local:8080 '
    save(Mock(), **arguments)
    assert saved_app.KODI_HOST == ['https://kodi.test:8443/proxy/', 'kodi.local:8080']


@pytest.mark.parametrize('operation, method', [
    ('update_library', 'VideoLibrary.Scan'), ('clean_library', 'VideoLibrary.Clean'),
])
def test_library_uses_configured_https(requests_mock, app_config, operation, method):
    """Library operations use the same HTTPS transport as notifications."""
    app_config('USE_KODI', True)
    app_config('KODI_UPDATE_LIBRARY', True)
    app_config('KODI_HOST', ['https://kodi.test'])

    def respond(request, context):
        if request.json()['method'] == 'JSONRPC.Version':
            return {'result': {'version': {'major': 12}}}
        return {'result': 'OK'}
    requests_mock.post('https://kodi.test/jsonrpc', json=respond)
    assert getattr(Notifier(), operation)() is True
    assert requests_mock.last_request.json()['method'] == method


def test_disabled_notification_does_not_connect(requests_mock, app_config):
    """Disabled notifications have no network side effects."""
    app_config('USE_KODI', False)
    assert Notifier()._notify_kodi('title', 'message', 'https://kodi.test') is False
    assert not requests_mock.request_history


def test_version_failure_can_be_retried(requests_mock):
    """A failed probe does not prevent a later successful notification."""
    requests_mock.post('http://kodi.test/jsonrpc', [
        {'json': {'methods': {}, 'types': {}}},
        {'json': {'result': {'version': 6}}},
        {'json': {'result': 'OK'}},
    ])
    notifier = Notifier()
    assert notifier.test_notify('kodi.test', 'user', 'pass') == 'kodi.test:False'
    assert len(requests_mock.request_history) == 1
    assert notifier.test_notify('kodi.test', 'user', 'pass') == 'kodi.test:OK'
    assert len(requests_mock.request_history) == 3


def test_application_startup_import():
    """Kodi's URL helper must not introduce a cycle during application startup."""
    import subprocess
    import sys
    from pathlib import Path

    result = subprocess.run(
        [sys.executable, '-c', 'from medusa.__main__ import Application'],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
