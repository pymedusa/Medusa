"""Regression tests for midnight releases and previous episode dates."""
import sqlite3
import threading
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock

from dateutil import tz

from medusa import common, network_timezones
from medusa.schedulers import episode_updater as updater
from medusa.server.api.v2 import series as series_api
from medusa.server.api.v2.series import SeriesHandler
from medusa.tv import series as series_module
from medusa.tv.series import Series, commit_episode_changes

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
    store = Mock()
    store.select.side_effect = lambda sql, args=None: connection.execute(sql, args or []).fetchall()

    def write(queries):
        with connection:
            return [connection.execute(*query) for query in queries]

    store.mass_action.side_effect = write
    monkeypatch.setattr(updater, 'DBConnection', lambda: store)
    monkeypatch.setattr(series_module.db, 'DBConnection', lambda: store)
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
    monkeypatch.setattr(network_timezones, 'app_timezone', local)
    monkeypatch.setattr(series_module, 'datetime', SimpleNamespace(date=FrozenDate, datetime=FrozenDatetime))
    networks = {'Test Network': 'America/Los_Angeles'}
    monkeypatch.setattr(updater, 'network_dict', networks)
    monkeypatch.setattr(network_timezones, 'network_dict', networks)
    monkeypatch.setattr(network_timezones, 'missing_network_timezones', set())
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
    ('fall-back-runtime', '2026-11-01T09:30:00+00:00', 'America/Los_Angeles', '2026-11-01', '1:30 AM', 'Test Network', 0, True),
    ('spring-gap-still-airing', '2026-03-08T11:29:00+00:00', 'UTC', '2026-03-08', '2:30 AM', 'Test Network', 0, False),
    ('spring-gap-finished', '2026-03-08T11:30:00+00:00', 'UTC', '2026-03-08', '2:30 AM', 'Test Network', 0, True),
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
    show = SimpleNamespace(indexer=1, indexerid=12, paused=False, next_airdate=None, xem_numbering=None, invalidate_prev_airdate=Mock(),
                           get_episode=lambda *args: episode, airs=airs, network=network, runtime=60,
                           airdate_offset=offset, default_ep_status=common.WANTED, name='Example')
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
    show = make_series()
    actual = show.prev_episode()
    assert actual == latest.toordinal(), 'Expected latest aired date {}, received {}'.format(latest, date.fromordinal(actual))


@pytest.mark.parametrize('instant,zone,network_zone,airs,airdate,expected', [
    ('2026-11-30T12:00:00+00:00', 'UTC', 'America/Los_Angeles', '11:00 PM', '2026-11-30', False),
    ('2026-11-30T01:00:00+00:00', 'UTC', 'America/Los_Angeles', '11:00 PM', '2026-11-29', False),
    ('2026-11-30T08:00:00+00:00', 'UTC', 'America/Los_Angeles', '11:00 PM', '2026-11-29', True),
    ('2026-11-29T23:00:00-08:00', 'America/Los_Angeles', 'Asia/Tokyo', '12:00 AM', '2026-11-30', True),
    ('2026-11-29T23:00:00-08:00', 'America/Los_Angeles', 'America/Los_Angeles', '12:00 AM', '2026-11-30', False),
    ('2026-11-01T08:29:00+00:00', 'America/Los_Angeles', 'America/Los_Angeles', '1:30 AM', '2026-11-01', False),
    ('2026-11-01T08:30:00+00:00', 'America/Los_Angeles', 'America/Los_Angeles', '1:30 AM', '2026-11-01', True),
    ('2026-11-01T09:15:00+00:00', 'America/Los_Angeles', 'America/Los_Angeles', '1:30 AM', '2026-11-01', True),
    ('2026-03-08T10:29:00+00:00', 'UTC', 'America/Los_Angeles', '2:30 AM', '2026-03-08', False),
    ('2026-03-08T10:30:00+00:00', 'UTC', 'America/Los_Angeles', '2:30 AM', '2026-03-08', True),
    ('2026-03-29T01:14:00+00:00', 'UTC', 'America/Nuuk', '11:15 PM', '2026-03-28', False),
    ('2026-03-29T01:15:00+00:00', 'UTC', 'America/Nuuk', '11:15 PM', '2026-03-28', True),
    ('2026-10-03T15:44:00+00:00', 'UTC', 'Australia/Lord_Howe', '2:15 AM', '2026-10-04', False),
    ('2026-10-03T15:45:00+00:00', 'UTC', 'Australia/Lord_Howe', '2:15 AM', '2026-10-04', True),
    ('2026-11-30T09:29:00+00:00', 'Asia/Tokyo', 'Invalid/Zone', '6:30 PM', '2026-11-30', False),
    ('2026-11-30T09:30:00+00:00', 'Asia/Tokyo', 'Invalid/Zone', '6:30 PM', '2026-11-30', True),
])
def test_previous_date_uses_network_airtime(database, monkeypatch, instant, zone, network_zone, airs, airdate, expected):
    """Compare network airtimes across calendar dates and timezones."""
    freeze(monkeypatch, instant, zone)
    network_timezones.network_dict['Test Network'] = network_zone
    latest = date.fromisoformat(airdate).toordinal()
    old = latest - 7
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, old, common.DOWNLOADED), (2, latest, common.WANTED)])
    show = make_series(airs=airs)
    assert show.prev_episode() == (latest if expected else old)


@pytest.mark.parametrize('day,airs,zone', [
    (date.min, '12:00 AM', 'Asia/Tokyo'),
    (date.max, '11:59 PM', 'America/Los_Angeles'),
])
def test_parse_airtime_at_date_limits(monkeypatch, day, airs, zone):
    """Keep boundary dates representable even when converting to UTC would overflow."""
    monkeypatch.setattr(network_timezones, 'network_dict', {'Test Network': zone})
    result = network_timezones.parse_date_time(day.toordinal(), airs, 'Test Network')
    assert result.date() == day
    assert result.tzinfo == tz.gettz(zone)


def make_series(airs='12:00 AM', indexer=1, series_id=12):
    """Build a series without indexer requests or application persistence."""
    show = Series.__new__(Series)
    show.__dict__.update(indexer=indexer, indexerid=series_id, _airs=airs, _prev_airdate_revision=None,
                         network='Test Network', _TV__ignored_properties=set(), _TV__dirty=False)
    return show


def test_previous_date_excludes_ineligible_episodes(database, monkeypatch):
    """Exclude specials, unknown airdates, unaired episodes and other shows."""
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
    assert show.prev_episode() == 0


def test_previous_date_changes_at_airtime(database, monkeypatch):
    """Include today's episode as soon as its network airtime passes."""
    freeze(monkeypatch, '2026-11-30T22:59:00-08:00', 'America/Los_Angeles')
    today = date(2026, 11, 30).toordinal()
    database.executemany('INSERT INTO tv_episodes VALUES (1, 12, 1, ?, ?, ?)',
                         [(1, today - 7, common.DOWNLOADED), (2, today, common.WANTED)])
    show = make_series(airs='11:00 PM')
    assert show.prev_airdate.date().toordinal() == today - 7
    freeze(monkeypatch, '2026-11-30T23:01:00-08:00', 'America/Los_Angeles')
    assert show.prev_airdate.date().toordinal() == today


@pytest.mark.parametrize('write_result', ['committed', 'failed', 'uncommitted'])
def test_previous_date_reflects_updater_commit(database, monkeypatch, write_result):
    """Show the new previous date only when the status update succeeds."""
    freeze(monkeypatch, '2026-11-30T01:00:00-08:00', 'America/Los_Angeles')
    today = date(2026, 11, 30).toordinal()
    database.execute('INSERT INTO tv_shows VALUES (0, 0)')
    shows = {}
    for indexer in (1, 3):
        database.executemany('INSERT INTO tv_episodes VALUES (?, 12, 1, ?, ?, ?)',
                             [(indexer, 1, today - 7, common.DOWNLOADED), (indexer, 2, today, common.UNAIRED)])
        show = make_series(indexer=indexer)
        show.__dict__.update(paused=False, runtime=60, airdate_offset=0, default_ep_status=common.WANTED, name='Example')
        episode = SimpleNamespace(season=1, lock=threading.RLock(), pretty_name=lambda: 'Example')
        episode.get_sql = lambda ep=episode, idx=indexer: (
            'UPDATE tv_episodes SET status = ? WHERE indexer = ? AND showid = 12 AND episode = 2', [ep.status, idx])
        show.get_episode = Mock(return_value=episode)
        shows[indexer] = show
    monkeypatch.setattr(updater.Show, 'find_by_id', lambda _, idx, series_id: shows[idx])
    monkeypatch.setattr(Series, 'next_airdate', property(lambda self: None))
    monkeypatch.setattr(Series, 'xem_numbering', property(lambda self: None))
    assert all(show.prev_airdate.date().toordinal() == today - 7 for show in shows.values())
    db = updater.DBConnection()
    if write_result == 'failed':
        db.mass_action.side_effect = OSError('write failed')
        with pytest.raises(OSError):
            updater.EpisodeUpdater().run()
    elif write_result == 'uncommitted':
        db.mass_action.side_effect = lambda *args: []
        updater.EpisodeUpdater().run()
    else:
        updater.EpisodeUpdater().run()
    expected = today if write_result == 'committed' else today - 7
    db.select.reset_mock()
    assert all(show.prev_airdate.date().toordinal() == expected for show in shows.values())
    assert db.select.call_count == (len(shows) if write_result == 'committed' else 0)


def test_committed_episode_edits_refresh_only_affected_shows(database, monkeypatch):
    """Single writes, corrections, moves and deletes update warm results on the next read."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    first, second = make_series(indexer=1), make_series(indexer=3)
    today = date(2026, 11, 30).toordinal()
    store = updater.DBConnection()
    assert first.prev_airdate is None and second.prev_airdate is None
    commit_episode_changes(store, [('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)', [today, common.DOWNLOADED])], [first])
    assert first.prev_airdate.date().toordinal() == today
    store.select.reset_mock()
    assert second.prev_airdate is None
    assert first.prev_airdate.date().toordinal() == today
    store.select.assert_not_called()
    commit_episode_changes(store, [('UPDATE tv_episodes SET airdate = ? WHERE indexer = 1', [today - 1])], [first])
    assert first.prev_airdate.date().toordinal() == today - 1
    commit_episode_changes(store, [('UPDATE tv_episodes SET indexer = 3 WHERE indexer = 1',)], [first, second])
    assert first.prev_airdate is None
    assert second.prev_airdate.date().toordinal() == today - 1
    commit_episode_changes(store, [('DELETE FROM tv_episodes WHERE indexer = 3',)], [second])
    assert second.prev_airdate is None


def test_rolled_back_episode_edit_keeps_warm_result(database, monkeypatch):
    """A later failed write rolls back both the data and the pending cache change."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    show = make_series()
    store = updater.DBConnection()
    assert show.prev_airdate is None
    with pytest.raises(sqlite3.OperationalError, match='no such column'):
        commit_episode_changes(store, [
            ('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)', [date(2026, 11, 30).toordinal(), common.WANTED]),
            ('UPDATE tv_episodes SET missing_column = 1',),
        ], [show])
    store.select.reset_mock()
    assert show.prev_airdate is None
    store.select.assert_not_called()


def series_list_handler(**arguments):
    """Run the actual list handler and paginator without a Tornado connection."""
    handler = object.__new__(SeriesHandler)
    handler.request = SimpleNamespace(query_arguments=arguments, path='/api/v2/series')
    handler.get_argument = lambda key, default=None: arguments.get(key, default)
    handler.set_header = Mock()
    handler._ok = lambda data, headers: (data, headers)
    return handler


@pytest.mark.parametrize('arguments, expected, serialized', [
    ({}, ['A1', 'A2'], ['A1', 'A2']),
    ({'page': '2'}, ['B', 'C'], ['B', 'C']),
    ({'sort': '-title'}, ['C', 'B'], ['C', 'B']),
    ({'sort': 'sortField'}, ['C', 'A2'], ['B', 'A1', 'C', 'A2']),
    ({'page': '3'}, [], []),
])
def test_series_page_serializes_visible_shows(monkeypatch, arguments, expected, serialized):
    """Keep title order, filters and page totals while avoiding work for off-page shows."""
    monkeypatch.setattr(series_api, 'build_series_projections',
                        lambda shows, **kwargs: {(show.indexer, show.series_id): {'xemNumbering': []} for show in shows})
    calls = []

    def show(name, sort_value, paused=False):
        def to_json(detailed, episodes, projection=None):
            calls.append(name)
            assert detailed and episodes
            return {'title': name[0], 'name': name, 'sortField': sort_value}
        return SimpleNamespace(indexer=1, series_id=name, title=name[0], paused=paused, to_json=to_json)

    shows = [show('B', 4), show('A1', 3), show('C', 1), show('A2', 2), show('D', 0, paused=True)]
    monkeypatch.setattr(updater.app, 'showList', shows)
    handler = series_list_handler(limit='2', paused='false', detailed='true', episodes='true', **arguments)
    data, headers = handler.get(None)
    assert [row['name'] for row in data] == expected
    assert calls == serialized
    assert headers['X-Pagination-Count'] == 4
    assert headers['X-Pagination-Total'] == 2


def test_series_list_reuses_previous_dates(database, monkeypatch, create_tvshow):
    """Serialize shows sharing an ID independently, including a show without an eligible date."""
    monkeypatch.setattr(series_api, 'build_series_projections',
                        lambda shows, **kwargs: {(show.indexer, show.series_id): {'xemNumbering': []} for show in shows})
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    today = date(2026, 11, 30).toordinal()
    shows = [create_tvshow(indexer=i, indexerid=12, network='Test Network') for i in (1, 3)]
    shows[0].airs = '12:00 AM'
    shows[1].airs = '11:00 PM'
    database.executemany('INSERT INTO tv_episodes VALUES (?, 12, 1, 1, ?, ?)',
                         [(i, today, common.DOWNLOADED) for i in (1, 3)])
    monkeypatch.setattr(updater.app, 'showList', shows)
    for prop in ('next_airdate', 'poster', 'banner'):
        monkeypatch.setattr(Series, prop, None)
    monkeypatch.setattr(Series, 'aliases_to_json', [])
    monkeypatch.setattr(Series, 'xem_numbering', {})
    handler = series_list_handler()
    result, _ = handler.get(None)
    select = updater.DBConnection().select
    assert select.call_count == len(shows)
    select.reset_mock()
    assert result == [show.to_json() for show in shows]
    assert handler.get(None)[0] == result
    select.assert_not_called()
    assert result[0]['prevAirDate'] is not None
    assert result[1]['prevAirDate'] is None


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
    """Refresh after six hours even when the cutoff and episode status haven't changed."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    clock = [0.0]
    # ttl_cache captures monotonic when the method is decorated.
    cached = Series._cached_prev_episode
    clock_cell = cached.__closure__[cached.__code__.co_freevars.index('monotonic')]
    monkeypatch.setattr(clock_cell, 'cell_contents', lambda: clock[0])
    show = make_series()
    assert show.prev_airdate is None
    clock[0] = 21599
    assert show.prev_airdate is None
    updater.DBConnection().select.assert_called_once()
    clock[0] = 21600
    assert show.prev_airdate is None
    assert updater.DBConnection().select.call_count == 2


def test_invalidation_during_previous_date_lookup(database, monkeypatch):
    """A read that finishes after invalidation cannot overwrite the refreshed date."""
    freeze(monkeypatch, '2026-11-30T12:00:00-08:00', 'America/Los_Angeles')
    show = make_series()
    today = date(2026, 11, 30).toordinal()

    def finish_old_read(cutoff):
        commit_episode_changes(updater.DBConnection(), [('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)',
                                                     [today, common.DOWNLOADED])], [show])
        show.prev_episode = Mock(return_value=today)
        assert show.prev_airdate.date().toordinal() == today
        return today - 7

    show.prev_episode = finish_old_read
    assert show.prev_airdate.date().toordinal() == today - 7
    assert show.prev_airdate.date().toordinal() == today
    show.prev_episode.assert_called_once()


def test_previous_date_loads_network_timezone_before_selecting_calendar_date(database, monkeypatch):
    """Use the network date even when the timezone table starts out uncached."""
    freeze(monkeypatch, '2026-11-29T23:00:00-08:00', 'America/Los_Angeles')
    monkeypatch.setattr(network_timezones, 'network_dict', None)
    monkeypatch.setattr(network_timezones, 'load_network_dict',
                        lambda: setattr(network_timezones, 'network_dict', {'Test Network': 'Asia/Tokyo'}))
    aired = date(2026, 11, 30).toordinal()
    database.execute('INSERT INTO tv_episodes VALUES (1, 12, 1, 1, ?, ?)', [aired, common.DOWNLOADED])
    assert make_series().prev_episode() == aired
