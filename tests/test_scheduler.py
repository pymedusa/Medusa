# coding=utf-8
"""Deterministic scheduler timing and status serialization tests."""
import datetime
from types import SimpleNamespace

from medusa import app
from medusa.schedulers import scheduler, utils

from mock.mock import Mock

import pytest


@pytest.fixture
def clock(monkeypatch):
    now = datetime.datetime(2026, 12, 3, 12)

    class FixedDatetime(datetime.datetime):
        @classmethod
        def now(cls):
            return now

    monkeypatch.setattr(scheduler, 'datetime', SimpleNamespace(datetime=FixedDatetime, timedelta=datetime.timedelta))
    return now


@pytest.mark.parametrize('alive,start,last_hour,seconds', [
    (False, None, 12, 0), (True, None, 12, 600), (True, None, 11, -3000),
    (True, datetime.time(13), 12, 3600), (True, datetime.time(10), 12, 79200),
])
def test_time_left(clock, alive, start, last_hour, seconds, monkeypatch):
    worker = scheduler.Scheduler(Mock(), start_time=start)
    worker.lastRun = clock.replace(hour=last_hour)
    monkeypatch.setattr(worker, 'is_alive', lambda: alive)
    assert worker.timeLeft().total_seconds() == seconds


def test_recommendation_hour_does_not_reschedule_library_updates(monkeypatch):
    """Changing recommendations must not trigger a second library update today."""
    library = scheduler.Scheduler(Mock(), start_time=datetime.time(11))
    recommendations = scheduler.Scheduler(Mock(), start_time=datetime.time(9))
    monkeypatch.setattr(app, 'show_update_scheduler', library)
    monkeypatch.setattr(app, 'recommended_show_update_scheduler', recommendations)
    monkeypatch.setattr(app, '_RECOMMENDED_SHOW_UPDATE_HOUR', 9)

    app.RECOMMENDED_SHOW_UPDATE_HOUR = 12

    assert library.start_time == datetime.time(11)
    assert recommendations.start_time == datetime.time(12)


@pytest.mark.parametrize('active', [False, True])
def test_force_respects_active_action(active):
    worker = scheduler.Scheduler(Mock(amActive=active))
    assert worker.forceRun() is (not active)
    assert worker.force is (not active)


@pytest.mark.parametrize('enabled,forced,seconds,expected', [
    (False, False, -1, False), (True, False, 1, False),
    (True, False, 0, True), (True, True, 60, True),
])
def test_run_one_cycle(clock, monkeypatch, enabled, forced, seconds, expected):
    action = Mock()
    worker = scheduler.Scheduler(action, silent=False)
    worker.lastRun = clock - datetime.timedelta(days=1)
    worker.enable, worker.force = enabled, forced
    monkeypatch.setattr(worker, 'timeLeft', lambda: datetime.timedelta(seconds=seconds))
    monkeypatch.setattr(worker.stop, 'wait', lambda seconds: worker.stop.set())
    worker.run()
    if expected:
        action.run.assert_called_once_with(forced)
        assert worker.lastRun == clock
    else:
        action.run.assert_not_called()
    assert worker.force is False
    assert not worker.stop.is_set()


def test_action_errors_reach_exception_handler(monkeypatch):
    error = RuntimeError('failed job')
    action = Mock()
    action.run.side_effect = error
    worker = scheduler.Scheduler(action)
    worker.enable = True
    handler = Mock()
    monkeypatch.setattr(scheduler.exception_handler, 'handle', handler)
    worker._run_if_due()
    handler.assert_called_once_with(error)


@pytest.fixture
def status_env(monkeypatch):
    action = Mock(amActive=False)
    action.is_backlog_paused.return_value = False
    action.is_backlog_in_progress.return_value = False
    action.is_dailysearch_in_progress.return_value = False
    action.is_proper_search_in_progress.return_value = False
    action.queue_length.return_value = 3
    worker = Mock(action=action, enable=True, silent=True, start_time=datetime.time(12),
                  cycleTime=datetime.timedelta(minutes=10), lastRun=datetime.datetime(2026, 12, 3, 11, 0, 0, 42))
    worker.is_alive.return_value = True
    worker.timeLeft.return_value = datetime.timedelta(seconds=45)
    for _, _, attr in utils.all_schedulers:
        monkeypatch.setattr(utils.app, attr, worker)
    monkeypatch.setattr(utils.sbdatetime, 'convert_to_setting', lambda value: value)
    return worker


def test_scheduler_status_fields(status_env):
    assert utils.scheduler_by_key('searchQueue') == {
        'key': 'searchQueue', 'name': 'Search Queue', 'isAlive': True, 'isEnabled': True,
        'isActive': False, 'startTime': '12:00:00', 'cycleTime': 600, 'nextRun': 45,
        'lastRun': '2026-12-03T11:00:00', 'isSilent': True, 'queueLength': 3,
    }
    assert len(utils.generate_schedulers()) == len(utils.all_schedulers)


def test_disabled_and_uninitialized_status(status_env, monkeypatch):
    status_env.enable = False
    status_env.start_time = None
    status_env.cycleTime = datetime.timedelta(0)
    status_env.action = SimpleNamespace()
    result = utils.scheduler_by_key('episodeUpdater')
    assert result['isActive'] is None
    assert result['nextRun'] is result['startTime'] is result['cycleTime'] is None
    monkeypatch.setattr(utils.app, 'episode_update_scheduler', None)
    assert utils.scheduler_by_key('episodeUpdater') == {'key': 'episodeUpdater', 'name': 'Episode Updater'}
    with pytest.raises(KeyError, match='Scheduler not found'):
        utils.scheduler_by_key('nonexistent')


@pytest.mark.parametrize('key,method', [
    ('backlog', 'is_backlog_in_progress'), ('dailySearch', 'is_dailysearch_in_progress'),
    ('properFinder', 'is_proper_search_in_progress'),
])
def test_queue_activity_overrides_idle_scheduler(status_env, key, method):
    getattr(status_env.action, method).return_value = True
    assert utils.scheduler_by_key(key)['isActive'] is True
    status_env.action.is_backlog_paused.return_value = True
    assert utils.scheduler_by_key('backlog')['isEnabled'] == 'Paused'
