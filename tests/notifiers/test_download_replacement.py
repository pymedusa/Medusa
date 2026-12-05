"""Download notifications distinguish new files from replacements."""
from importlib import import_module
from unittest.mock import Mock

from medusa import app, notifiers

import pytest


@pytest.mark.parametrize('replaced, title', [(False, 'Download Finished'), (True, 'Download Replaced')])
@pytest.mark.parametrize('module, setting, method', [
    ('discord', 'DISCORD', '_notify_discord'),
    ('growl', 'GROWL', '_sendGrowl'),
    ('kodi', 'KODI', '_notify_kodi'),
    ('libnotify', 'LIBNOTIFY', '_notify'),
    ('plex', 'PLEX', '_notify_pht'),
    ('synology_notifier', 'SYNOLOGYNOTIFIER', '_send_synologyNotifier'),
    ('pushover', 'PUSHOVER', '_notify_pushover'),
    ('telegram', 'TELEGRAM', '_notify_telegram'),
    ('freemobile', 'FREEMOBILE', '_notifyFreeMobile'),
])
def test_download_title(monkeypatch, replaced, title, module, setting, method):
    """The real dispatcher and notifier preserve the event title in the delivered message."""
    notifier = import_module('medusa.notifiers.' + module).Notifier()
    send = Mock()
    monkeypatch.setattr(notifier, method, send)
    monkeypatch.setattr(notifiers, 'notifiers', [notifier])
    monkeypatch.setattr(app, setting + '_NOTIFY_ONDOWNLOAD', True)
    episode = Mock()
    episode.pretty_name_with_quality.return_value = 'Example - 1x01 - 1080p HDTV'
    notifiers.notify_download(episode, replaced=replaced)
    send.assert_called_once_with(title, 'Example - 1x01 - 1080p HDTV')


@pytest.mark.parametrize('replaced', [False, True])
def test_all_notifiers_accept_download_event(monkeypatch, replaced):
    """Disabled services and library-only adapters accept either download event."""
    for setting in vars(app):
        if 'NOTIFY_ONDOWNLOAD' in setting or setting in ('SLACK_NOTIFY_DOWNLOAD', 'USE_NMJ', 'USE_NMJv2'):
            monkeypatch.setattr(app, setting, False)
    monkeypatch.setattr(notifiers.nmjv2_notifier, '_notifyNMJ', Mock())
    notifiers.notify_download(Mock(), replaced=replaced)


@pytest.mark.parametrize('replaced, title', [(False, 'Download Finished'), (True, 'Download Replaced')])
def test_email_download_subject(monkeypatch, replaced, title):
    """Email must not overwrite the replacement title with the ordinary download title."""
    notifier = notifiers.emailnotify.Notifier()
    send = Mock(return_value=True)
    monkeypatch.setattr(notifiers, 'notifiers', [notifier])
    monkeypatch.setattr(app, 'USE_EMAIL', True)
    monkeypatch.setattr(app, 'EMAIL_NOTIFY_ONDOWNLOAD', True)
    monkeypatch.setattr(app, 'EMAIL_SUBJECT', 'Episode ready')
    monkeypatch.setattr(notifier, '_generate_recipients', lambda series: ['test@example.com'])
    monkeypatch.setattr(notifier, '_sendmail', send)
    episode = Mock()
    episode.pretty_name_with_quality.return_value = 'Example - 1x01 - Pilot - 1080p HDTV'
    notifiers.notify_download(episode, replaced=replaced)
    message = send.call_args.args[-1]
    assert message['Subject'] == '{0}: Episode ready'.format(title)
    assert message['To'] == 'test@example.com'
