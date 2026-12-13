# coding=utf-8
"""Send notifications using the brrr webhook API."""

import logging
import re

from medusa import app, common
from medusa.logger.adapters.style import BraceAdapter

import requests


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())
API_URL = 'https://api.brrr.now/v1/send'


class Notifier(object):
    """brrr notification integration."""

    def test_notify(self, key):
        """Test supplied settings without requiring notifications to be enabled."""
        return self._send('Medusa test', 'This is a test notification from Medusa.', key=key, force=True)

    def notify_snatch(self, title, message, **kwargs):
        """Notify when a download starts."""
        if app.BRRR_NOTIFY_ONSNATCH:
            self._send(title, message)

    def notify_download(self, ep_obj):
        """Notify when a download completes."""
        if app.BRRR_NOTIFY_ONDOWNLOAD:
            self._send(common.notifyStrings[common.NOTIFY_DOWNLOAD], ep_obj.pretty_name_with_quality())

    def notify_subtitle_download(self, ep_obj, lang):
        """Notify when subtitles are downloaded."""
        if app.BRRR_NOTIFY_ONSUBTITLEDOWNLOAD:
            self._send(common.notifyStrings[common.NOTIFY_SUBTITLE_DOWNLOAD], ep_obj.pretty_name() + ': ' + lang)

    def notify_git_update(self, new_version='??'):
        """Notify when Medusa is updated."""
        self._send(common.notifyStrings[common.NOTIFY_GIT_UPDATE], common.notifyStrings[common.NOTIFY_GIT_UPDATE_TEXT] + new_version)

    def notify_login(self, ipaddress=''):
        """Notify when a login is detected."""
        self._send(common.notifyStrings[common.NOTIFY_LOGIN], common.notifyStrings[common.NOTIFY_LOGIN_TEXT].format(ipaddress))

    def _send(self, title, message, key=None, force=False):
        """Send to the fixed API endpoint, keeping the secret out of URLs and logs."""
        if not (app.USE_BRRR or force):
            return False
        key = app.BRRR_KEY if key is None else key
        match = re.fullmatch(r'(?:https://api\.brrr\.now/v1/)?(br_[A-Za-z0-9_-]+)', key.strip()) if isinstance(key, str) else None
        if not match:
            log.warning('brrr notification requires a valid webhook URL or key from the brrr app.')
            return False

        try:
            with requests.Session() as session:
                with session.post(API_URL, json={'title': title, 'message': message},
                                  headers={'Authorization': 'Bearer ' + match.group(1)},
                                  timeout=30, allow_redirects=False) as response:
                    if 200 <= response.status_code < 300:
                        return True
                    log.warning('brrr notification failed (HTTP {status}). Check the webhook key and service availability.',
                                {'status': response.status_code})
        except requests.RequestException:
            # Response bodies and exception messages may contain credentials.
            log.warning('Unable to send brrr notification. Check the connection and try again.', exc_info=False)
        return False
