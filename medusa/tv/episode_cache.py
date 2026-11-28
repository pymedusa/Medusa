"""Keep pending episode changes alive without retaining idle worker objects."""
from collections.abc import MutableMapping
from threading import RLock
from weakref import WeakValueDictionary, ref


class EpisodeCache(MutableMapping):
    """Weak identities for clean episodes, strong ownership for unsaved changes."""

    def __init__(self, episodes=()):
        """Create a season cache, optionally retaining existing episode identities."""
        self._clean = WeakValueDictionary()
        self._dirty = {}
        self._lock = RLock()
        self.update(episodes)

    def __getitem__(self, key):
        """Return the dirty or still actively referenced clean episode."""
        with self._lock:
            if key in self._dirty:
                return self._dirty[key]
            return self._clean[key]

    def __setitem__(self, key, episode):
        """Register an episode and pin it only while its changes are unsaved."""
        with self._lock:
            self._clean[key] = episode
            episode._episode_cache = ref(self)
            if episode.dirty:
                self._dirty[key] = episode
            else:
                self._dirty.pop(key, None)

    def __delitem__(self, key):
        """Remove an identity after an explicit episode deletion."""
        with self._lock:
            del self._clean[key]
            self._dirty.pop(key, None)

    def __iter__(self):
        """Snapshot keys so garbage collection cannot resize an iteration."""
        with self._lock:
            return iter(list(self._clean))

    def __len__(self):
        """Return the number of live cached identities."""
        with self._lock:
            return len(self._clean)

    def sync_dirty(self, episode):
        """Track dirty transitions without adopting request-local episode copies."""
        with self._lock:
            key = episode.episode
            if self._clean.get(key) is not episode:
                return
            if episode.dirty:
                self._dirty[key] = episode
            else:
                self._dirty.pop(key, None)
