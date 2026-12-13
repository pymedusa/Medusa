# coding=utf-8
"""Tests for the throttled backlog batch scheduler."""
from __future__ import unicode_literals

import datetime
import threading
import time

from medusa import app
from medusa.search import backlog
from medusa.search.backlog import (
    BacklogSearcher,
    effective_refill_threshold,
    iter_wanted_segments,
    next_batch,
    parse_cursor,
    segment_key,
    serialize_cursor,
)
from medusa.search.queue import (
    BacklogQueueItem,
    DailySearchQueueItem,
    FailedQueueItem,
    SearchQueue,
)

import pytest

EPOCH = datetime.date.fromordinal(1)


class FakeSeries(object):
    """Minimal stand-in for a Series object as used by the backlog planner."""

    def __init__(self, indexer, series_id, seasons, paused=False):
        self.indexer = indexer
        self.series_id = series_id
        self.indexerid = series_id
        self.name = 'Show {0}-{1}'.format(indexer, series_id)
        self.paused = paused
        self.seasons = seasons
        self.wanted_calls = 0

    def get_wanted_segments(self, from_date=None):
        self.wanted_calls += 1
        return {season: ['ep-{0}-s{1}'.format(self.series_id, season)] for season in self.seasons}

    def to_json(self):
        return {'id': self.series_id}


class FakeEpisode(object):
    def to_json(self):
        return {}


class FakeQueueItem(object):
    """Replacement for BacklogQueueItem that avoids touching real Series/Episode objects."""

    def __init__(self, show, segment, backlog_cursor_key=None, backlog_completion_epoch=None):
        self.show = show
        self.segment = segment
        self.backlog_cursor_key = backlog_cursor_key
        self.backlog_completion_epoch = backlog_completion_epoch


class FakeSearchQueue(object):
    """Search queue stub that executes one pending item each time the searcher waits.

    Executing an item mirrors ``BacklogQueueItem.run()``: the completed cursor is
    recorded first, then the item leaves the pending set, then the searcher is woken.
    """

    def __init__(self):
        self.items = []
        self.pending = []
        self.executed = []
        self.max_pending = 0
        self.waits = 0
        self.searcher = None
        self.reject = set()
        self.is_in_queue_impl = None

    def add_item(self, item):
        key = item.backlog_cursor_key
        if key in self.reject:
            return False
        self.items.append(item)
        self.pending.append(item)
        self.max_pending = max(self.max_pending, len(self.pending))
        return True

    def is_in_queue(self, show, segment):
        if self.is_in_queue_impl is not None:
            return self.is_in_queue_impl(show, segment)
        return any(item.show is show and item.segment == segment for item in self.pending)

    @property
    def current_item(self):
        return None

    def backlog_pending(self):
        return len(self.pending)

    def run_one(self, searched=True):
        item = self.pending.pop(0)
        self.executed.append(item)
        self.searcher.record_completed(
            item.backlog_cursor_key,
            searched=searched,
            completion_epoch=item.backlog_completion_epoch,
        )
        self.searcher.notify_capacity()

    def wait(self, timeout=None):
        """Stand-in for ``Event.wait``: the provider finishes exactly one search."""
        self.waits += 1
        if self.pending:
            self.run_one()


class FakeScheduler(object):
    def __init__(self, action, stop=None):
        self.action = action
        self.stop = stop or threading.Event()


class StopAfterExecutions(object):
    """Stop event that trips once the fake queue executed ``count`` items."""

    def __init__(self, queue, count):
        self.queue = queue
        self.count = count

    def is_set(self):
        return len(self.queue.executed) >= self.count


class CursorStore(object):
    """In-memory replacement for the ``info.backlog_cursor`` column."""

    def __init__(self, value=None):
        self.value = value
        self.writes = []
        self.reads = 0
        self.pending_at_write = []
        self.queue = None

    def get(self):
        self.reads += 1
        return self.value

    def set(self, key):
        self.value = key
        self.writes.append(key)
        if self.queue is not None:
            self.pending_at_write.append(self.queue.backlog_pending())


@pytest.fixture
def library():
    # Deliberately unsorted to make sure the planner enforces its own order.
    return [
        FakeSeries(1, 30, seasons=[1]),
        FakeSeries(1, 10, seasons=[2, 1]),
        FakeSeries(1, 20, seasons=[], paused=False),
        FakeSeries(3, 5, seasons=[4]),
        FakeSeries(1, 15, seasons=[1], paused=True),
    ]


ALL_KEYS = [(1, 10, 1), (1, 10, 2), (1, 30, 1), (3, 5, 4)]


@pytest.fixture
def searcher(monkeypatch):
    monkeypatch.setattr(BacklogSearcher, '_get_last_backlog', lambda self: 1)
    # Bypass the BACKLOG_FREQUENCY property setter, which reconfigures the scheduler thread.
    monkeypatch.setattr(app, '_BACKLOG_FREQUENCY', 720)
    return BacklogSearcher()


@pytest.fixture
def batch_env(monkeypatch, searcher):
    """Wire a searcher to a fake queue and cursor store for batch mode tests."""
    def setup(batch_size, threshold, cursor=None, stop=None):
        queue = FakeSearchQueue()
        queue.searcher = searcher
        store = CursorStore(cursor)
        store.queue = queue

        monkeypatch.setattr(app, 'search_queue_scheduler', FakeScheduler(queue))
        monkeypatch.setattr(app, 'backlog_search_scheduler', FakeScheduler(searcher, stop=stop))
        monkeypatch.setattr(app, 'forced_search_queue_scheduler',
                            FakeScheduler(type('Forced', (object,), {'is_forced_search_in_progress': lambda self: False})()))
        monkeypatch.setattr(app, 'BACKLOG_BATCH_SIZE', batch_size)
        monkeypatch.setattr(app, 'BACKLOG_BATCH_REFILL_THRESHOLD', threshold)
        monkeypatch.setattr(backlog, 'BacklogQueueItem', FakeQueueItem)
        monkeypatch.setattr(searcher, '_get_cursor', store.get)
        monkeypatch.setattr(searcher, '_set_cursor', store.set)
        monkeypatch.setattr(searcher._capacity, 'wait', queue.wait)
        return queue, store

    return setup


def keys_of(items):
    return [item.backlog_cursor_key for item in items]


# --- cursor serialization ---------------------------------------------------

@pytest.mark.parametrize('key,expected', [
    ((1, 10, 2), '1:10:2'),
    (None, ''),
    ((), ''),
])
def test_serialize_cursor(key, expected):
    assert serialize_cursor(key) == expected


@pytest.mark.parametrize('value,expected', [
    ('1:10:2', (1, 10, 2)),
    ('', None),
    (None, None),
    ('1:10', None),
    ('a:b:c', None),
])
def test_parse_cursor(value, expected):
    assert parse_cursor(value) == expected


def test_segment_key_coerces_to_int():
    assert segment_key(FakeSeries('1', '10', []), '3') == (1, 10, 3)


# --- planner ordering -------------------------------------------------------

def test_iter_wanted_segments_is_deterministic_and_skips_paused(library):
    keys = [key for _, _, _, key in iter_wanted_segments(library, EPOCH)]

    assert keys == ALL_KEYS


def test_iter_wanted_segments_resumes_after_cursor_without_querying_earlier_shows(library):
    keys = [key for _, _, _, key in iter_wanted_segments(library, EPOCH, cursor=(1, 20, 0))]

    assert keys == [(1, 30, 1), (3, 5, 4)]
    # Shows sorting strictly before the cursor must be skipped without a DB query.
    show_10 = next(series for series in library if series.series_id == 10)
    assert show_10.wanted_calls == 0
    # The show holding the cursor still has to be queried for later seasons.
    show_20 = next(series for series in library if series.series_id == 20)
    assert show_20.wanted_calls == 1


def test_iter_wanted_segments_resumes_mid_show(library):
    keys = [key for _, _, _, key in iter_wanted_segments(library, EPOCH, cursor=(1, 10, 1))]

    assert keys == [(1, 10, 2), (1, 30, 1), (3, 5, 4)]


def test_next_batch_limits_size_and_returns_empty_at_end(library):
    first = next_batch(library, EPOCH, None, 3)
    assert [key for _, _, _, key in first] == [(1, 10, 1), (1, 10, 2), (1, 30, 1)]

    second = next_batch(library, EPOCH, first[-1][3], 3)
    assert [key for _, _, _, key in second] == [(3, 5, 4)]

    assert next_batch(library, EPOCH, second[-1][3], 3) == []


# --- refill threshold -------------------------------------------------------

@pytest.mark.parametrize('batch_size,threshold,expected', [
    (3, 2, 2),
    (3, 3, 2),
    (3, 10, 2),
    (3, -5, 0),
    (1, 0, 0),
    (1, 5, 0),
    (0, 7, 7),   # batching disabled: value is irrelevant but kept sane
    (0, -1, 0),
])
def test_effective_refill_threshold(batch_size, threshold, expected):
    assert effective_refill_threshold(batch_size, threshold) == expected


def test_threshold_above_batch_size_is_clamped_and_still_throttles(batch_env, library):
    queue, store = batch_env(batch_size=3, threshold=10)

    assert searcher_run(library) is True
    # Effective threshold is 2: never more than batch_size + 2 in flight, and the
    # planner had to wait at least once instead of queueing everything up front.
    assert queue.max_pending <= 3 + 2
    assert queue.waits >= 1
    assert keys_of(queue.executed) == ALL_KEYS


def test_batch_size_one_forces_strict_serialization(batch_env, library):
    queue, store = batch_env(batch_size=1, threshold=5)

    assert searcher_run(library) is True
    assert queue.max_pending == 1
    assert keys_of(queue.executed) == ALL_KEYS


def searcher_run(library, resume=True):
    searcher = app.backlog_search_scheduler.action
    return searcher._search_in_batches(library, EPOCH, int(app.BACKLOG_BATCH_SIZE), resume=resume)


# --- at-least-once cursor semantics ------------------------------------------

def test_queued_but_not_executed_segments_do_not_advance_persisted_cursor(batch_env, library, searcher):
    queue, store = batch_env(batch_size=3, threshold=0)

    # The provider never completes anything; shutdown hits after the first wait,
    # so the first batch is queued but nothing ran.
    def wait_without_progress(timeout=None):
        queue.waits += 1
    searcher._capacity.wait = wait_without_progress

    class StopAfterFirstWait(object):
        def is_set(self):
            return queue.waits >= 1
    app.backlog_search_scheduler.stop = StopAfterFirstWait()

    assert searcher_run(library) is False
    assert keys_of(queue.items) == [(1, 10, 1), (1, 10, 2), (1, 30, 1)]
    assert store.writes == []
    assert store.value is None


def test_completing_one_item_advances_cursor_to_exactly_that_segment(batch_env, library, searcher):
    queue, store = batch_env(batch_size=3, threshold=0)
    app.backlog_search_scheduler.stop = StopAfterExecutions(queue, 1)

    assert searcher_run(library) is False
    assert keys_of(queue.executed) == [(1, 10, 1)]
    assert store.writes == [(1, 10, 1)]
    assert store.value == (1, 10, 1)


def test_shutdown_with_later_items_queued_resumes_from_last_completed(batch_env, library, searcher):
    queue, store = batch_env(batch_size=3, threshold=0)
    app.backlog_search_scheduler.stop = StopAfterExecutions(queue, 1)

    assert searcher_run(library) is False
    # A ran, B and C were queued but lost with the process.
    assert keys_of(queue.items) == [(1, 10, 1), (1, 10, 2), (1, 30, 1)]
    assert store.value == (1, 10, 1)

    # "Restart": fresh queue, same persisted cursor.
    queue2, store2 = batch_env(batch_size=3, threshold=0, cursor=store.value)
    assert searcher_run(library) is True
    assert keys_of(queue2.items) == [(1, 10, 2), (1, 30, 1), (3, 5, 4)]
    assert store2.value is None


def test_record_completed_is_monotonic(batch_env, searcher):
    queue, store = batch_env(batch_size=3, threshold=0, cursor=(1, 10, 2))
    searcher._completed_cursor = (1, 10, 2)

    searcher.record_completed((1, 10, 1))
    assert store.writes == []

    searcher.record_completed((1, 30, 1))
    assert store.writes == [(1, 30, 1)]

    searcher.record_completed(None)
    assert store.writes == [(1, 30, 1)]


# --- final drain -------------------------------------------------------------

def test_end_of_planner_with_pending_items_does_not_clear_cursor(batch_env, library, searcher):
    queue, store = batch_env(batch_size=3, threshold=2)
    # Planner: queue 3, wait (1 runs), queue the 4th, planner ends with 3 pending.
    # Stop during the final drain, after the second execution.
    app.backlog_search_scheduler.stop = StopAfterExecutions(queue, 2)

    assert searcher_run(library) is False
    assert keys_of(queue.items) == ALL_KEYS
    assert keys_of(queue.executed) == [(1, 10, 1), (1, 10, 2)]
    assert None not in store.writes
    assert store.value == (1, 10, 2)


def test_cursor_is_cleared_only_after_pending_reaches_zero(batch_env, library):
    queue, store = batch_env(batch_size=3, threshold=2)

    assert searcher_run(library) is True
    assert keys_of(queue.executed) == ALL_KEYS
    assert store.writes == ALL_KEYS + [None]
    # The clear happened with nothing pending; every key was written after it ran.
    assert store.pending_at_write[-1] == 0
    assert store.value is None


def test_interrupted_final_drain_does_not_update_last_backlog(batch_env, library, searcher, monkeypatch):
    queue, store = batch_env(batch_size=3, threshold=2)
    app.backlog_search_scheduler.stop = StopAfterExecutions(queue, 2)
    last_backlog = []
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', last_backlog.append)

    searcher.search_backlog()

    assert last_backlog == []
    assert store.value == (1, 10, 2)
    assert searcher.amActive is False


def test_completed_pass_updates_last_backlog(batch_env, library, searcher, monkeypatch):
    queue, store = batch_env(batch_size=2, threshold=1)
    last_backlog = []
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', last_backlog.append)

    searcher.search_backlog()

    assert keys_of(queue.executed) == ALL_KEYS
    assert last_backlog == [datetime.date.today().toordinal()]
    assert store.value is None


class SearchBoom(Exception):
    """Marker exception raised by a failing search path."""


@pytest.mark.parametrize('batch_size,failing_method', [
    (0, '_search_all'),
    (2, '_search_in_batches'),
])
def test_search_backlog_propagates_search_errors_and_resets_state(batch_env, library, searcher, monkeypatch,
                                                                  batch_size, failing_method):
    queue, store = batch_env(batch_size=batch_size, threshold=1)
    last_backlog = []
    resets = []
    original_reset = searcher._reset_pi

    def reset_pi():
        resets.append(True)
        original_reset()

    def boom(*args, **kwargs):
        raise SearchBoom('provider exploded')

    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', last_backlog.append)
    monkeypatch.setattr(searcher, '_reset_pi', reset_pi)
    monkeypatch.setattr(searcher, failing_method, boom)

    # The original exception must propagate unchanged (no UnboundLocalError, nothing swallowed).
    with pytest.raises(SearchBoom, match='provider exploded'):
        searcher.search_backlog()

    assert searcher.amActive is False
    assert resets == [True]
    assert last_backlog == []
    assert store.writes == []


# --- limited / targeted / legacy paths --------------------------------------

def test_limited_forced_backlog_never_touches_persistent_cursor(batch_env, library, searcher, monkeypatch):
    queue, store = batch_env(batch_size=2, threshold=1, cursor=(1, 10, 2))
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(app, 'BACKLOG_DAYS', 7)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: pytest.fail('limited pass must not record last_backlog'))
    searcher.forced = True

    searcher.search_backlog()

    # Batched, starting from the beginning, and without any cursor key on the items.
    assert len(queue.executed) == 4
    assert keys_of(queue.items) == [None, None, None, None]
    assert store.reads == 0
    assert store.writes == []
    assert store.value == (1, 10, 2)


def test_limited_unbatched_pass_does_not_clear_resume_cursor(batch_env, library, searcher, monkeypatch):
    """A limited pass covers only recent episodes, so it keeps a full pass's resume position."""
    queue, store = batch_env(batch_size=0, threshold=2, cursor=(1, 10, 2))
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(app, 'BACKLOG_DAYS', 7)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: pytest.fail('limited pass must not record last_backlog'))
    searcher.forced = True

    searcher.search_backlog()

    assert len(queue.items) == 4
    assert keys_of(queue.items) == [None, None, None, None]
    assert store.reads == 0
    assert store.writes == []
    assert store.value == (1, 10, 2)


def test_targeted_backlog_is_immediate_and_does_not_touch_cursor(batch_env, library, searcher, monkeypatch):
    queue, store = batch_env(batch_size=2, threshold=1, cursor=(1, 10, 2))
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: pytest.fail('targeted run is not a full pass'))
    monkeypatch.setattr(searcher, '_search_in_batches',
                        lambda *args, **kwargs: pytest.fail('targeted backlog must stay immediate'))

    searcher.search_backlog(which_shows=[library[0]])

    assert [item.show.series_id for item in queue.items] == [30]
    assert keys_of(queue.items) == [None]
    assert queue.waits == 0
    assert store.reads == 0
    assert store.writes == []
    assert searcher.amActive is False


def test_targeted_backlog_enqueues_while_full_pass_is_active(batch_env, library, searcher, monkeypatch):
    """Per-show searches must not be dropped while a batched full pass holds amActive."""
    queue, store = batch_env(batch_size=2, threshold=1, cursor=(1, 10, 2))
    searcher.amActive = True
    searcher.percentDone = 42
    searcher.currentSearchInfo = {'title': 'Full pass in progress'}
    with searcher._cursor_lock:
        searcher._completed_cursor = (1, 10, 2)

    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: pytest.fail('targeted run is not a full pass'))
    monkeypatch.setattr(searcher, '_search_in_batches',
                        lambda *args, **kwargs: pytest.fail('targeted backlog must stay immediate'))
    monkeypatch.setattr(searcher, '_reset_pi', lambda: pytest.fail('targeted run must not reset full-pass progress'))

    searcher.search_backlog(which_shows=[library[0]])

    assert [item.show.series_id for item in queue.items] == [30]
    assert keys_of(queue.items) == [None]
    assert searcher.amActive is True
    assert searcher.percentDone == 42
    assert searcher.currentSearchInfo == {'title': 'Full pass in progress'}
    assert searcher._completed_cursor == (1, 10, 2)
    assert store.reads == 0
    assert store.writes == []


def test_batching_disabled_preserves_legacy_behavior(batch_env, library, searcher, monkeypatch):
    queue, store = batch_env(batch_size=0, threshold=2, cursor=(1, 10, 2))
    last_backlog = []
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', last_backlog.append)
    monkeypatch.setattr(searcher, '_search_in_batches',
                        lambda *args, **kwargs: pytest.fail('batched path must not run when disabled'))

    searcher.search_backlog()

    # Everything is queued at once and nothing waits, but the stale cursor is
    # dropped so re-enabling batching cannot resume from it.
    assert len(queue.items) == 4
    assert queue.max_pending == 4
    assert queue.waits == 0
    assert keys_of(queue.items) == [None] * 4
    assert store.reads == 0
    assert store.writes == [None]
    assert store.value is None
    assert last_backlog == [datetime.date.today().toordinal()]
    assert searcher.amActive is False


def test_unbatched_pass_clears_stale_cursor_for_a_later_batched_pass(batch_env, library, searcher, monkeypatch):
    """Regression: a full pass without batching must clear the resume cursor.

    The cursor used to survive an unthrottled pass, so re-enabling batching
    later resumed from the stale position and skipped every season up to it.
    """
    queue, store = batch_env(batch_size=0, threshold=2, cursor=(1, 10, 2))
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: None)

    searcher.search_backlog()

    assert len(queue.items) == 4
    assert queue.waits == 0
    assert store.writes == [None]
    assert store.value is None

    # Re-enabling batching afterwards starts the next full pass from the very
    # first segment instead of the stale position, and completes cleanly.
    batch_queue, batch_store = batch_env(batch_size=2, threshold=1)
    monkeypatch.setattr(app, 'showList', library)

    searcher.search_backlog()

    assert keys_of(batch_queue.items) == ALL_KEYS
    assert batch_store.value is None


# --- SearchQueue.backlog_pending() -------------------------------------------

def make_backlog_item(key=None):
    return BacklogQueueItem(FakeSeries(1, 10, []), [FakeEpisode()], backlog_cursor_key=key)


@pytest.fixture
def restore_thread_name():
    """Undo the rename of the test thread done by ``QueueItem.finish()`` when an item runs inline."""
    thread = threading.current_thread()
    original_name = thread.name
    yield
    thread.name = original_name


class RecordingLock(object):
    """Lock wrapper that records how often it was acquired."""

    def __init__(self):
        self._lock = threading.Lock()
        self.acquisitions = 0

    def __enter__(self):
        """Acquire the lock and record the acquisition."""
        self._lock.acquire()
        self.acquisitions += 1
        return self

    def __exit__(self, *exc):
        """Release the lock without suppressing exceptions."""
        self._lock.release()
        return False


def test_backlog_pending_counts_queued_running_and_assigned_but_not_started_items(restore_thread_name):
    queue = SearchQueue()
    queue.queue = [make_backlog_item(), make_backlog_item(), DailySearchQueueItem(None, False)]

    assert queue.backlog_pending() == 2

    # run() assigns current_item and only then starts it; the item must already count.
    current = make_backlog_item()
    queue.current_item = current
    assert current.start_time is None and not current.inProgress
    assert queue.backlog_pending() == 3

    # Running: QueueItem.run() marks it in progress.
    current.inProgress = True
    current.start_time = datetime.datetime.utcnow()
    assert queue.backlog_pending() == 3

    # Finished: finish() clears inProgress while start_time stays set.
    current.finish()
    assert queue.backlog_pending() == 2

    # A non-backlog current item never counts.
    queue.current_item = DailySearchQueueItem(None, False)
    assert queue.backlog_pending() == 2


def test_backlog_pending_snapshots_under_the_queue_lock():
    queue = SearchQueue()
    queue.lock = RecordingLock()
    queue.queue = [make_backlog_item()]

    assert queue.backlog_pending() == 1
    assert queue.lock.acquisitions == 1


def test_backlog_pending_blocks_while_run_holds_the_lock():
    """While run() holds the lock (pop + assign + start), backlog_pending() cannot take its snapshot."""
    queue = SearchQueue()
    queue.queue = [make_backlog_item()]
    result = []

    queue.lock.acquire()
    try:
        reader = threading.Thread(target=lambda: result.append(queue.backlog_pending()))
        reader.start()
        reader.join(0.2)
        assert reader.is_alive(), 'backlog_pending() must wait for the queue lock'

        # Emulate the transition run() performs under the lock.
        queue.current_item = queue.queue.pop(0)
    finally:
        queue.lock.release()

    reader.join(2)
    assert result == [1]


def test_backlog_queue_item_paused_after_queue_registers_unsearched_hole(monkeypatch, restore_thread_name):
    events = []

    class Searcher(object):
        def record_completed(self, key, searched=True, completion_epoch=None):
            events.append(('record', key, searched, completion_epoch))

        def notify_capacity(self):
            events.append(('wake', None))

    item = make_backlog_item(key=(1, 10, 1))
    item.backlog_completion_epoch = 7
    item.show.paused = True  # selected unpaused, paused before run
    monkeypatch.setattr(app, 'backlog_search_scheduler', FakeScheduler(Searcher()))
    monkeypatch.setattr('medusa.search.queue.ws.Message', lambda *args, **kwargs: type('M', (object,), {'push': lambda self: None})())

    original_finish = item.finish

    def finish():
        events.append(('finish', None))
        original_finish()
    monkeypatch.setattr(item, 'finish', finish)

    item.run()

    assert events == [('record', (1, 10, 1), False, 7), ('finish', None), ('wake', None)]
    assert item.inProgress is False


def test_backlog_queue_item_records_searched_cursor_before_finish_then_wakes(monkeypatch, restore_thread_name):
    events = []

    class Searcher(object):
        def record_completed(self, key, searched=True, completion_epoch=None):
            events.append(('record', key, searched, completion_epoch))

        def notify_capacity(self):
            events.append(('wake', None))

    item = make_backlog_item(key=(1, 10, 1))
    item.backlog_completion_epoch = 3
    monkeypatch.setattr(app, 'backlog_search_scheduler', FakeScheduler(Searcher()))
    monkeypatch.setattr('medusa.search.queue.ws.Message', lambda *args, **kwargs: type('M', (object,), {'push': lambda self: None})())
    monkeypatch.setattr('medusa.search.queue.search_providers', lambda show, segment: [])

    original_finish = item.finish

    def finish():
        events.append(('finish', None))
        original_finish()
    monkeypatch.setattr(item, 'finish', finish)

    item.run()

    assert events == [('record', (1, 10, 1), True, 3), ('finish', None), ('wake', None)]
    assert item.inProgress is False


def test_backlog_queue_item_without_cursor_key_only_wakes(monkeypatch, restore_thread_name):
    events = []

    class Searcher(object):
        def record_completed(self, key, searched=True, completion_epoch=None):
            events.append(('record', key))

        def notify_capacity(self):
            events.append(('wake', None))

    item = make_backlog_item()
    item.show.paused = True
    monkeypatch.setattr(app, 'backlog_search_scheduler', FakeScheduler(Searcher()))
    monkeypatch.setattr('medusa.search.queue.ws.Message', lambda *args, **kwargs: type('M', (object,), {'push': lambda self: None})())

    item.run()

    assert events == [('wake', None)]


def test_wait_for_capacity_returns_promptly_when_the_scheduler_is_stopped(monkeypatch, searcher):
    """A shutdown must not wait for the capacity fallback timeout.

    ``Application.halt()`` only joins the backlog thread for 10 seconds, so the
    batch loop has to notice the stop request well before that even when no
    backlog search completes.
    """
    stop = threading.Event()
    queue = type('Stuck', (object,), {'backlog_pending': lambda self: 5})()
    monkeypatch.setattr(app, 'search_queue_scheduler', FakeScheduler(queue))
    monkeypatch.setattr(app, 'backlog_search_scheduler', FakeScheduler(searcher, stop=stop))

    timer = threading.Timer(0.2, stop.set)
    timer.start()
    started = time.monotonic()
    try:
        assert searcher._wait_for_capacity(0) is False
    finally:
        timer.cancel()
    assert time.monotonic() - started < 3


def test_unsearched_paused_segment_stays_resumable_across_later_completions(batch_env, library, searcher, monkeypatch):
    """A segment skipped because the show was paused must not be skipped on resume."""
    queue, store = batch_env(batch_size=2, threshold=0)
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: None)

    # First segment is reported as never searched; later ones complete.
    original_run_one = queue.run_one

    def run_one(searched=True):
        item = queue.pending[0]
        searched = item.backlog_cursor_key != ALL_KEYS[0]
        return original_run_one(searched=searched)

    queue.run_one = run_one

    searcher.search_backlog()

    with searcher._cursor_lock:
        assert searcher._blocked_key == ALL_KEYS[0]
        # Persisted cursor must not have advanced past the hole.
        assert searcher._completed_cursor is None
    assert store.value is None


def test_record_completed_hole_blocks_later_keys(searcher, monkeypatch):
    writes = []
    monkeypatch.setattr(searcher, '_set_cursor', writes.append)
    searcher._completion_epoch = 1

    searcher.record_completed(ALL_KEYS[0], searched=False, completion_epoch=1)
    searcher.record_completed(ALL_KEYS[1], searched=True, completion_epoch=1)
    searcher.record_completed(ALL_KEYS[2], searched=True, completion_epoch=1)

    assert writes == []
    assert searcher._blocked_key == ALL_KEYS[0]
    assert searcher._completed_cursor is None

    # Searching the blocked segment clears the hole and allows advancement.
    searcher.record_completed(ALL_KEYS[0], searched=True, completion_epoch=1)
    searcher.record_completed(ALL_KEYS[1], searched=True, completion_epoch=1)
    assert writes == [ALL_KEYS[0], ALL_KEYS[1]]


def test_stale_epoch_completion_cannot_rewrite_cleared_cursor(searcher, monkeypatch):
    writes = []
    monkeypatch.setattr(searcher, '_set_cursor', writes.append)
    searcher._completion_epoch = 0
    searcher.record_completed(ALL_KEYS[0], searched=True, completion_epoch=0)
    assert writes == [ALL_KEYS[0]]

    searcher._clear_cursor()
    assert searcher._completion_epoch == 1
    assert writes[-1] is None

    # Late worker from the previous epoch must not resurrect the key.
    searcher.record_completed(ALL_KEYS[2], searched=True, completion_epoch=0)
    assert searcher._completed_cursor is None
    assert writes[-1] is None


def test_rejected_failed_queue_duplicate_retries_without_skipping(batch_env, library, searcher, monkeypatch):
    """A segment held by FailedQueueItem must stay resumable until backlog accepts it."""
    queue, store = batch_env(batch_size=1, threshold=0)
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: None)

    first_key = ALL_KEYS[0]
    state = {'held': True, 'rejects': 0}
    released = threading.Event()

    def is_in_queue(show, segment):
        return state['held']

    original_add = queue.add_item

    def add_item(item):
        if item.backlog_cursor_key == first_key and state['held']:
            state['rejects'] += 1
            if state['rejects'] == 1 and not released.is_set():
                # Release the FailedQueueItem representation on a barrier thread
                # so the planner's wait observes a real state transition.
                def release():
                    released.wait(2)
                    state['held'] = False
                    searcher.notify_capacity()
                threading.Thread(target=release).start()
            return False
        return original_add(item)

    queue.is_in_queue_impl = is_in_queue
    queue.add_item = add_item

    original_wait = queue.wait

    def wait(timeout=None):
        # Unblock the releaser the first time the planner waits on the conflict.
        released.set()
        return original_wait(timeout)

    queue.wait = wait

    searcher.search_backlog()

    assert state['rejects'] >= 1
    assert keys_of(queue.items)[0] == first_key
    assert keys_of(queue.executed) == ALL_KEYS
    assert store.value is None


def test_refill_uses_one_wanted_segment_iterator(batch_env, library, searcher, monkeypatch):
    """Refills must not re-call get_wanted_segments for shows already walked."""
    queue, store = batch_env(batch_size=1, threshold=0)
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: None)

    searcher.search_backlog()

    show_10 = next(show for show in library if show.series_id == 10)
    show_30 = next(show for show in library if show.series_id == 30)
    # One walk yields both seasons of show 10 from a single get_wanted_segments call.
    assert show_10.wanted_calls == 1
    assert show_30.wanted_calls == 1
    assert keys_of(queue.executed) == ALL_KEYS


def test_batch_size_is_snapshotted_for_the_pass(batch_env, library, searcher, monkeypatch):
    """Disabling batching mid-pass must not empty the planner and clear the cursor."""
    queue, store = batch_env(batch_size=2, threshold=0, cursor=(1, 10, 1))
    monkeypatch.setattr(app, 'showList', library)
    monkeypatch.setattr(searcher, '_set_last_backlog', lambda when: None)

    original_islice = backlog.islice
    sizes = []

    def tracking_islice(iterable, size):
        sizes.append(size)
        app.BACKLOG_BATCH_SIZE = 0
        return original_islice(iterable, size)

    monkeypatch.setattr(backlog, 'islice', tracking_islice)

    searcher.search_backlog()

    assert sizes
    assert all(size == 2 for size in sizes)
    assert keys_of(queue.executed) == ALL_KEYS[1:]
    assert store.value is None


def test_backlog_pending_start_time_first_with_barrier(restore_thread_name):
    """Deterministic race: start_time becomes visible before inProgress.

    Checking inProgress first can observe False, then see a non-None start_time
    after the worker assigned both, and wrongly report zero pending items.
    """
    queue = SearchQueue()
    current = make_backlog_item()
    queue.current_item = current
    queue.queue = []

    ready = threading.Event()
    release_worker = threading.Event()

    def worker():
        ready.set()
        release_worker.wait(2)
        # Match QueueItem.run() assignment order.
        current.inProgress = True
        current.start_time = datetime.datetime.utcnow()

    thread = threading.Thread(target=worker)
    thread.start()
    assert ready.wait(2)

    # Sample while the worker is still before both writes, then release it and
    # sample again after the worker barrier.
    assert queue.backlog_pending() == 1
    release_worker.set()
    thread.join(2)

    # After both fields are set the item is still running.
    assert current.inProgress is True and current.start_time is not None
    assert queue.backlog_pending() == 1

    # Simulate the torn read order the old check was vulnerable to, and show
    # that start_time-first still counts the item.
    in_progress = False
    start_time = current.start_time
    torn_old = in_progress or start_time is None
    torn_new = start_time is None or current.inProgress
    assert torn_old is False
    assert torn_new is True


def test_search_queue_add_item_returns_false_for_failed_duplicate(restore_thread_name):
    queue = SearchQueue()
    show = FakeSeries(1, 10, [])
    segment = [FakeEpisode()]
    failed = FailedQueueItem(show, segment)
    assert queue.add_item(failed) is True
    backlog_item = BacklogQueueItem(show, segment, backlog_cursor_key=(1, 10, 1))
    assert queue.add_item(backlog_item) is False
    assert len(queue.queue) == 1
