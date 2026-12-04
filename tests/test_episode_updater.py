# coding=utf-8
"""Exercise episode eligibility without network requests or a live database."""

import threading
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from medusa import common
from medusa.helper.exceptions import MultipleShowObjectsException
from medusa.schedulers import episode_updater

from mock.mock import Mock

import pytest


TODAY = date(2026, 12, 3)
NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


@pytest.fixture
def updater_env(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    monkeypatch.setattr(episode_updater, 'date', FixedDate)
    monkeypatch.setattr(episode_updater, 'datetime', FixedDatetime)
    monkeypatch.setattr(episode_updater, 'network_dict', {'Test Network': 'UTC'})
    refresh = Mock()
    monkeypatch.setattr(episode_updater, 'update_network_dict', refresh)
    monkeypatch.setattr(episode_updater, 'MedusaSession', Mock())
    parse_time = Mock(return_value=NOW - timedelta(hours=1))
    monkeypatch.setattr(episode_updater, 'parse_date_time', parse_time)

    episodes = []
    offsets = [{'offsets': 0, 'min_offset': None}]
    db = Mock()
    db.mass_action.return_value = [1]
    db.select.side_effect = lambda *args: offsets if len(args) == 1 else episodes
    monkeypatch.setattr(episode_updater, 'DBConnection', Mock(return_value=db))
    shows = []
    monkeypatch.setattr(episode_updater.app, 'showList', shows)
    find_show = Mock()
    monkeypatch.setattr(episode_updater.Show, 'find_by_id', find_show)

    def add_episode(season=1, number=1, airdate=TODAY, **show_options):
        episode = SimpleNamespace(season=season, status=common.UNAIRED,
                                  lock=threading.Lock(), pretty_name=Mock(return_value='Test episode'))
        episode.get_sql = Mock(side_effect=lambda: ('UPDATE episode SET status = ?', [episode.status]))
        show = SimpleNamespace(indexer=1, indexerid=42, paused=False, airs='11:00', network='Test Network',
                               runtime='60', airdate_offset=0, default_ep_status=common.WANTED,
                               name='Test show', invalidate_prev_airdate=Mock(), prev_airdate=None, next_airdate=None, xem_numbering=None,
                               get_episode=Mock(return_value=episode))
        show.__dict__.update(show_options)
        shows.append(show)
        find_show.return_value = show
        episodes.append({'indexer': 1, 'showid': 42, 'airdate': airdate.toordinal(),
                         'season': season, 'episode': number})
        return show, episode

    return SimpleNamespace(updater=episode_updater.EpisodeUpdater(), db=db, episodes=episodes,
                           offsets=offsets, refresh=refresh, parse_time=parse_time,
                           find_show=find_show, add_episode=add_episode, shows=shows)


@pytest.mark.parametrize('minutes_since_start,runtime,offset,eligible', [
    (59, '60', 0, False),
    (60, '60', 0, True),
    (61, '60', 0, True),
    (119, '60', 1, False),
    (120, '60', 1, True),
    (-1, '60', -1, False),
    (0, '60', -1, True),
    (59, 'unknown', 0, False),
    (60, 'unknown', 0, True),
])
def test_airtime_runtime_and_offset(updater_env, minutes_since_start, runtime, offset, eligible):
    env = updater_env
    show, episode = env.add_episode(runtime=runtime, airdate_offset=offset)
    # Return a different timezone to exercise conversion before comparing times.
    env.parse_time.return_value = (NOW - timedelta(minutes=minutes_since_start)).astimezone(
        timezone(timedelta(hours=5, minutes=30)))

    env.updater.run()

    env.parse_time.assert_called_once_with(TODAY.toordinal(), show.airs, show.network)
    assert episode.status == (common.WANTED if eligible else common.UNAIRED)
    if eligible:
        env.db.mass_action.assert_called_once_with([('UPDATE episode SET status = ?', [common.WANTED])])
    else:
        episode.get_sql.assert_not_called()
        env.db.mass_action.assert_not_called()
    assert env.updater.amActive is False


@pytest.mark.parametrize('airs,network', [('', 'Test Network'), ('11:00', ''), ('', '')])
@pytest.mark.parametrize('days_from_today,eligible', [(-1, True), (0, True), (1, False)])
def test_missing_airtime_uses_calendar_date(updater_env, airs, network, days_from_today, eligible):
    env = updater_env
    _, episode = env.add_episode(airdate=TODAY + timedelta(days=days_from_today), airs=airs, network=network)

    env.updater.run()

    env.parse_time.assert_not_called()
    assert episode.status == (common.WANTED if eligible else common.UNAIRED)
    assert env.db.mass_action.called is eligible


@pytest.mark.parametrize('season,default_status,expected', [
    (0, common.WANTED, common.SKIPPED),
    (1, common.WANTED, common.WANTED),
    (1, common.SKIPPED, common.SKIPPED),
])
def test_episode_status_and_lock(updater_env, season, default_status, expected):
    env = updater_env
    show, episode = env.add_episode(season=season, default_ep_status=default_status)

    def serialize():
        assert episode.lock.locked()
        return ('UPDATE episode SET status = ?', [episode.status])

    episode.get_sql.side_effect = serialize
    env.updater.run()

    show.get_episode.assert_called_once_with(season, 1)
    assert episode.status == expected
    assert not episode.lock.locked()
    env.db.mass_action.assert_called_once_with([('UPDATE episode SET status = ?', [expected])])


@pytest.mark.parametrize('reason', ['paused', 'missing', 'ambiguous'])
def test_unavailable_show_is_skipped(updater_env, reason):
    env = updater_env
    show, episode = env.add_episode(paused=reason == 'paused')
    if reason == 'missing':
        env.find_show.return_value = None
    elif reason == 'ambiguous':
        env.find_show.side_effect = MultipleShowObjectsException()

    env.updater.run()

    show.get_episode.assert_not_called()
    assert episode.status == common.UNAIRED
    env.db.mass_action.assert_not_called()
    assert env.updater.amActive is False


@pytest.mark.parametrize('offset_rows,extra_days', [
    ([], 0),
    ([{'offsets': 0, 'min_offset': None}], 0),
    ([{'offsets': 1, 'min_offset': -1}], 1),
    ([{'offsets': 2, 'min_offset': -24}], 1),
    ([{'offsets': 2, 'min_offset': -25}], 2),
])
def test_search_window_rounds_negative_offsets_up(updater_env, offset_rows, extra_days):
    env = updater_env
    env.offsets[:] = offset_rows

    env.updater.run()

    assert env.db.select.call_args.args[1] == [common.UNAIRED, (TODAY + timedelta(days=1 + extra_days)).toordinal()]
    env.refresh.assert_not_called()
    env.db.mass_action.assert_not_called()
    assert env.updater.amActive is False


@pytest.mark.parametrize('refresh_succeeds,window_days', [(False, 2), (True, 1)])
def test_empty_network_cache_is_refreshed(updater_env, monkeypatch, refresh_succeeds, window_days):
    env = updater_env
    networks = {}
    monkeypatch.setattr(episode_updater, 'network_dict', networks)
    if refresh_succeeds:
        env.refresh.side_effect = lambda: networks.update({'Test Network': 'UTC'})

    env.updater.run()

    env.refresh.assert_called_once_with()
    assert env.db.select.call_args.args[1] == [common.UNAIRED, (TODAY + timedelta(days=window_days)).toordinal()]


def test_multiple_episodes_are_saved_in_one_batch(updater_env):
    env = updater_env
    show, first = env.add_episode()
    _, second = env.add_episode(number=2)
    env.find_show.return_value = show
    show.get_episode.side_effect = [first, second]

    env.updater.run()

    env.find_show.assert_called_once_with(env.shows, 1, 42)
    assert first.status == second.status == common.WANTED
    env.db.mass_action.assert_called_once_with([
        ('UPDATE episode SET status = ?', [common.WANTED]),
        ('UPDATE episode SET status = ?', [common.WANTED]),
    ])


def test_same_numeric_show_id_on_different_indexers_is_not_reused(updater_env):
    env = updater_env
    first_show, first_episode = env.add_episode()
    second_show, second_episode = env.add_episode(indexer=4, default_ep_status=common.SKIPPED)
    env.episodes[1]['indexer'] = 4
    env.find_show.side_effect = [first_show, second_show]

    env.updater.run()

    assert env.find_show.call_count == 2
    assert first_episode.status == common.WANTED
    assert second_episode.status == common.SKIPPED
    env.db.mass_action.assert_called_once_with([
        ('UPDATE episode SET status = ?', [common.WANTED]),
        ('UPDATE episode SET status = ?', [common.SKIPPED]),
    ])


@pytest.mark.parametrize('stage', ['read', 'write', 'timezone'])
def test_errors_release_active_state(updater_env, stage):
    env = updater_env
    env.add_episode()
    target = {'read': env.db.select, 'write': env.db.mass_action, 'timezone': env.parse_time}[stage]
    target.side_effect = RuntimeError('dependency failed')
    with pytest.raises(RuntimeError, match='dependency failed'):
        env.updater.run()
    assert env.updater.amActive is False
