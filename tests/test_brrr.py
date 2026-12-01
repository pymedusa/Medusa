# coding=utf-8
"""Tests for brrr notification delivery."""
import json

from medusa import app, notifiers
from medusa.notifiers import brrr

from mock import Mock

import pytest

import requests


@pytest.fixture
def notifier(monkeypatch):
    """Enable notifications with a fake key."""
    for name, value in {'USE_BRRR': True, 'BRRR_KEY': 'br_usr_test', 'BRRR_NOTIFY_ONSNATCH': True,
                        'BRRR_NOTIFY_ONDOWNLOAD': True, 'BRRR_NOTIFY_ONSUBTITLEDOWNLOAD': True}.items():
        monkeypatch.setattr(app, name, value)
    monkeypatch.setattr(brrr, 'log', Mock())
    return brrr.Notifier()


@pytest.mark.parametrize('key', ['br_usr_test', 'br_dev_test', 'https://api.brrr.now/v1/br_usr_test'])
def test_delivery_uses_header_auth(notifier, requests_mock, key):
    """Both copied URLs and keys use the documented fixed endpoint."""
    requests_mock.post(brrr.API_URL, status_code=204)
    assert notifier._send('Téléchargé', 'Épisode prêt', key=key, force=True) is True
    request = requests_mock.last_request
    assert request.url == brrr.API_URL
    assert request.headers['Authorization'] == 'Bearer ' + key.rsplit('/', 1)[-1]
    assert json.loads(request.text) == {'title': 'Téléchargé', 'message': 'Épisode prêt'}
    assert request.timeout == 30
    assert request.verify is True


@pytest.mark.parametrize('key', ['', None, 'https://evil.example/br_usr_secret', 'https://api.brrr.now/v1/br_usr_test?x=1', 'br_usr_bad\r\nheader'])
def test_invalid_keys_do_not_send(notifier, requests_mock, monkeypatch, key):
    """Never send to arbitrary URLs or use malformed credentials."""
    monkeypatch.setattr(app, 'BRRR_KEY', key)
    assert notifier._send('title', 'message') is False
    assert requests_mock.call_count == 0


@pytest.mark.parametrize('status', [302, 400, 401, 429, 503])
def test_service_failure_returns_false(notifier, requests_mock, status):
    """Failures and redirects must not be treated as delivered notifications."""
    requests_mock.post(brrr.API_URL, status_code=status, headers={'Location': 'https://other.example/'}, text='br_usr_private')
    assert notifier.test_notify('br_usr_test') is False
    assert requests_mock.call_count == 1
    assert 'br_usr_private' not in str(brrr.log.mock_calls)


def test_transport_failure_does_not_stop_other_notifiers(notifier, requests_mock, monkeypatch):
    """Keep later download notifiers running without logging exception credentials."""
    requests_mock.post(brrr.API_URL, exc=requests.ConnectionError('br_usr_private'))
    later = Mock()
    monkeypatch.setattr(notifiers, 'notifiers', [notifier, later])
    episode = Mock()
    episode.pretty_name_with_quality.return_value = 'Example'
    notifiers.notify_download(episode)
    later.notify_download.assert_called_once_with(episode)
    assert 'br_usr_private' not in str(brrr.log.mock_calls)


@pytest.mark.parametrize('enabled', [False, True])
def test_event_toggles(notifier, requests_mock, monkeypatch, enabled):
    """Each configured event respects its own toggle."""
    requests_mock.post(brrr.API_URL, status_code=200)
    for name in ('BRRR_NOTIFY_ONSNATCH', 'BRRR_NOTIFY_ONDOWNLOAD', 'BRRR_NOTIFY_ONSUBTITLEDOWNLOAD'):
        monkeypatch.setattr(app, name, enabled)
    episode = Mock()
    episode.pretty_name_with_quality.return_value = 'Example'
    episode.pretty_name.return_value = 'Example'
    notifier.notify_snatch('Started', 'Example')
    notifier.notify_download(episode)
    notifier.notify_subtitle_download(episode, 'en')
    assert requests_mock.call_count == (3 if enabled else 0)


def test_disabled_and_forced_test(notifier, requests_mock, monkeypatch):
    """A test can use unsaved credentials while ordinary sends remain disabled."""
    requests_mock.post(brrr.API_URL, status_code=200)
    monkeypatch.setattr(app, 'USE_BRRR', False)
    notifier.notify_login('127.0.0.1')
    notifier.notify_git_update('123')
    assert requests_mock.call_count == 0
    assert notifier.test_notify('br_dev_unsaved') is True
    assert requests_mock.last_request.headers['Authorization'] == 'Bearer br_dev_unsaved'
