"""Bounded, detached statistic snapshots invalidated by database and show state."""
import sqlite3
from copy import deepcopy
from threading import Lock

from medusa import app, db


class StatisticsCache:
    """Keep one result and serialize concurrent fills without retaining races."""

    def __init__(self, copy_value=deepcopy):
        """Create an empty single-entry cache."""
        self._lock = Lock()
        self._key = None
        self._value = None
        self._copy_value = copy_value
        self._reader = None
        self._reader_source = None

    def get(self, database, context, load):
        """Return a detached value, caching only a stable database/context read."""
        with self._lock:
            snapshot, detach = self._get_locked(database, context, load)
        # Published snapshots are never modified. Detach outside the lock so
        # one reader's copy does not block another reader or a new cache fill.
        return self._copy_value(snapshot) if detach else snapshot

    def get_isolated(self, database, context, load):
        """Fill through one read-only connection without locking ordinary reads."""
        with self._lock:
            selected = database
            if (isinstance(getattr(database, 'connection', None), sqlite3.Connection)
                    and all(hasattr(database, name) for name in ('path', 'filename', 'suffix'))):
                source = database.path, database.connection
                if source != self._reader_source:
                    if self._reader is not None:
                        self._reader.close()
                    self._reader = db.ReadOnlyDBConnection(database)
                    self._reader_source = source
                selected = self._reader
            snapshot, detach = self._get_locked(selected, context, lambda: load(selected))
        return self._copy_value(snapshot) if detach else snapshot

    def _get_locked(self, database, context, load):
        token = (getattr(database, 'change_token', None)
                 if hasattr(type(database), 'change_token') or 'change_token' in vars(database) else None)
        if token is None:
            # Lightweight database adapters without mutation tracking must
            # never reuse potentially stale aggregates.
            return load(), False
        key = token, context()
        if key == self._key:
            return self._value, True
        value = load()
        if key == (database.change_token, context()):
            self._key = key
            self._value = self._copy_value(value)
        else:
            self._key = None
            self._value = None
        return value, False

    def close(self):
        """Release the reader and its detached result, e.g. for isolated tests."""
        with self._lock:
            if self._reader is not None:
                self._reader.close()
            self._reader = self._reader_source = self._key = self._value = None


def statistics_context(today):
    """Include date rollover and unsaved show changes that affect statistics."""
    if hasattr(app.showList, 'token'):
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
