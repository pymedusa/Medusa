"""Jellyfin API contract regressions (12.4 live-response fields)."""
import json
import logging

from medusa import app
from medusa.init.logconfig import standard_logger
from medusa.notifiers.emby import Notifier as EmbyNotifier
from medusa.notifiers.jellyfin import Notifier

import pytest
from requests.exceptions import ConnectionError, SSLError, Timeout


INFO = {'ProductName': 'Jellyfin Server', 'Version': '12.4.0', 'StartupWizardCompleted': True}


@pytest.mark.parametrize('host, base', [
    ('media:8096', 'http://media:8096'),
    (' https://media/jellyfin/ ', 'https://media/jellyfin'),
    ('https://media/a/b', 'https://media/a/b'),
    ('http://[::1]:8096/jellyfin', 'http://[::1]:8096/jellyfin'),
])
def test_connection_and_refresh_use_current_api(requests_mock, app_config, host, base):
    """HTTPS, IPv6 and base paths survive both operations; testing never scans."""
    requests_mock.get(base + '/System/Info', json=INFO)
    requests_mock.post(base + '/Library/Refresh', status_code=204)
    notifier = Notifier()
    assert notifier.test_connection(host, 'test-key') == (True, 'Connected to Jellyfin 12.4.0. Authentication succeeded.')
    assert len(requests_mock.request_history) == 1
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', host)
    app_config('JELLYFIN_APIKEY', 'test-key')
    assert notifier.update_library() is True
    assert [(r.method, r.url, r.body) for r in requests_mock.request_history] == [
        ('GET', base + '/System/Info', None), ('POST', base + '/Library/Refresh', None)]
    for request in requests_mock.request_history:
        assert request.headers['Authorization'] == 'MediaBrowser Client="Medusa", Token="test-key"'
        assert 'X-MediaBrowser-Token' not in request.headers


@pytest.mark.parametrize('status, expected', [(401, 'authentication'), (403, 'permission'),
                                            (404, 'unavailable'), (405, 'unavailable'),
                                            (500, 'HTTP 500'), (302, 'HTTP 302')])
def test_http_failures_and_retry(requests_mock, app_config, caplog, monkeypatch, status, expected):
    """Failures remain retryable and do not expose server bodies or API keys."""
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', 'https://media/base')
    app_config('JELLYFIN_APIKEY', 'private-key')
    logger = standard_logger('medusa.notifiers.jellyfin')
    monkeypatch.setattr(logger, 'handlers', [caplog.handler])
    caplog.set_level(logging.WARNING, logger=logger.name)
    requests_mock.get('https://media/base/System/Info', status_code=status, text='private-key',
                      headers={'Location': 'https://other-host/'})
    requests_mock.post('https://media/base/Library/Refresh', [
        {'status_code': status, 'text': 'private-key', 'headers': {'Location': 'https://other-host/'}},
        {'status_code': 204}])
    notifier = Notifier()
    success, message = notifier.test_connection(app.JELLYFIN_HOST, app.JELLYFIN_APIKEY)
    assert not success and expected in message
    assert not notifier.update_library()
    assert expected in caplog.text
    assert 'private-key' not in message + caplog.text
    assert notifier.update_library()
    assert len(requests_mock.request_history) == 3


@pytest.mark.parametrize('error', [ConnectionError, SSLError, Timeout])
def test_transport_failures_are_contained(requests_mock, app_config, error):
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', 'https://media')
    app_config('JELLYFIN_APIKEY', 'private-key')
    requests_mock.get('https://media/System/Info', exc=error('private-key'))
    requests_mock.post('https://media/Library/Refresh', exc=error('private-key'))
    notifier = Notifier()
    success, message = notifier.test_connection(app.JELLYFIN_HOST, app.JELLYFIN_APIKEY)
    assert not success and 'TLS' in message and 'private-key' not in message
    assert not notifier.update_library()


@pytest.mark.parametrize('body', ['not JSON', 'null', '[]', '{}',
                                json.dumps(dict(INFO, ProductName='Emby Server')),
                                json.dumps(dict(INFO, Version=None)),
                                json.dumps(dict(INFO, StartupWizardCompleted=False))])
def test_wrong_server_or_incomplete_setup(requests_mock, body):
    requests_mock.get('http://media/System/Info', text=body)
    assert Notifier().test_connection('media', 'key')[0] is False


@pytest.mark.parametrize('host, key', [('', 'key'), (None, 'key'), ('media', ''), ('media', None),
                                     ([], 'key'), ('media', {}), ('ftp://media', 'key'),
                                     ('https://user:secret@media', 'key'), ('http://media?api_key=secret', 'key'),
                                     ('http://media/#secret', 'key'), ('http://media:99999', 'key'), ('http://[bad', 'key')])
def test_invalid_settings_do_not_fall_back_to_saved_credentials(requests_mock, app_config, host, key):
    app_config('JELLYFIN_HOST', 'http://saved')
    app_config('JELLYFIN_APIKEY', 'saved-key')
    success, message = Notifier().test_connection(host, key)
    assert not success and 'secret' not in message
    assert not requests_mock.called


def test_disabled_updates_make_no_requests(requests_mock, app_config):
    app_config('USE_JELLYFIN', False)
    app_config('JELLYFIN_HOST', 'http://media')
    app_config('JELLYFIN_APIKEY', 'key')
    assert Notifier().update_library() is False
    assert not requests_mock.called


def test_refresh_rejects_html_success_page(requests_mock, app_config):
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', 'http://media')
    app_config('JELLYFIN_APIKEY', 'key')
    requests_mock.post('http://media/Library/Refresh', text='<html>Login</html>')
    assert not Notifier().update_library()


def test_emby_keeps_its_existing_api(requests_mock, app_config):
    app_config('USE_EMBY', True)
    app_config('EMBY_HOST', 'emby:8096')
    app_config('EMBY_APIKEY', 'emby-key')
    app_config('JELLYFIN_HOST', 'http://jellyfin:8096')
    app_config('JELLYFIN_APIKEY', 'jellyfin-key')
    requests_mock.post('http://emby:8096/emby/Notifications/Admin', status_code=204)
    requests_mock.post('http://emby:8096/emby/Library/Series/Updated', status_code=204)
    notifier = EmbyNotifier()
    assert notifier.test_notify('emby:8096', 'emby-key')
    assert notifier.update_library()
    assert requests_mock.request_history[0].json()['Description'] == 'This is a test notification from Medusa'
    assert all(r.headers['X-MediaBrowser-Token'] == 'emby-key' for r in requests_mock.request_history)
