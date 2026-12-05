"""Finished histories retain API data without retaining worker object graphs."""
import gc
import threading
import weakref
from types import SimpleNamespace

from medusa.queues.generic_queue import CompletedQueueItem, GenericQueue, QueueItem, fifo
from medusa.search import MANUAL_SEARCH
from medusa.search import manual

import pytest


@pytest.mark.parametrize('success', [True, False])
def test_queue_completion_releases_thread_payload_but_keeps_public_result(monkeypatch, success):
    """Both successful and failed completed jobs are collectable after the next tick."""
    queue = GenericQueue()
    job = QueueItem('post process')
    payload = QueueItem('large isolated payload')
    job.payload = payload
    job.success = success
    job._to_json['result'] = {'log': ['finished'], 'files': ['example.mkv']}
    monkeypatch.setattr(job, 'start', lambda: None)
    old_name = threading.current_thread().name
    try:
        queue.add_item(job)
        queue.run()
        assert queue.history == [job]
        assert queue.current_item is job
        job_ref, payload_ref = weakref.ref(job), weakref.ref(payload)
        queue.run()
        result = queue.history[0]
        assert isinstance(result, CompletedQueueItem)
        assert result.identifier == job.identifier and result.name == job.name
        assert result.to_json['success'] is success
        assert result.to_json['inProgress'] is False
        assert result.to_json['result'] == {'log': ['finished'], 'files': ['example.mkv']}
        job._to_json['result']['log'].append('later mutation')
        assert result.to_json['result']['log'] == ['finished']
        # Undo the bound monkeypatch before checking lifetime: pytest otherwise
        # keeps the patched target alive until fixture teardown.
        monkeypatch.undo()
        del job, payload
        gc.collect()
        assert job_ref() is None and payload_ref() is None
    finally:
        threading.current_thread().name = old_name


def test_search_history_keeps_matching_contract_without_episode_references(create_tvshow, create_tvepisode, monkeypatch):
    """Completed search matching still works, including subsequent manual snatches."""
    show = create_tvshow(indexer=3, indexerid=83)
    episode = create_tvepisode(show, 1, 1)
    episode.reset_dirty()
    job = QueueItem('manual search', MANUAL_SEARCH)
    job.show = show
    job.segment = [episode]
    job.results = [episode]
    job.success = False
    history = job.history_snapshot()
    assert history is job.history_snapshot()
    monkeypatch.setattr(manual, 'SEARCH_HISTORY', [history])
    snatch = SimpleNamespace(show=show, segment=[episode])
    assert manual.update_finished_search_queue_item(snatch)
    assert history.segment[0].episode == 1
    assert history.segment[0] is not episode
    reference = weakref.ref(episode)
    del episode, job, snatch
    gc.collect()
    assert reference() is None
    assert history.show.identifier == show.identifier
    assert history.show is not show


def test_queue_and_search_histories_share_one_bounded_snapshot(create_tvshow):
    """The generic and search histories share JSON instead of copying it twice."""
    show = create_tvshow(indexer=3, indexerid=83)
    job = QueueItem('manual search', MANUAL_SEARCH)
    job.show = show
    job.segment = []
    queue = GenericQueue(max_history=2)
    queue.current_item = job
    queue.history.append(job)
    search_history = []
    fifo(search_history, job.history_snapshot(), 2)
    old_name = threading.current_thread().name
    try:
        queue.run()
    finally:
        threading.current_thread().name = old_name
    assert queue.history[0] is search_history[0]
    for number in range(3):
        fifo(queue.history, QueueItem(str(number)).history_snapshot(), 2)
    assert [item.name for item in queue.history] == ['1', '2']


def test_completed_history_observes_later_show_deletion(create_tvshow, monkeypatch):
    """A completed snapshot must not freeze the recently-deleted flag."""
    from medusa import app
    show = create_tvshow(indexer=3, indexerid=83)
    job = QueueItem('manual search', MANUAL_SEARCH)
    job.show, job.segment = show, []
    history = job.history_snapshot()
    monkeypatch.setattr(app, 'RECENTLY_DELETED', [])
    assert not history.show.is_recently_deleted
    app.RECENTLY_DELETED.append(show.indexer_slug)
    assert history.show.is_recently_deleted
    monkeypatch.setattr(app, 'showList', [])
    errors = []
    monkeypatch.setattr(manual.log, 'error', lambda *args: errors.append(args))
    assert manual.get_episodes(history, 'finished') == []
    assert errors == []
