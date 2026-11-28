"""Bounded, detached statistic snapshots invalidated by database and show state."""
from copy import deepcopy
from threading import Lock

from medusa import app


class StatisticsCache:
    """Keep one result and serialize concurrent fills without retaining races."""

    def __init__(self):
        """Create an empty single-entry cache."""
        self._lock = Lock()
        self._key = None
        self._value = None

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
                return deepcopy(self._value)
            value = load()
            if key == (database.change_token, context()):
                self._key = key
                self._value = deepcopy(value)
            else:
                self._key = None
                self._value = None
            return value


def statistics_context(today):
    """Include date rollover and unsaved show changes that affect statistics."""
    return today, tuple(
        (id(show), getattr(show, 'indexer', None), getattr(show, 'series_id', None),
         show.paused, show.status, getattr(show, 'airs', None), getattr(show, 'network', None))
        for show in app.showList
    )


overall_statistics = StatisticsCache()
per_show_statistics = StatisticsCache()
