"""Tests for Signal notifications."""

import subprocess
from unittest.mock import Mock

from medusa import app, notifiers
from medusa.notifiers.signal import Notifier

import pytest


@pytest.fixture
def signal_config(monkeypatch):
    for key, value in {
        'USE_SIGNAL': True,
        'SIGNAL_EXECUTABLE': '/opt/signal cli/bin/signal-cli',
        'SIGNAL_ACCOUNT': '+441234567890',
        'SIGNAL_RECIPIENTS': ' +441234567891, ,+441234567892 ',
        'SIGNAL_CONFIG_DIR': '/data/signal account',
    }.items():
        monkeypatch.setattr(app, key, value)
    run = Mock()
    monkeypatch.setattr('medusa.notifiers.signal.subprocess.run', run)
    return run


def test_send(signal_config):
    result, _ = Notifier()._notify('Download', 'Épisode $(touch /tmp/unwanted)')
    assert result
    signal_config.assert_called_once_with(
        ['/opt/signal cli/bin/signal-cli', '--config', '/data/signal account',
         '--account', '+441234567890', 'send', '--message-from-stdin', '+441234567891', '+441234567892'],
        input='Download: Épisode $(touch /tmp/unwanted)', encoding='utf-8',
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=30)


def test_disabled_and_test_override(signal_config, monkeypatch):
    monkeypatch.setattr(app, 'USE_SIGNAL', False)
    assert not Notifier()._notify('title', 'message')[0]
    signal_config.assert_not_called()
    assert Notifier().test_notify('signal-cli', '+441111111111', '+442222222222', '')[0]
    assert signal_config.call_args.args[0] == [
        'signal-cli', '--account', '+441111111111', 'send', '--message-from-stdin', '+442222222222']


@pytest.mark.parametrize('settings', [
    {'executable': ''}, {'account': ''}, {'recipients': ' , '}, {'recipients': '--help'},
])
def test_invalid_settings(signal_config, settings):
    assert not Notifier().test_notify(**settings)[0]
    signal_config.assert_not_called()


@pytest.mark.parametrize('error, expected', [
    (FileNotFoundError(), 'path and permissions'),
    (PermissionError(), 'path and permissions'),
    (subprocess.CalledProcessError(1, ['signal-cli']), 'status 1'),
    (subprocess.TimeoutExpired(['signal-cli'], 30), 'timed out'),
])
def test_send_failure(signal_config, error, expected):
    signal_config.side_effect = error
    success, message = Notifier().test_notify()
    assert not success
    assert expected in message


@pytest.mark.parametrize('method, flag, args', [
    ('notify_snatch', 'SIGNAL_NOTIFY_ONSNATCH', ('Snatched', 'Episode')),
    ('notify_download', 'SIGNAL_NOTIFY_ONDOWNLOAD', (Mock(),)),
    ('notify_subtitle_download', 'SIGNAL_NOTIFY_ONSUBTITLEDOWNLOAD', (Mock(), 'en')),
])
def test_event_preferences(signal_config, monkeypatch, method, flag, args):
    notifier = Notifier()
    monkeypatch.setattr(app, flag, False)
    getattr(notifier, method)(*args)
    signal_config.assert_not_called()
    monkeypatch.setattr(app, flag, True)
    getattr(notifier, method)(*args)
    signal_config.assert_called_once()
    signal_config.reset_mock()
    monkeypatch.setattr(app, 'USE_SIGNAL', False)
    getattr(notifier, method)(*args)
    signal_config.assert_not_called()


@pytest.mark.parametrize('method', ['notify_git_update', 'notify_login'])
def test_global_events(signal_config, monkeypatch, method):
    getattr(Notifier(), method)('test')
    signal_config.assert_called_once()
    signal_config.reset_mock()
    monkeypatch.setattr(app, 'USE_SIGNAL', False)
    getattr(Notifier(), method)('test')
    signal_config.assert_not_called()


def test_registered():
    assert notifiers.signal_notifier in notifiers.notifiers
