# coding=utf-8

"""Backlog module."""
from __future__ import unicode_literals

import datetime
import logging
import threading
import time
from builtins import object
from builtins import str
from itertools import islice
from uuid import uuid4

from medusa import app, db, ui, ws
from medusa.logger.adapters.style import BraceAdapter
from medusa.schedulers import scheduler
from medusa.search.queue import BacklogQueueItem

from six import iteritems

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

# Upper bound on how long the batch loop sleeps when no completion
# notification arrives. Completions wake the loop immediately; this only
# guards against a missed notification.
CAPACITY_WAIT_FALLBACK_SECONDS = 30

# How often the batch loop checks for a stop request while waiting for capacity.
# ``Application.halt()`` only joins the backlog thread for 10 seconds.
STOP_CHECK_SECONDS = 1

CURSOR_SEPARATOR = ':'


def segment_key(series_obj, season):
    """Return the deterministic ordering key of a backlog season segment."""
    return (int(series_obj.indexer), int(series_obj.series_id), int(season))


def serialize_cursor(key):
    """Serialize a segment key into its persisted string form."""
    if not key:
        return ''
    return CURSOR_SEPARATOR.join(str(part) for part in key)


def parse_cursor(value):
    """Parse a persisted cursor. Return ``None`` when it is empty or malformed."""
    if not value:
        return None
    parts = str(value).split(CURSOR_SEPARATOR)
    if len(parts) != 3:
        return None
    try:
        return tuple(int(part) for part in parts)
    except ValueError:
        return None


def iter_wanted_segments(show_list, from_date, cursor=None):
    """Yield wanted season segments in a stable order, resuming after ``cursor``.

    Shows are visited sorted by ``(indexer, series_id)`` and seasons ascending,
    so the same library always yields the same sequence. Shows that sort before
    the cursor are skipped without hitting the database.

    :yield: ``(series_obj, season, episodes, key)`` tuples.
    """
    for series_obj in sorted(show_list, key=lambda series: (int(series.indexer), int(series.series_id))):
        if series_obj.paused:
            continue

        if cursor and (int(series_obj.indexer), int(series_obj.series_id)) < cursor[:2]:
            continue

        segments = series_obj.get_wanted_segments(from_date=from_date)
        if not segments:
            log.debug(u'Nothing needs to be downloaded for {0!r}, skipping', series_obj.name)
            continue

        for season in sorted(segments):
            key = segment_key(series_obj, season)
            if cursor and key <= cursor:
                continue
            yield series_obj, season, segments[season], key


def next_batch(show_list, from_date, cursor, size):
    """Return up to ``size`` wanted segments following ``cursor``."""
    return list(islice(iter_wanted_segments(show_list, from_date, cursor), size))


def effective_refill_threshold(batch_size, threshold):
    """Clamp the refill threshold so a batch can never refill before it started draining.

    A threshold >= batch size would let the planner queue batch after batch
    without ever waiting, defeating the throttling. With a batch size of 1 the
    effective threshold is therefore always 0.
    """
    threshold = max(0, int(threshold))
    if batch_size <= 0:
        return threshold
    return min(threshold, int(batch_size) - 1)


class BacklogSearchScheduler(scheduler.Scheduler):
    """Backlog search scheduler class."""

    def force_search(self):
        """Set the last backlog in the DB."""
        self.action._set_last_backlog(1)
        self.lastRun = datetime.datetime.fromordinal(1)

    def next_run(self):
        """Return when backlog should run next."""
        if self.action._last_backlog <= 1:
            return datetime.date.today()
        else:
            backlog_frequency_in_days = int(self.action.cycleTime)
            return datetime.date.fromordinal(self.action._last_backlog + backlog_frequency_in_days)


class BacklogSearcher(object):
    """Backlog Searcher class."""

    def __init__(self):
        """Initialize the class."""
        self._last_backlog = self._get_last_backlog()
        self.cycleTime = app.BACKLOG_FREQUENCY / 60.0 / 24
        self.lock = threading.Lock()
        self.amActive = False
        self.amPaused = False
        self.amWaiting = False
        self.forced = False
        self.currentSearchInfo = {}
        self._capacity = threading.Event()
        # Last segment key whose search actually completed during the current
        # resumable pass. Only this value is ever persisted; the planner's own
        # position (already queued work) is deliberately kept in memory.
        self._completed_cursor = None
        # Earliest keyed segment whose search did not run (paused / error).
        # Later completions must not advance the persisted cursor past it.
        self._blocked_key = None
        # Bumped on every cursor clear so a late worker from an earlier pass
        # cannot rewrite a stale key after an unthrottled clear.
        self._completion_epoch = 0
        self._cursor_lock = threading.Lock()

        self._to_json = {
            'identifier': str(uuid4()),
            'name': 'BACKLOG',
            'queueTime': str(datetime.datetime.utcnow()),
            'force': self.forced
        }

        self._reset_pi()

    def _reset_pi(self):
        """Reset percent done."""
        self.percentDone = 0
        self.currentSearchInfo = {'title': 'Initializing'}

    def get_progress_indicator(self):
        """Get backlog search progress indicator."""
        if self.amActive:
            return ui.ProgressIndicator(self.percentDone, self.currentSearchInfo)
        else:
            return None

    def am_running(self):
        """Check if backlog is running."""
        log.debug(u'amWaiting: {0}, amActive: {1}', self.amWaiting, self.amActive)
        return (not self.amWaiting) and self.amActive

    def record_completed(self, cursor_key, searched=True, completion_epoch=None):
        """Persist the cursor of a backlog search that actually ran.

        Called from the ``BacklogQueueItem`` thread, before the item is marked
        finished, so the batch loop can never observe the queue as drained while
        a completion is still unrecorded. Only items of a resumable full pass
        carry a key, and advancement is monotonic in case a stale completion
        arrives. Persisting on completion (not on queueing) gives at-least-once
        semantics: after a crash a segment may be searched again, never skipped.

        Segments whose search did not run (show paused after queueing, or the
        provider call raised) register a hole via ``searched=False`` so later
        completions cannot advance past them. Completions whose
        ``completion_epoch`` no longer matches are ignored, which keeps a
        cursor clear from an unthrottled pass from being undone by earlier
        keyed work.
        """
        if cursor_key is None:
            return

        with self._cursor_lock:
            if completion_epoch is not None and completion_epoch != self._completion_epoch:
                return

            if not searched:
                if self._blocked_key is None or cursor_key < self._blocked_key:
                    self._blocked_key = cursor_key
                return

            if self._blocked_key is not None and cursor_key > self._blocked_key:
                return

            if self._blocked_key == cursor_key:
                self._blocked_key = None

            if self._completed_cursor is None or cursor_key > self._completed_cursor:
                self._completed_cursor = cursor_key
                self._set_cursor(cursor_key)

    def notify_capacity(self):
        """Wake the batch loop because a backlog search finished."""
        self._capacity.set()

    def search_backlog(self, which_shows=None):
        """Run the backlog search for given shows.

        Targeted (per-show) searches enqueue immediately and never own the
        full-pass activity guard, progress indicator, or resume cursor. That
        keeps API / newly-added-show searches working while a long batched
        full pass is waiting on capacity or draining the queue.
        """
        if app.forced_search_queue_scheduler.action.is_forced_search_in_progress():
            log.warning(u'Manual search is running. Unable to start Backlog Search')
            return

        if which_shows:
            log.info(u'Running full backlog search on missed episodes for selected shows')
            # Do not touch progress UI state: a concurrent full pass may own it.
            self._search_all(which_shows, datetime.date.fromordinal(1), update_progress=False)
            return

        if self.amActive:
            log.debug(u'Backlog is still running, not starting it again')
            return

        self.amActive = True
        self.amPaused = False

        self._get_last_backlog()

        cur_date = datetime.date.today().toordinal()
        from_date = datetime.date.fromordinal(1)
        limited = self.forced

        if limited:
            log.info(u'Running limited backlog search on missed episodes from last {0} days',
                     app.BACKLOG_DAYS)
            from_date = datetime.date.today() - datetime.timedelta(days=app.BACKLOG_DAYS)
        else:
            log.info(u'Running full backlog search on missed episodes for selected shows')

        completed = False
        # Snapshot once for the whole pass. A mid-pass config write that
        # disables batching must not make ``next_batch(..., 0)`` return empty
        # and clear the resume cursor without queueing anything.
        batch_size = int(app.BACKLOG_BATCH_SIZE)

        try:
            if batch_size <= 0:
                completed = self._search_all(app.showList, from_date)
                if completed and not limited:
                    # An unthrottled pass queues the whole library, so nothing
                    # may be resumed afterwards. Drop the cursor, or re-enabling
                    # batching later would start from a stale position and skip
                    # every season up to it.
                    self._clear_cursor()
            else:
                # Only a full library pass keeps a persistent position; a limited
                # (forced) pass always starts from the beginning.
                completed = self._search_in_batches(
                    app.showList, from_date, batch_size, resume=not limited)
        finally:
            self.amActive = False
            self._reset_pi()

        # don't consider this an actual backlog search if we only did recent eps
        # or if the pass was interrupted
        if completed and from_date == datetime.date.fromordinal(1):
            self._set_last_backlog(cur_date)

    def _search_all(self, show_list, from_date, update_progress=True):
        """Queue every wanted segment at once (legacy, unthrottled behavior)."""
        # go through non air-by-date shows and see if they need any episodes
        for series_obj in show_list:

            if series_obj.paused:
                continue

            segments = series_obj.get_wanted_segments(from_date=from_date)

            for season, segment in iteritems(segments):
                if update_progress:
                    self.currentSearchInfo = {
                        'title': '{series_name} Season {season}'.format(series_name=series_obj.name,
                                                                        season=season)
                    }

                backlog_queue_item = BacklogQueueItem(series_obj, segment)
                app.search_queue_scheduler.action.add_item(backlog_queue_item)  # @UndefinedVariable

            if not segments:
                log.debug(u'Nothing needs to be downloaded for {0!r}, skipping', series_obj.name)

        return True

    def _search_in_batches(self, show_list, from_date, batch_size, resume):
        """Queue wanted segments in bounded batches, refilling as searches complete.

        Each batch is queued only once the number of pending backlog searches
        has dropped to the configured threshold, so a large library never floods
        the search queue and slow providers are not hammered.

        Two positions are tracked. ``queued_cursor`` (memory only) is where the
        planner is, so a segment is not queued twice in this process. The
        persisted cursor only ever advances from :meth:`record_completed`, when
        an item's search actually ran, giving at-least-once semantics: after a
        crash a segment may be searched again, but never skipped.

        Wanted segments are consumed from one iterator for the whole pass, so a
        refill never re-scans seasons already walked. ``batch_size`` and the
        refill threshold are fixed for the pass.

        :return: ``True`` when the whole pass completed, ``False`` when interrupted.
        """
        threshold = effective_refill_threshold(batch_size, app.BACKLOG_BATCH_REFILL_THRESHOLD)

        queued_cursor = self._get_cursor() if resume else None
        with self._cursor_lock:
            self._completed_cursor = queued_cursor
            self._blocked_key = None
            completion_epoch = self._completion_epoch

        if queued_cursor:
            log.info(u'Resuming backlog search from cursor {0}', serialize_cursor(queued_cursor))

        # One stable walk of the library for the whole pass. Refills only take
        # the next ``islice``; they do not call ``get_wanted_segments`` again
        # for shows already visited.
        segments = iter_wanted_segments(show_list, from_date, queued_cursor)
        pending_retry = None

        while True:
            if not self._wait_for_capacity(threshold):
                return self._interrupted()

            batch = []
            if pending_retry is not None:
                batch.append(pending_retry)
                pending_retry = None

            if len(batch) < batch_size:
                batch.extend(list(islice(segments, batch_size - len(batch))))

            if not batch:
                break

            queued_count = 0
            for series_obj, season, segment, key in batch:
                self.currentSearchInfo = {'title': '{series_name} Season {season}'.format(series_name=series_obj.name,
                                                                                          season=season)}

                backlog_queue_item = BacklogQueueItem(
                    series_obj,
                    segment,
                    backlog_cursor_key=key if resume else None,
                    backlog_completion_epoch=completion_epoch if resume else None,
                )
                # ``SearchQueue.add_item`` rejects a segment already represented
                # by a FailedQueueItem (or another backlog item). That rejection
                # must not advance the planner or count as backlog completion.
                if not app.search_queue_scheduler.action.add_item(backlog_queue_item):  # @UndefinedVariable
                    if not self._wait_for_segment_slot(series_obj, segment):
                        return self._interrupted()
                    if not app.search_queue_scheduler.action.add_item(backlog_queue_item):  # @UndefinedVariable
                        # Keep the segment resumable: do not advance past it,
                        # and retry it before consuming further iterator items.
                        pending_retry = (series_obj, season, segment, key)
                        break

                queued_cursor = key
                queued_count += 1

            if queued_count:
                log.info(u'Queued a backlog batch of {0} season segment(s), waiting for the search queue to drain',
                         queued_count)

            if pending_retry is not None:
                # Conflicting work is still holding the segment. Wait until that
                # representation leaves the queue, then retry only this segment.
                series_obj, season, segment, key = pending_retry
                if not self._wait_for_segment_slot(series_obj, segment):
                    return self._interrupted()
                continue

        # The pass is only complete once the last queued searches actually ran;
        # clearing the cursor earlier would skip them after a restart.
        if not self._wait_for_capacity(0):
            return self._interrupted()

        if resume:
            with self._cursor_lock:
                blocked = self._blocked_key
            if blocked is not None:
                log.info(u'Backlog pass finished with unsearched segment {0}; keeping resume cursor',
                         serialize_cursor(blocked))
                return False
            self._clear_cursor()

        return True

    def _wait_for_segment_slot(self, series_obj, segment):
        """Block until ``show``/``segment`` is no longer represented in the search queue.

        Used when a backlog item was rejected because a ``FailedQueueItem`` (or
        another search item) already owns that segment. Returns ``False`` when
        the scheduler is stopping.
        """
        search_queue = app.search_queue_scheduler.action
        while not self._should_stop():
            self._capacity.clear()
            if not search_queue.is_in_queue(series_obj, segment):
                current = search_queue.current_item
                conflict = (
                    current is not None
                    and getattr(current, 'show', None) == series_obj
                    and getattr(current, 'segment', None) == segment
                )
                if not conflict:
                    return True
            self._wait_for_wakeup()
        return False

    def _clear_cursor(self):
        """Drop the persisted resume cursor once a full pass completed."""
        with self._cursor_lock:
            self._completion_epoch += 1
            self._completed_cursor = None
            self._blocked_key = None
            self._set_cursor(None)

    def _interrupted(self):
        """Log an interrupted pass and report failure so ``last_backlog`` stays untouched."""
        with self._cursor_lock:
            completed = self._completed_cursor
        log.info(u'Backlog search interrupted, it will resume after the last completed segment {0!r}',
                 serialize_cursor(completed))
        return False

    def _wait_for_capacity(self, threshold):
        """Block until pending backlog searches drop to ``threshold``.

        :return: ``False`` when the application is shutting down.
        """
        while not self._should_stop():
            # Clear before counting so a completion that lands in between is
            # not lost and wakes the wait immediately.
            self._capacity.clear()

            pending = app.search_queue_scheduler.action.backlog_pending()
            if pending <= threshold:
                return True

            log.debug(u'{0} backlog search(es) pending, waiting for capacity (threshold: {1})', pending, threshold)
            self._wait_for_wakeup()

        return False

    def _wait_for_wakeup(self):
        """Sleep until a completion notification, a stop request or the fallback timeout."""
        deadline = time.monotonic() + CAPACITY_WAIT_FALLBACK_SECONDS
        while not self._should_stop() and time.monotonic() < deadline:
            self._capacity.wait(STOP_CHECK_SECONDS)
            if self._capacity.is_set():
                return

    @staticmethod
    def _should_stop():
        """Check whether the backlog scheduler thread was asked to stop."""
        backlog_scheduler = app.backlog_search_scheduler
        return backlog_scheduler is not None and backlog_scheduler.stop.is_set()

    def _get_last_backlog(self):
        """Get the last time backloged runned."""
        log.debug(u'Retrieving the last check time from the DB')

        main_db_con = db.DBConnection()
        sql_results = main_db_con.select('SELECT last_backlog '
                                         'FROM info')

        if not sql_results:
            last_backlog = 1
        elif sql_results[0]['last_backlog'] is None or sql_results[0]['last_backlog'] == '':
            last_backlog = 1
        else:
            last_backlog = int(sql_results[0]['last_backlog'])
            if last_backlog > datetime.date.today().toordinal():
                last_backlog = 1

        self._last_backlog = last_backlog
        return self._last_backlog

    @staticmethod
    def _set_last_backlog(when):
        """Set the last backlog in the DB."""
        log.debug(u'Setting the last backlog in the DB to {0}', when)

        main_db_con = db.DBConnection()
        sql_results = main_db_con.select('SELECT last_backlog '
                                         'FROM info')

        if not sql_results:
            main_db_con.action('INSERT INTO info (last_backlog, last_indexer) '
                               'VALUES (?,?)', [str(when), 0])
        else:
            main_db_con.action('UPDATE info '
                               'SET last_backlog={0}'.format(when))

    @staticmethod
    def _get_cursor():
        """Get the persisted backlog batch cursor from the DB."""
        main_db_con = db.DBConnection()
        sql_results = main_db_con.select('SELECT backlog_cursor FROM info')

        if not sql_results:
            return None

        return parse_cursor(sql_results[0]['backlog_cursor'])

    @staticmethod
    def _set_cursor(key):
        """Persist the backlog batch cursor in the DB. ``None`` clears it."""
        value = serialize_cursor(key)
        log.debug(u'Setting the backlog cursor in the DB to {0!r}', value)

        main_db_con = db.DBConnection()
        sql_results = main_db_con.select('SELECT backlog_cursor FROM info')

        if not sql_results:
            main_db_con.action('INSERT INTO info (last_backlog, last_indexer, backlog_cursor) '
                               'VALUES (?,?,?)', [0, 0, value])
        else:
            main_db_con.action('UPDATE info SET backlog_cursor = ?', [value])

    def run(self, force=False):
        """Run the backlog."""
        try:
            if force:
                self.forced = True

            # Push an update to any open Web UIs through the WebSocket
            ws.Message('QueueItemUpdate', self._to_json).push()
            self.search_backlog()
            ws.Message('QueueItemUpdate', self._to_json).push()

        except Exception:
            self.amActive = False
            raise
