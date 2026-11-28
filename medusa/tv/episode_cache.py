"""Keep pending episode changes alive without retaining idle worker objects."""
from collections.abc import MutableMapping
from contextvars import ContextVar
from functools import wraps
from threading import RLock
from weakref import WeakValueDictionary, ref


_job_episodes = ContextVar('job_episodes', default=None)


def retain_episode_cache(function):
    """Reuse clean objects throughout one worker operation, then release them."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        if _job_episodes.get() is not None:
            return function(*args, **kwargs)
        token = _job_episodes.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _job_episodes.reset(token)
    return wrapped


def _retain_for_job(episode):
    """Keep an active operation's episode identities until that operation exits."""
    retained = _job_episodes.get()
    if retained is not None:
        retained[id(episode)] = episode
    return episode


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
                return _retain_for_job(self._dirty[key])
            return _retain_for_job(self._clean[key])

    def __setitem__(self, key, episode):
        """Register an episode and pin it only while its changes are unsaved."""
        with self._lock:
            _retain_for_job(episode)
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
        """Pin a snapshot so mapping views cannot lose values between lookups."""
        with self._lock:
            return (key for key, episode in list(self._clean.items()))

    def __len__(self):
        """Return the number of live cached identities."""
        with self._lock:
            return len(self._clean)

    def items(self):
        """Return pinned pairs, unaffected by concurrent explicit cache deletions."""
        with self._lock:
            return tuple(self._clean.items())

    def values(self):
        """Return pinned values without later lookups into a changing mapping."""
        return tuple(episode for key, episode in self.items())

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
