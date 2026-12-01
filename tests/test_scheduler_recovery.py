# coding=utf-8
"""Regression coverage for scheduled tasks stopping after transient errors (#6539)."""

import datetime
import errno
import sqlite3
import threading
from types import SimpleNamespace

from medusa import app
from medusa.schedulers import scheduler as scheduler_module
from medusa.search.daily import DailySearcher

from mock import Mock

import pytest

from requests.exceptions import ConnectionError


@pytest.fixture
def clock(monkeypatch):
    """Advance scheduler time deterministically without running background threads."""
    state = SimpleNamespace(now=datetime.datetime(2026, 1, 1, 12, 0, 1))

    class Clock(datetime.datetime):
        @classmethod
        def now(cls):
            return state.now

    monkeypatch.setattr(scheduler_module, 'datetime', SimpleNamespace(datetime=Clock, timedelta=datetime.timedelta))
    return state


@pytest.mark.parametrize('error', [
    sqlite3.OperationalError('disk I/O error'),
    OSError(errno.EIO, 'Input/output error'),
    ConnectionError('Network unavailable after resume'),
    RuntimeError('Task failed'),
])
@pytest.mark.parametrize('forced', [False, True])
@pytest.mark.parametrize('daily', [False, True])
def test_failed_task_recovers_at_next_scheduled_run(clock, monkeypatch, error, forced, daily):
    """Report failures once, clear busy/force state, and wait for the normal schedule."""
    calls = []
    initial = clock.now
    action = SimpleNamespace(amActive=False)
    interval = datetime.timedelta(days=1) if daily else datetime.timedelta(seconds=4)
    scheduler = scheduler_module.Scheduler(action, cycleTime=interval,
                                           start_time=datetime.time(12) if daily else None)
    scheduler.lastRun = initial - interval
    scheduler.enable = True
    scheduler.force = forced
    monkeypatch.setattr(scheduler, 'is_alive', lambda: True)
    report = Mock()
    monkeypatch.setattr(scheduler_module.exception_handler, 'handle', report)

    def run(force):
        assert not action.amActive
        action.amActive = True
        calls.append((clock.now, force))
        if len(calls) == 1:
            raise error
        action.amActive = False
        scheduler.stop.set()

    action.run = run
    ticks = []

    def tick(seconds):
        ticks.append(clock.now)
        assert not action.amActive
        assert not scheduler.force
        clock.now += interval / 4
        if len(ticks) > 5:
            scheduler.stop.set()

    monkeypatch.setattr(scheduler_module.time, 'sleep', tick)
    scheduler.run()

    assert calls == [(initial, forced), (initial + interval, False)]
    assert len(ticks) == 5
    assert scheduler.lastRun == initial + interval
    report.assert_called_once_with(error)
    assert scheduler.forceRun() is True


def test_daily_search_can_enqueue_after_a_failure(clock, monkeypatch):
    """A real daily-search action must not remain stuck behind its busy flag."""
    error = sqlite3.OperationalError('disk I/O error')
    queue = Mock()
    queue.add_item.side_effect = [error, None]
    monkeypatch.setattr(app, 'search_queue_scheduler', SimpleNamespace(action=queue))
    forced_queue = Mock()
    forced_queue.is_forced_search_in_progress.return_value = False
    monkeypatch.setattr(app, 'forced_search_queue_scheduler', SimpleNamespace(action=forced_queue))
    action = DailySearcher()
    scheduler = scheduler_module.Scheduler(action, cycleTime=datetime.timedelta(seconds=1))
    scheduler.enable = True
    scheduler.force = True
    monkeypatch.setattr(scheduler, 'is_alive', lambda: True)
    report = Mock()
    monkeypatch.setattr(scheduler_module.exception_handler, 'handle', report)
    ticks = []

    def tick(seconds):
        ticks.append(clock.now)
        clock.now += datetime.timedelta(seconds=1)
        if len(ticks) == 2:
            scheduler.stop.set()

    monkeypatch.setattr(scheduler_module.time, 'sleep', tick)
    scheduler.run()

    assert queue.add_item.call_count == 2
    assert not action.amActive
    report.assert_called_once_with(error)


def test_real_scheduler_thread_survives_failure_and_stops(monkeypatch):
    """Exercise the actual thread lifecycle, including shutdown after recovery."""
    recovered = threading.Event()
    action = Mock(amActive=False)
    error = ConnectionError('Connection lost')
    scheduler = scheduler_module.Scheduler(action, cycleTime=datetime.timedelta(0))
    scheduler.enable = True
    report = Mock()
    monkeypatch.setattr(scheduler_module.exception_handler, 'handle', report)

    def run(force):
        if action.run.call_count == 1:
            raise error
        recovered.set()
        scheduler.stop.set()

    action.run.side_effect = run
    scheduler.start()
    try:
        assert recovered.wait(timeout=5)
    finally:
        scheduler.stop.set()
        scheduler.join(timeout=3)

    assert not scheduler.is_alive()
    assert action.run.call_count == 2
    report.assert_called_once_with(error)


def test_stop_requested_by_failed_task_prevents_another_run(clock, monkeypatch):
    """Recovering an exception must still honor an existing shutdown request."""
    action = Mock(amActive=False)
    scheduler = scheduler_module.Scheduler(action)
    scheduler.enable = True
    scheduler.force = True
    error = OSError(errno.EIO, 'Input/output error')

    def run(force):
        action.amActive = True
        scheduler.stop.set()
        raise error

    action.run.side_effect = run
    report = Mock()
    monkeypatch.setattr(scheduler_module.exception_handler, 'handle', report)
    monkeypatch.setattr(scheduler_module.time, 'sleep', lambda seconds: None)
    scheduler.run()

    action.run.assert_called_once_with(True)
    report.assert_called_once_with(error)
    assert not action.amActive
    assert not scheduler.force
    assert scheduler.lastRun == clock.now
