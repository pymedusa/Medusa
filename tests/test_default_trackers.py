# coding=utf-8
"""Conservative tracker defaults and preservation of user configuration."""
from __future__ import unicode_literals

from unittest.mock import Mock
from urllib.parse import parse_qs

from medusa import app, config
from medusa.app import MedusaApp
from medusa.providers.torrent.torrent_provider import TorrentProvider

import pytest


LEGACY_TRACKERS = [
    'udp://tracker.coppersurfer.tk:6969/announce',
    'udp://tracker.leechers-paradise.org:6969/announce',
    'udp://tracker.zer0day.to:1337/announce', 'udp://tracker.opentrackr.org:1337/announce',
    'http://tracker.opentrackr.org:1337/announce', 'udp://p4p.arenabg.com:1337/announce',
    'http://p4p.arenabg.com:1337/announce', 'udp://explodie.org:6969/announce',
    'udp://9.rarbg.com:2710/announce', 'http://explodie.org:6969/announce',
    'http://tracker.dler.org:6969/announce', 'udp://public.popcorn-tracker.org:6969/announce',
    'udp://tracker.internetwarriors.net:1337/announce', 'udp://ipv4.tracker.harry.lu:80/announce',
    'http://ipv4.tracker.harry.lu:80/announce', 'udp://mgtracker.org:2710/announce',
    'http://mgtracker.org:6969/announce', 'udp://tracker.mg64.net:6969/announce',
    'http://tracker.mg64.net:6881/announce', 'http://torrentsmd.com:8080/announce',
]


@pytest.fixture
def migrate(monkeypatch):
    """Run the normal migration path after settings have been loaded."""
    monkeypatch.setattr(app, 'CONFIG_VERSION', MedusaApp().CONFIG_VERSION)
    monkeypatch.setattr(app, 'TRACKERS_LIST', [])
    monkeypatch.setattr(app, 'instance', Mock())
    backup = Mock(return_value=True)
    monkeypatch.setattr(config.helpers, 'backup_versioned_file', backup)

    def run(trackers):
        app.TRACKERS_LIST = list(trackers)
        migrator = config.ConfigMigrator({'General': {'config_version': 12, 'trackers_list': list(trackers)}})
        migrator.migrate_config()
        return migrator, backup

    return run


def test_new_installation_adds_only_four_default_trackers(monkeypatch):
    monkeypatch.setattr(app, 'TRACKERS_LIST', MedusaApp().TRACKERS_LIST)
    provider = TorrentProvider('Example')
    provider.public = True

    trackers = parse_qs(provider._custom_trackers.lstrip('&'))['tr']

    assert len(trackers) == 4
    assert len(set(trackers)) == 4
    assert all(tracker.startswith('udp://') and tracker.endswith('/announce') for tracker in trackers)


def test_migrates_unchanged_legacy_defaults(migrate):
    migrator, backup = migrate(LEGACY_TRACKERS)

    assert len(app.TRACKERS_LIST) == 4
    assert app.TRACKERS_LIST == MedusaApp().TRACKERS_LIST
    assert migrator.config_version == 13
    backup.assert_called_once_with(app.CONFIG_FILE, 12)
    app.instance.save_config.assert_called_once_with()


@pytest.mark.parametrize('trackers', [
    [],
    ['udp://custom.example:1337/announce'],
    ['udp://custom{0}.example:1337/announce'.format(index) for index in range(8)],
    LEGACY_TRACKERS[:-1],
    LEGACY_TRACKERS + ['udp://extra.example:1337/announce'],
    list(reversed(LEGACY_TRACKERS)),
])
def test_migration_preserves_custom_and_empty_lists(migrate, trackers):
    migrate(trackers)

    assert app.TRACKERS_LIST == trackers
    provider = TorrentProvider('Example')
    provider.public = True
    assert parse_qs(provider._custom_trackers.lstrip('&')).get('tr', []) == trackers


def test_private_providers_receive_no_default_trackers(monkeypatch):
    monkeypatch.setattr(app, 'TRACKERS_LIST', MedusaApp().TRACKERS_LIST)
    provider = TorrentProvider('Private Example')
    provider.public = False

    assert provider._custom_trackers == ''
