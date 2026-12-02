"""Application-owned show list with mutation-aware identity lookup."""
from collections import OrderedDict
from operator import attrgetter
from threading import RLock

from medusa.helper.exceptions import MultipleShowObjectsException


class ShowList(list):
    """Keep list behavior while tracking changes reported by live Series objects.

    Lists containing uninstrumented objects retain ordinary scan semantics.
    Series reports edits only to the current application library, so callers
    must use the index only when this collection is app.showList.
    """

    def __init__(self, values=()):
        """Create a fresh library generation without retaining old cache state."""
        super().__init__(values)
        self._lock = RLock()
        self._generation = object()
        self._revision = 0
        self._ordered = OrderedDict()
        self._index = None
        self._rebuild_members()

    def _rebuild_members(self):
        self._members = {id(show) for show in self}
        self._tracked = all(getattr(show, '_tracks_library_changes', False) is True for show in self)

    def _invalidate(self, identity=True):
        self._revision += 1
        self._ordered.clear()
        if identity:
            self._index = None

    @property
    def token(self):
        """Return a constant-size state token, or None for untracked objects."""
        with self._lock:
            return (self._generation, self._revision) if self._tracked else None

    def touch(self, show, field):
        """Invalidate only when the edited object belongs to this library."""
        if id(show) not in self._members:
            return
        with self._lock:
            if id(show) in self._members:
                self._invalidate(identity=field in ('indexer', 'indexerid'))

    def find(self, indexer, series_id):
        """Find one matching identity, preserving ambiguous-duplicate behavior."""
        with self._lock:
            try:
                hash(series_id)
                indexed = self._tracked
            except TypeError:
                indexed = False
            if not indexed:
                matches = [show for show in self if show.indexer == indexer and show.indexerid == series_id]
                if len(matches) > 1:
                    raise MultipleShowObjectsException((indexer, series_id))
                return matches[0] if matches else None
            if self._index is None:
                index = {}
                for show in self:
                    key = show.indexer, show.indexerid
                    index[key] = None if key in index else show
                self._index = index
            key = indexer, series_id
            if key in self._index and self._index[key] is None:
                raise MultipleShowObjectsException(key)
            return self._index.get(key)

    def page(self, sorting, paused, start, limit, title_with_year):
        """Reuse at most four ordered views; retain the full-response fallback."""
        with self._lock:
            if not self._tracked:
                return None
            key = tuple(sorting), paused, title_with_year
            ordered = self._ordered.get(key)
            if ordered is None:
                shows = [show for show in self if paused is None or show.paused == paused]
                if not start and limit >= len(shows):
                    return None
                for field, reverse in reversed(sorting):
                    shows.sort(key=attrgetter(field), reverse=reverse)
                ordered = tuple(shows)
                self._ordered[key] = ordered
                if len(self._ordered) > 4:
                    self._ordered.popitem(last=False)
            else:
                self._ordered.move_to_end(key)
                if not start and limit >= len(ordered):
                    return None
            return ordered[start:start + limit], len(ordered)

    def append(self, value):
        """Keep startup/addition tracking constant-time per appended show."""
        with self._lock:
            super().append(value)
            self._members.add(id(value))
            self._tracked = self._tracked and getattr(value, '_tracks_library_changes', False) is True
            self._invalidate()

    def _mutate(self, operation, *args, **kwargs):
        with self._lock:
            try:
                return operation(self, *args, **kwargs)
            finally:
                # Sorting and generator extension can fail after changing rows.
                self._rebuild_members()
                self._invalidate()

    def extend(self, values):
        """Track bulk additions, including a partially failing iterator."""
        return self._mutate(list.extend, values)

    def insert(self, index, value):
        """Track insertion."""
        return self._mutate(list.insert, index, value)

    def remove(self, value):
        """Track removal."""
        return self._mutate(list.remove, value)

    def pop(self, index=-1):
        """Track removal by position."""
        return self._mutate(list.pop, index)

    def clear(self):
        """Release identities when the library is cleared."""
        return self._mutate(list.clear)

    def __setitem__(self, key, value):
        """Track replacements and slice assignments, even at unchanged length."""
        return self._mutate(list.__setitem__, key, value)

    def __delitem__(self, key):
        """Track item and slice deletion."""
        return self._mutate(list.__delitem__, key)

    def __iadd__(self, values):
        """Preserve in-place list addition."""
        return self._mutate(list.__iadd__, values)

    def __imul__(self, count):
        """Preserve in-place repetition and duplicate semantics."""
        return self._mutate(list.__imul__, count)

    def reverse(self):
        """Track ordering changes."""
        return self._mutate(list.reverse)

    def sort(self, *, key=None, reverse=False):
        """Track ordering changes even if sorting fails."""
        return self._mutate(list.sort, key=key, reverse=reverse)

    def __reduce__(self):
        """Copies/pickles rebuild locks and caches from the list contents."""
        return type(self), (list(self),)
