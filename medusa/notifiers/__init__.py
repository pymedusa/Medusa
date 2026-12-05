# coding=utf-8
"""Dispatch notifications while loading optional integrations on demand."""

from __future__ import unicode_literals

import importlib
import logging
import socket
from threading import RLock

from medusa import app
from medusa.common import (
    NOTIFY_SNATCH,
    NOTIFY_SNATCH_PROPER,
    notifyStrings,
)
from medusa.logger.adapters.style import BraceAdapter

from requests.exceptions import RequestException

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class _LazyNotifier:
    """Load an integration on first use, including explicit connection tests."""

    def __init__(self, name, module, setting):
        self._name = name
        self._module = module
        self._setting = setting
        self._instance = None
        self._lock = RLock()

    def __getattr__(self, name):
        with self._lock:
            if self._instance is None:
                module = importlib.import_module('.' + self._module, __name__)
                # Importing synology_notifier also sets the package attribute.
                # Preserve the public notifier handle rather than that module.
                globals()[self._name] = self
                self._instance = module.Notifier()
        return getattr(self._instance, name)


# Libnotify stays first because it does not block on network activity.
libnotify_notifier = _LazyNotifier('libnotify_notifier', 'libnotify', 'USE_LIBNOTIFY')
kodi_notifier = _LazyNotifier('kodi_notifier', 'kodi', 'USE_KODI')
plex_notifier = _LazyNotifier('plex_notifier', 'plex', 'USE_PLEX_CLIENT')
nmj_notifier = _LazyNotifier('nmj_notifier', 'nmj', 'USE_NMJ')
nmjv2_notifier = _LazyNotifier('nmjv2_notifier', 'nmjv2', 'USE_NMJv2')
synoindex_notifier = _LazyNotifier('synoindex_notifier', 'synoindex', 'USE_SYNOINDEX')
synology_notifier = _LazyNotifier('synology_notifier', 'synology_notifier', 'USE_SYNOLOGYNOTIFIER')
pytivo_notifier = _LazyNotifier('pytivo_notifier', 'pytivo', 'USE_PYTIVO')
growl_notifier = _LazyNotifier('growl_notifier', 'growl', 'USE_GROWL')
freemobile_notifier = _LazyNotifier('freemobile_notifier', 'freemobile', 'USE_FREEMOBILE')
telegram_notifier = _LazyNotifier('telegram_notifier', 'telegram', 'USE_TELEGRAM')
discord_notifier = _LazyNotifier('discord_notifier', 'discord', 'USE_DISCORD')
prowl_notifier = _LazyNotifier('prowl_notifier', 'prowl', 'USE_PROWL')
pushover_notifier = _LazyNotifier('pushover_notifier', 'pushover', 'USE_PUSHOVER')
boxcar2_notifier = _LazyNotifier('boxcar2_notifier', 'boxcar2', 'USE_BOXCAR2')
pushalot_notifier = _LazyNotifier('pushalot_notifier', 'pushalot', 'USE_PUSHALOT')
pushbullet_notifier = _LazyNotifier('pushbullet_notifier', 'pushbullet', 'USE_PUSHBULLET')
join_notifier = _LazyNotifier('join_notifier', 'join', 'USE_JOIN')
twitter_notifier = _LazyNotifier('twitter_notifier', 'tweet', 'USE_TWITTER')
trakt_notifier = _LazyNotifier('trakt_notifier', 'trakt', 'USE_TRAKT')
email_notifier = _LazyNotifier('email_notifier', 'emailnotify', 'USE_EMAIL')
slack_notifier = _LazyNotifier('slack_notifier', 'slack', 'USE_SLACK')

# Emby is called explicitly for library updates, not notification broadcasts.
emby_notifier = _LazyNotifier('emby_notifier', 'emby', 'USE_EMBY')

notifiers = [
    libnotify_notifier,
    kodi_notifier,
    plex_notifier,
    nmj_notifier,
    nmjv2_notifier,
    synoindex_notifier,
    synology_notifier,
    pytivo_notifier,
    growl_notifier,
    freemobile_notifier,
    telegram_notifier,
    discord_notifier,
    prowl_notifier,
    pushover_notifier,
    boxcar2_notifier,
    pushalot_notifier,
    pushbullet_notifier,
    join_notifier,
    twitter_notifier,
    trakt_notifier,
    email_notifier,
    slack_notifier,
]


def _enabled_notifiers():
    """Read current settings without loading disabled integrations."""
    return (notifier for notifier in notifiers if getattr(app, notifier._setting))


def notify_download(ep_obj):
    """Notify enabled integrations about a downloaded episode."""
    for n in _enabled_notifiers():
        try:
            n.notify_download(ep_obj)
        except (RequestException, socket.gaierror, socket.timeout) as error:
            log.debug(u'Unable to send download notification. Error: {0!r}', error)


def notify_subtitle_download(ep_obj, lang):
    """Notify enabled integrations about downloaded subtitles."""
    for n in _enabled_notifiers():
        try:
            n.notify_subtitle_download(ep_obj, lang)
        except (RequestException, socket.gaierror, socket.timeout) as error:
            log.debug(u'Unable to send subtitle download notification. Error: {0!r}', error)


def notify_snatch(ep_obj, result):
    """Notify enabled integrations about a snatched release."""
    ep_name = ep_obj.pretty_name_with_quality()
    is_proper = bool(result.proper_tags)
    title = notifyStrings[(NOTIFY_SNATCH, NOTIFY_SNATCH_PROPER)[is_proper]]

    has_peers = result.seeders not in (-1, None) and result.leechers not in (-1, None)
    if app.SEEDERS_LEECHERS_IN_NOTIFY and has_peers:
        message = u'{0} with {1} seeders and {2} leechers from {3}'.format(
            ep_name, result.seeders, result.leechers, result.provider.name)
    else:
        message = u'{0} from {1}'.format(ep_name, result.provider.name)

    for n in _enabled_notifiers():
        try:
            n.notify_snatch(title, message, ep_obj=ep_obj)
        except (RequestException, socket.gaierror, socket.timeout) as error:
            log.debug(u'Unable to send snatch notification. Error: {0!r}', error)


def notify_git_update(new_version=''):
    """Notify enabled integrations about an application update."""
    for n in _enabled_notifiers():
        if app.NOTIFY_ON_UPDATE:
            try:
                n.notify_git_update(new_version)
            except (RequestException, socket.gaierror, socket.timeout) as error:
                log.debug(u'Unable to send new update notification. Error: {0!r}', error)


def notify_login(ipaddress):
    """Notify enabled integrations about a login."""
    for n in _enabled_notifiers():
        if app.NOTIFY_ON_LOGIN:
            try:
                n.notify_login(ipaddress)
            except (RequestException, socket.gaierror, socket.timeout) as error:
                log.debug(u'Unable to new login notification. Error: {0!r}', error)
