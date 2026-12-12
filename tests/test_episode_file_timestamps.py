# coding=utf-8
"""Regression tests for unknown air dates changing file timestamps (#9128)."""

import os
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from dateutil.tz import tzutc

from medusa import app, network_timezones
from medusa.tv.episode import Episode

from mock import Mock

import pytest


@pytest.fixture(params=['local', 'network'])
def episode_file(request, tmp_path, monkeypatch):
    """Exercise the timestamp routine against a real file and deterministic network data."""
    path = tmp_path / 'episode.mkv'
    path.write_bytes(b'episode contents')
    os.utime(path, (1_600_000_000, 1_600_000_100))
    monkeypatch.setattr(app, 'AIRDATE_EPISODES', True)
    monkeypatch.setattr(app, 'FILE_TIMESTAMP_TIMEZONE', request.param)
    monkeypatch.setattr(network_timezones, 'network_dict', {'Test Network': 'UTC'})
    monkeypatch.setattr(network_timezones, 'app_timezone', timezone(timedelta(hours=6)))
    parser = Mock(wraps=network_timezones.parse_date_time)
    monkeypatch.setattr(network_timezones, 'parse_date_time', parser)
    episode = Episode(None, 1, 1, filepath=str(path))
    episode.series = SimpleNamespace(series_id=1, airs='20:00', network='Test Network')
    return episode, path, parser


@pytest.mark.parametrize('airdate', [date.min, None])
def test_unknown_airdate_preserves_file_timestamps(episode_file, airdate):
    """Missing metadata must not convert the placeholder into a filesystem timestamp."""
    episode, path, parser = episode_file
    episode.airdate = airdate
    before = path.stat()

    episode.airdate_modify_stamp()

    after = path.stat()
    assert after.st_mtime_ns == before.st_mtime_ns
    assert after.st_atime_ns == before.st_atime_ns
    parser.assert_not_called()


def test_known_airdate_still_sets_timestamp(episode_file):
    """Keep normal air-date timestamp changes working in both configured modes."""
    episode, path, parser = episode_file
    episode.airdate = date(2025, 1, 26)
    # 20:00 UTC airs at 02:00 the following day in the configured local zone.
    if app.FILE_TIMESTAMP_TIMEZONE == 'local':
        wall_time = datetime(2025, 1, 27, 2)
    else:
        wall_time = datetime(2025, 1, 26, 20, tzinfo=tzutc())
    expected = time.mktime(wall_time.timetuple())

    episode.airdate_modify_stamp()

    assert path.stat().st_mtime == expected
    assert path.stat().st_atime == expected
    parser.assert_called_once_with(episode.airdate.toordinal(), '20:00', 'Test Network')


def test_disabled_timestamp_changes_preserve_file(episode_file, monkeypatch):
    """Valid dates must not change files when the option is disabled."""
    episode, path, parser = episode_file
    episode.airdate = date(2025, 1, 26)
    monkeypatch.setattr(app, 'AIRDATE_EPISODES', False)
    before = path.stat()

    episode.airdate_modify_stamp()

    assert path.stat().st_mtime_ns == before.st_mtime_ns
    assert path.stat().st_atime_ns == before.st_atime_ns
    parser.assert_not_called()


def test_missing_series_preserves_file(episode_file):
    """An episode without a series has no network airtime to apply."""
    episode, path, parser = episode_file
    episode.series = None
    episode.airdate = date(2025, 1, 26)
    before = path.stat()

    episode.airdate_modify_stamp()

    assert path.stat().st_mtime_ns == before.st_mtime_ns
    assert path.stat().st_atime_ns == before.st_atime_ns
    parser.assert_not_called()


def test_reapplying_airdate_preserves_access_time(episode_file):
    """A subsequent post-processing pass should leave an already stamped file alone."""
    episode, path, _ = episode_file
    episode.airdate = date(2025, 1, 26)
    episode.airdate_modify_stamp()
    os.utime(path, ns=(1_600_000_000_000_000_000, path.stat().st_mtime_ns))
    before = path.stat()

    episode.airdate_modify_stamp()

    assert path.stat().st_atime_ns == before.st_atime_ns
    assert path.stat().st_mtime_ns == before.st_mtime_ns
