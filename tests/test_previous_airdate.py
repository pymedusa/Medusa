"""Regression tests for midnight releases and previous episode dates."""
import sqlite3
import threading
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock

from dateutil import tz

from medusa import common, network_timezones
from medusa.schedulers import episode_updater as updater
from medusa.tv import series as series_module
from medusa.tv.series import Series

import pytest


@pytest.fixture
def database(monkeypatch):
    """Provide isolated SQL storage while exercising production queries."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE tv_shows (paused INTEGER, airdate_offset INTEGER);
        CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER,
                                 episode INTEGER, airdate INTEGER, status INTEGER);
    """)
    db = Mock()
    db.select.side_effect = lambda sql, args=None: connection.execute(sql, args or []).fetchall()

    def write(queries):
        with connection:
            return [connection.execute(sql, args) for sql, args in queries]
    db.mass_action.side_effect = write
    monkeypatch.setattr(updater, 'DBConnection', lambda: db)
    monkeypatch.setattr(series_module.db, 'DBConnection', lambda: db)
    yield connection
    connection.close()


def freeze(monkeypatch, instant, local_zone):
    """Control local and network time without live timezone lookups."""
    local = tz.gettz(local_zone)
    now = datetime.fromisoformat(instant).astimezone(local)

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return now.date()

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, zone=None):
            return now.astimezone(zone) if zone else now.replace(tzinfo=None)
    monkeypatch.setattr(updater, 'date', FrozenDate)
    monkeypatch.setattr(updater, 'datetime', FrozenDatetime)
    monkeypatch.setattr(updater, 'app_timezone', local)
    monkeypatch.setattr(network_timezones, 'app_timezone', local)
    monkeypatch.setattr(series_module, 'datetime', SimpleNamespace(date=FrozenDate, datetime=FrozenDatetime))
    networks = {'Test Network': 'America/Los_Angeles'}
    monkeypatch.setattr(updater, 'network_dict', networks)
    monkeypatch.setattr(network_timezones, 'network_dict', networks)
    monkeypatch.setattr(updater, 'update_network_dict', Mock(side_effect=AssertionError('No live network lookups')))


CASES = [
    ('no-network-tomorrow', '2026-11-30T12:00:00-08:00', 'America/Los_Angeles', '2026-12-01', '12:00 AM', '', 0, False),
    ('no-network-two-days-ahead', '2026-11-30T12:00:00-08:00', 'America/Los_Angeles', '2026-12-02', '12:00 AM', '', 0, False),
    ('no-network-today', '2026-11-30T12:00:00-08:00', 'America/Los_Angeles', '2026-11-30', '12:00 AM', '', 0, True),
    ('no-airtime-tomorrow', '2026-11-30T12:00:00-08:00', 'America/Los_Angeles', '2026-12-01', '', 'Test Network', 0, False),
    ('midnight-tomorrow', '2026-11-30T12:00:00-08:00', 'America/Los_Angeles', '2026-12-01', '12:00 AM', 'Test Network', 0, False),
    ('midnight-still-airing', '2026-11-30T00:30:00-08:00', 'America/Los_Angeles', '2026-11-30', '12:00 AM', 'Test Network', 0, False),
    ('midnight-finished', '2026-11-30T01:00:00-08:00', 'America/Los_Angeles', '2026-11-30', '12:00 AM', 'Test Network', 0, True),
    ('24-hour-midnight', '2026-11-30T01:00:00-08:00', 'America/Los_Angeles', '2026-11-30', '00:00', 'Test Network', 0, True),
    ('utc-before-pacific-finish', '2026-11-30T08:59:00+00:00', 'UTC', '2026-11-30', '12:00 AM', 'Test Network', 0, False),
    ('utc-at-pacific-finish', '2026-11-30T09:00:00+00:00', 'UTC', '2026-11-30', '12:00 AM', 'Test Network', 0, True),
    ('summer-pacific-to-utc', '2026-07-15T08:00:00+00:00', 'UTC', '2026-07-15', '12:00 AM', 'Test Network', 0, True),
    ('offset-delay-not-yet', '2026-11-30T02:59:00-08:00', 'America/Los_Angeles', '2026-11-30', '12:00 AM', 'Test Network', 2, False),
    ('offset-delay-finished', '2026-11-30T03:00:00-08:00', 'America/Los_Angeles', '2026-11-30', '12:00 AM', 'Test Network', 2, True),
    ('negative-offset-early-search', '2026-11-29T23:00:00-08:00', 'America/Los_Angeles', '2026-11-30', '12:00 AM', 'Test Network', -2, True),
]


@pytest.mark.parametrize('label,instant,zone,airdate,airs,network,offset,wanted', CASES, ids=[c[0] for c in CASES])
def test_airdate_status_transition(database, monkeypatch, label, instant, zone, airdate, airs, network, offset, wanted):
    """Keep the existing future-airdate, midnight and offset protections."""
    freeze(monkeypatch, instant, zone)
    database.execute('INSERT INTO tv_shows VALUES (0, ?)', [offset])
    database.execute('INSERT INTO tv_episodes VALUES (1, 12, 1, 2, ?, ?)', [date.fromisoformat(airdate).toordinal(), common.UNAIRED])
    episode = SimpleNamespace(season=1, status=common.UNAIRED, lock=threading.RLock(), pretty_name=lambda: 'Example S01E02')
    episode.get_sql = lambda: ('UPDATE tv_episodes SET status = ? WHERE indexer = 1 AND showid = 12 AND episode = 2', [episode.status])
    show = SimpleNamespace(indexerid=12, paused=False, prev_airdate=None, next_airdate=None, xem_numbering=None,
                           get_episode=lambda *args: episode, airs=airs, network=network, runtime=60,
                           airdate_offset=offset, default_ep_status=common.WANTED, name='Example', invalidate_prev_airdate=Mock())
    monkeypatch.setattr(updater.Show, 'find_by_id', lambda *args: show)
    updater.EpisodeUpdater().run()
    actual = database.execute('SELECT status FROM tv_episodes').fetchone()[0]
    assert actual == (common.WANTED if wanted else common.UNAIRED)


@pytest.mark.parametrize('status', [common.WANTED, common.DOWNLOADED], ids=['wanted', 'downloaded'])
@pytest.mark.parametrize('aired_today', [False, True], ids=['yesterday-control', 'midnight-today'])
def test_previous_episode_includes_finished_midnight_release(database, monkeypatch, status, aired_today):
    """Include an episode that has aired today in previous-episode selection."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    latest = date(2026, 11, 30) if aired_today else date(2026, 11, 29)
    old = date(2026, 11, 23)
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, old.toordinal(), common.DOWNLOADED), (2, latest.toordinal(), status)])
    show = Series.__new__(Series)
    show.__dict__.update(indexer=1, indexerid=12, _prev_aired=old.toordinal(), _airs='12:00 AM', network='Test Network')
    actual = show.prev_episode()
    assert actual == latest.toordinal(), 'Expected latest aired date {}, received {}'.format(latest, date.fromordinal(actual))


@pytest.mark.parametrize('instant,zone,network_zone,airs,airdate,expected', [
    ('2026-11-30T12:00:00+00:00', 'UTC', 'America/Los_Angeles', '11:00 PM', '2026-11-30', False),
    ('2026-11-30T01:00:00+00:00', 'UTC', 'America/Los_Angeles', '11:00 PM', '2026-11-29', False),
    ('2026-11-30T08:00:00+00:00', 'UTC', 'America/Los_Angeles', '11:00 PM', '2026-11-29', True),
    ('2026-11-29T23:00:00-08:00', 'America/Los_Angeles', 'Asia/Tokyo', '12:00 AM', '2026-11-30', True),
    ('2026-11-29T23:00:00-08:00', 'America/Los_Angeles', 'America/Los_Angeles', '12:00 AM', '2026-11-30', False),
])
def test_previous_date_uses_network_airtime(database, monkeypatch, instant, zone, network_zone, airs, airdate, expected):
    """Compare network airtimes across calendar dates and timezones."""
    freeze(monkeypatch, instant, zone)
    network_timezones.network_dict['Test Network'] = network_zone
    latest = date.fromisoformat(airdate).toordinal()
    old = date(2026, 11, 23).toordinal()
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, old, common.DOWNLOADED), (2, latest, common.WANTED)])
    show = make_series(airs=airs)
    assert show.prev_episode() == (latest if expected else old)


def make_series(airs='12:00 AM', indexer=1, series_id=12):
    """Build a series without indexer requests or application persistence."""
    show = Series.__new__(Series)
    show.__dict__.update(indexer=indexer, indexerid=series_id, _prev_aired=0, _airs=airs,
                         network='Test Network', _TV__ignored_properties=set(), _TV__dirty=False)
    return show


def test_previous_date_clears_stale_result_and_excludes_specials(database, monkeypatch):
    """Exclude unrelated and unaired episodes and reset an obsolete result."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    today = date(2026, 11, 30).toordinal()
    database.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, 1, ?, ?)', [
        (1, 12, 0, today, common.DOWNLOADED),
        (1, 12, 1, today, common.UNAIRED),
        (3, 12, 1, today, common.DOWNLOADED),
        (1, 13, 1, today, common.DOWNLOADED),
        (1, 12, 1, 1, common.WANTED),
    ])
    show = make_series()
    show._prev_aired = today - 7
    assert show.prev_episode() == 0


def test_cached_previous_date_changes_at_airtime(database, monkeypatch):
    """Expire the cached selection when a new airdate becomes eligible."""
    freeze(monkeypatch, '2026-11-30T22:59:00-08:00', 'America/Los_Angeles')
    today = date(2026, 11, 30).toordinal()
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, today - 7, common.DOWNLOADED), (2, today, common.WANTED)])
    show = make_series(airs='11:00 PM')
    assert show.prev_airdate.date().toordinal() == today - 7
    freeze(monkeypatch, '2026-11-30T23:01:00-08:00', 'America/Los_Angeles')
    assert show.prev_airdate.date().toordinal() == today


@pytest.mark.parametrize('write_result', ['committed', 'failed', 'uncommitted'])
def test_updater_invalidates_previous_date_after_commit(database, monkeypatch, write_result):
    """Invalidate the cached date only after the status transaction commits."""
    freeze(monkeypatch, '2026-11-30T01:00:00-08:00', 'America/Los_Angeles')
    today = date(2026, 11, 30).toordinal()
    database.execute('INSERT INTO tv_shows VALUES (0, 0)')
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, today - 7, common.DOWNLOADED), (2, today, common.UNAIRED)])
    show = make_series()
    show.__dict__.update(paused=False, runtime=60, airdate_offset=0, default_ep_status=common.WANTED, name='Example')
    monkeypatch.setattr(Series, 'next_airdate', property(lambda self: None))
    monkeypatch.setattr(Series, 'xem_numbering', property(lambda self: None))
    episode = SimpleNamespace(season=1, status=common.UNAIRED, lock=threading.RLock(), pretty_name=lambda: 'Example')
    episode.get_sql = lambda: ('UPDATE tv_episodes SET status = ? WHERE indexer = 1 AND showid = 12 AND episode = 2', [episode.status])
    show.get_episode = lambda *args: episode
    monkeypatch.setattr(updater.Show, 'find_by_id', lambda *args: show)
    assert show.prev_airdate.date().toordinal() == today - 7
    invalidate = Mock(wraps=show.invalidate_prev_airdate)
    show.invalidate_prev_airdate = invalidate
    db = updater.DBConnection()
    if write_result == 'failed':
        db.mass_action.side_effect = OSError('write failed')
        with pytest.raises(OSError):
            updater.EpisodeUpdater().run()
    elif write_result == 'uncommitted':
        db.mass_action.side_effect = lambda *args: []
        updater.EpisodeUpdater().run()
    else:
        original = db.mass_action.side_effect

        def commit(queries):
            invalidate.assert_not_called()
            return original(queries)
        db.mass_action.side_effect = commit
        updater.EpisodeUpdater().run()
    if write_result == 'committed':
        invalidate.assert_called_once()
        assert show.prev_airdate.date().toordinal() == today
    else:
        invalidate.assert_not_called()
        assert show.prev_airdate.date().toordinal() == today - 7


def test_previous_date_cache_avoids_repeated_queries(database, monkeypatch):
    """Reuse the previous date without querying on every page render."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    database.execute('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)',
                     [date(2026, 11, 29).toordinal(), common.DOWNLOADED])
    show = make_series()
    assert show.prev_airdate is not None
    db = updater.DBConnection()
    db.select.reset_mock()
    for _ in range(10):
        assert show.prev_airdate is not None
    db.select.assert_not_called()


@pytest.mark.parametrize('airs,network', [('', 'Test Network'), ('12:00 AM', '')])
def test_previous_date_without_schedule_uses_local_calendar(database, monkeypatch, airs, network):
    """Keep unknown schedules on the local date, matching episode status updates."""
    freeze(monkeypatch, '2026-11-29T23:00:00-08:00', 'America/Los_Angeles')
    network_timezones.network_dict['Test Network'] = 'Asia/Tokyo'
    today = date(2026, 11, 29).toordinal()
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, today, common.DOWNLOADED), (2, today + 1, common.WANTED)])
    show = make_series(airs=airs)
    show.network = network
    assert show.prev_episode() == today


def test_previous_date_cache_expires(database, monkeypatch):
    """Expire an unchanged calendar-date cache after its existing six-hour TTL."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    clock = [0.0]
    monkeypatch.setattr(series_module, 'monotonic', lambda: clock[0])
    today = date(2026, 11, 30).toordinal()
    database.execute('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)', [today - 7, common.DOWNLOADED])
    show = make_series()
    assert show.prev_airdate.date().toordinal() == today - 7
    database.execute('INSERT INTO tv_episodes VALUES (1, 12, 1, 2, ?, ?)', [today, common.DOWNLOADED])
    clock[0] = 21599.0
    assert show.prev_airdate.date().toordinal() == today - 7
    clock[0] = 21600.0
    assert show.prev_airdate.date().toordinal() == today


def test_previous_date_loads_network_timezone_before_selecting_calendar_date(database, monkeypatch):
    """Use the network date even when the timezone table starts out uncached."""
    freeze(monkeypatch, '2026-11-29T23:00:00-08:00', 'America/Los_Angeles')
    monkeypatch.setattr(network_timezones, 'network_dict', None)
    monkeypatch.setattr(network_timezones, 'load_network_dict',
                        lambda: setattr(network_timezones, 'network_dict', {'Test Network': 'Asia/Tokyo'}))
    aired = date(2026, 11, 30).toordinal()
    database.execute('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)', [aired, common.DOWNLOADED])
    assert make_series().prev_episode() == aired
