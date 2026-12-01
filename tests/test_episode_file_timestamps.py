# coding=utf-8
"""Regression tests for unknown air dates changing file timestamps (#9128)."""

import os
import time
from datetime import date, datetime, timezone
from types import SimpleNamespace

from medusa import app, network_timezones
from medusa.tv.episode import Episode

from mock import Mock

import pytest


@pytest.fixture(params=['local', 'network'])
def episode_file(request, tmp_path, monkeypatch):
    """Exercise the timestamp routine against a real file and deterministic network data."""
    path = tmp_path / 'episode.mkv'
    path.write_bytes(b'episode contents')
    os.utime(str(path), (1600000000, 1600000000))
    monkeypatch.setattr(app, 'AIRDATE_EPISODES', True)
    monkeypatch.setattr(app, 'FILE_TIMESTAMP_TIMEZONE', request.param)
    monkeypatch.setattr(network_timezones, 'network_dict', {'Test Network': 'UTC'})
    monkeypatch.setattr(network_timezones, 'app_timezone', timezone.utc)
    parser = Mock(wraps=network_timezones.parse_date_time)
    monkeypatch.setattr(network_timezones, 'parse_date_time', parser)
    episode = SimpleNamespace(airdate=date.min, location=str(path),
                              series=SimpleNamespace(series_id=1, airs='20:00', network='Test Network'))
    return episode, path, parser


@pytest.mark.parametrize('airdate', [date.min, None])
def test_unknown_airdate_preserves_file_timestamps(episode_file, airdate):
    """Missing metadata must not convert the placeholder into a filesystem timestamp."""
    episode, path, parser = episode_file
    episode.airdate = airdate
    before = path.stat()

    Episode.airdate_modify_stamp(episode)

    after = path.stat()
    assert after.st_mtime_ns == before.st_mtime_ns
    assert after.st_atime_ns == before.st_atime_ns
    parser.assert_not_called()


def test_known_airdate_still_sets_timestamp(episode_file):
    """Keep normal air-date timestamp changes working in both configured modes."""
    episode, path, parser = episode_file
    episode.airdate = date(2025, 1, 26)
    expected = time.mktime(datetime(2025, 1, 26, 20, 0).timetuple())

    Episode.airdate_modify_stamp(episode)

    assert path.stat().st_mtime == expected
    assert path.stat().st_atime == expected
    parser.assert_called_once_with(episode.airdate.toordinal(), '20:00', 'Test Network')


def test_disabled_timestamp_changes_preserve_file(episode_file, monkeypatch):
    """Valid dates must not change files when the option is disabled."""
    episode, path, parser = episode_file
    episode.airdate = date(2025, 1, 26)
    monkeypatch.setattr(app, 'AIRDATE_EPISODES', False)
    before = path.stat()

    Episode.airdate_modify_stamp(episode)

    assert path.stat().st_mtime_ns == before.st_mtime_ns
    parser.assert_not_called()
