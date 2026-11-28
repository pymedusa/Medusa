"""Bound repeated directory walks while keeping application file changes fresh."""
import os
import threading
from collections import OrderedDict
from functools import wraps
from time import monotonic


class FolderSizeCache:
    """Cache scalar sizes for 30 seconds, sharing concurrent scans of one folder."""

    def __init__(self, ttl=30, capacity=2048):
        """Bound retained paths independently of the number of shows ever visited."""
        self.ttl = ttl
        self.capacity = capacity
        self._values = OrderedDict()
        self._inflight = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(path):
        return os.path.abspath(path) if path else ''

    def get(self, path, loader):
        """Keep filesystem work outside the shared lock without retaining invalidated scans."""
        key = self._key(path)
        while True:
            with self._lock:
                cached = self._values.get(key)
                if cached is not None and cached[0] > monotonic():
                    self._values.move_to_end(key)
                    return cached[1]
                self._values.pop(key, None)
                pending = self._inflight.get(key)
                if pending is None:
                    pending = [threading.Event(), False]
                    self._inflight[key] = pending
                    break
            pending[0].wait()

        try:
            value = loader(path)
            with self._lock:
                if not pending[1]:
                    self._values[key] = (monotonic() + self.ttl, value)
                    self._values.move_to_end(key)
                    while len(self._values) > self.capacity:
                        self._values.popitem(last=False)
            return value
        finally:
            with self._lock:
                self._inflight.pop(key, None)
                pending[0].set()

    def invalidate(self, path):
        """Discard cached results and prevent an ongoing scan from repopulating them."""
        key = self._key(path)
        with self._lock:
            self._values.pop(key, None)
            pending = self._inflight.get(key)
            if pending is not None:
                pending[1] = True


folder_sizes = FolderSizeCache()


def invalidates_folder_size(method):
    """Invalidate both old and new locations even when a file operation fails."""
    @wraps(method)
    def wrapped(item, *args, **kwargs):
        series = getattr(item, 'series', item)
        old_location = getattr(series, 'location', '')
        folder_sizes.invalidate(old_location)
        try:
            return method(item, *args, **kwargs)
        finally:
            folder_sizes.invalidate(old_location)
            folder_sizes.invalidate(getattr(series, 'location', ''))
    return wrapped
