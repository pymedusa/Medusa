"""Worker caches release idle episodes without losing pending work."""
import copy
import gc
import weakref
from types import SimpleNamespace

from medusa import db
from medusa.queues.generic_queue import GenericQueue, QueueItem
from medusa.tv.episode_cache import retain_episode_cache

import pytest


def test_clean_episodes_and_related_cycles_are_collectable(create_tvshow):
    """A completed worker cannot leave its clean episode graph rooted in Series."""
    show = create_tvshow(indexer=3, indexerid=83)
    first = show.get_episode(1, 1, initialize=False)
    second = show.get_episode(1, 2, initialize=False)
    first.related_episodes = [second]
    second.related_episodes = [first]
    first.reset_dirty()
    second.reset_dirty()
    references = [weakref.ref(first), weakref.ref(second)]
    del first, second
    gc.collect()
    assert all(reference() is None for reference in references)
    assert not show.episodes[1]


def test_dirty_transitions_pin_and_release_the_same_episode(create_tvshow):
    """Unsaved changes survive losing the caller, then release after persistence."""
    show = create_tvshow(indexer=3, indexerid=83)
    episode = show.get_episode(1, 1, initialize=False)
    episode.reset_dirty()
    episode.name = 'Pending update'
    reference = weakref.ref(episode)
    del episode
    gc.collect()
    assert reference() is show.get_episode(1, 1)
    assert reference().name == 'Pending update'
    show.flush_episodes()
    assert reference() is show.get_episode(1, 1)
    reference().reset_dirty()
    gc.collect()
    assert reference() is None


def test_pending_job_keeps_clean_identity_across_flush(create_tvshow):
    """Eviction must not replace an episode still owned by pending/active work."""
    show = create_tvshow(indexer=3, indexerid=83)
    episode = show.get_episode(1, 1, initialize=False)
    episode.reset_dirty()
    queue = GenericQueue()
    job = QueueItem('isolated pending job')
    job.segment = [episode]
    queue.add_item(job)
    reference = weakref.ref(episode)
    del episode
    show.flush_episodes()
    gc.collect()
    assert show.get_episode(1, 1) is job.segment[0] is reference()
    queue.queue.clear()
    del job
    gc.collect()
    assert reference() is None


def test_failed_save_retains_dirty_episode(create_tvshow, monkeypatch):
    """An unwound persistence failure leaves the only surviving dirty object cached."""
    show = create_tvshow(indexer=3, indexerid=83)

    def fail(*args):
        """Reject writes without touching a real database."""
        raise RuntimeError('isolated failure')

    monkeypatch.setattr(db, 'DBConnection', lambda: SimpleNamespace(upsert=fail))
    episode = show.get_episode(1, 1, initialize=False)
    with pytest.raises(RuntimeError, match='isolated failure'):
        episode.save_to_db()
    reference = weakref.ref(episode)
    del episode
    gc.collect()
    assert reference() is show.get_episode(1, 1)
    assert reference().dirty


def test_request_copy_does_not_replace_or_pin_worker_episode(create_tvshow):
    """Copying a live cached object must not transfer ownership to the copy."""
    show = create_tvshow(indexer=3, indexerid=83)
    episode = show.get_episode(1, 1, initialize=False)
    episode.reset_dirty()
    copied = copy.copy(episode)
    copied.name = 'Request-local title'
    assert show.get_episode(1, 1) is episode
    reference = weakref.ref(episode)
    del episode
    gc.collect()
    assert reference() is None
    assert copied.name == 'Request-local title'


@pytest.mark.parametrize('fail', [False, True])
def test_update_context_reuses_clean_objects_then_releases_them(create_tvshow, fail):
    """A job can reuse its first pass without retaining its objects after success/failure."""
    show = create_tvshow(indexer=3, indexerid=83)
    references = []

    @retain_episode_cache
    def update():
        for number in range(1, 4):
            episode = show.get_episode(1, number, initialize=False)
            episode.reset_dirty()
            references.append(weakref.ref(episode))
        del episode
        gc.collect()
        assert all(reference() is show.get_episode(1, number)
                   for number, reference in enumerate(references, 1))
        if fail:
            raise RuntimeError('isolated job failure')

    if fail:
        with pytest.raises(RuntimeError, match='isolated job failure'):
            update()
    else:
        update()
    gc.collect()
    assert all(reference() is None for reference in references)


def test_cache_iteration_pins_values_until_iteration_completes(create_tvshow):
    """MutableMapping views must not fail if the caller releases worker references."""
    show = create_tvshow(indexer=3, indexerid=83)
    episodes = [show.get_episode(1, number, initialize=False) for number in range(1, 4)]
    for episode in episodes:
        episode.reset_dirty()
    del episode
    references = [weakref.ref(episode) for episode in episodes]
    items = iter(show.episodes[1].items())
    first = next(items)
    del episodes
    gc.collect()
    assert all(reference() is not None for reference in references)
    assert [number for number, episode in items] == [2, 3]
    del first, items
    gc.collect()
    assert all(reference() is None for reference in references)


def test_cache_views_survive_explicit_deletion(create_tvshow):
    """Deletion during another reader's traversal cannot produce missing-key errors."""
    show = create_tvshow(indexer=3, indexerid=83)
    episode = show.get_episode(1, 1, initialize=False)
    episode.reset_dirty()
    items, values = show.episodes[1].items(), show.episodes[1].values()
    del show.episodes[1][1]
    assert list(items) == [(1, episode)]
    assert list(values) == [episode]
