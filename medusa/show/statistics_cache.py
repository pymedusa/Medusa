"""Bounded, detached statistic snapshots invalidated by database and show state."""
from copy import deepcopy
from threading import Lock

from medusa import app
from medusa.show.library import ShowList


class StatisticsCache:
    """Keep one result and serialize concurrent fills without retaining races."""

    def __init__(self, copy_value=deepcopy):
        """Create an empty single-entry cache."""
        self._lock = Lock()
        self._key = None
        self._value = None
        self._copy_value = copy_value

    def get(self, database, context, load):
        """Return a detached value, caching only a stable database/context read."""
        with self._lock:
            token = getattr(database, 'change_token', None)
            if token is None:
                # Lightweight database adapters without mutation tracking must
                # never reuse potentially stale aggregates.
                return load()
            key = token, context()
            if key == self._key:
                snapshot = self._value
            else:
                value = load()
                if key == (database.change_token, context()):
                    self._key = key
                    self._value = self._copy_value(value)
                else:
                    self._key = None
                    self._value = None
                return value
        # Published snapshots are never modified. Detach outside the lock so
        # one reader's copy does not block another reader or a new cache fill.
        return self._copy_value(snapshot)


def statistics_context(today):
    """Include date rollover and unsaved show changes that affect statistics."""
    if isinstance(app.showList, ShowList):
        token = app.showList.token
        if token is not None:
            return today, token
    return today, tuple(
        (id(show), getattr(show, 'indexer', None), getattr(show, 'series_id', None),
         show.paused, show.status, getattr(show, 'airs', None), getattr(show, 'network', None))
        for show in app.showList
    )


def copy_statistic_rows(rows):
    """Detach flat SQLite aggregate rows; their scalar values are immutable."""
    return [row.copy() for row in rows]


overall_statistics = StatisticsCache()
per_show_statistics = StatisticsCache(copy_value=copy_statistic_rows)
