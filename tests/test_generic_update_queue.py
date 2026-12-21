# coding=utf-8
"""Tests for scheduling recommended show updates."""

from types import SimpleNamespace

from medusa import app, generic_update_queue
from medusa.generic_update_queue import (
    GenericQueueActions,
    GenericQueueScheduler,
    RecommendedShowQueueItem,
    RecommendedShowUpdateScheduler,
)
from medusa.helper.exceptions import CantUpdateRecommendedShowsException

from mock.mock import Mock

import pytest


@pytest.fixture
def recommended_queue(monkeypatch):
    """Enable all providers without starting workers or making network requests."""
    for setting in ('CACHE_RECOMMENDED_SHOWS', 'CACHE_RECOMMENDED_TRAKT', 'USE_TRAKT',
                    'CACHE_RECOMMENDED_IMDB', 'CACHE_RECOMMENDED_ANIDB', 'CACHE_RECOMMENDED_ANILIST'):
        monkeypatch.setattr(app, setting, True)
    queue = GenericQueueScheduler()
    monkeypatch.setattr(app, 'generic_queue_scheduler', SimpleNamespace(action=queue))
    monkeypatch.setattr(generic_update_queue, 'log', Mock())
    return queue


@pytest.mark.parametrize('state', ['running', 'queued'])
def test_duplicate_update_does_not_skip_later_providers(recommended_queue, state):
    """An IMDb overlap must not prevent AniDB and AniList from being scheduled."""
    imdb = GenericQueueActions.UPDATE_RECOMMENDED_LIST_IMDB
    if state == 'running':
        recommended_queue.current_item = Mock(action_id=imdb)
        recommended_queue.current_item.is_alive.return_value = True
    else:
        recommended_queue.add_recommended_show_update(imdb)

    # Manual API callers still receive the duplicate conflict.
    with pytest.raises(CantUpdateRecommendedShowsException, match='already ' + state):
        recommended_queue.add_recommended_show_update(imdb)

    scheduler = RecommendedShowUpdateScheduler()
    scheduler.run()

    actions = [item.action_id for item in recommended_queue.queue]
    assert actions.count(imdb) == (1 if state == 'queued' else 0)
    for action in (GenericQueueActions.UPDATE_RECOMMENDED_LIST_TRAKT,
                   GenericQueueActions.UPDATE_RECOMMENDED_LIST_ANIDB,
                   GenericQueueActions.UPDATE_RECOMMENDED_LIST_ANILIST):
        assert actions.count(action) == 1
    generic_update_queue.log.exception.assert_not_called()
    assert scheduler.amActive is False


def test_finished_worker_does_not_block_new_update(recommended_queue):
    """A worker retained until the next queue tick must not count as running."""
    imdb = GenericQueueActions.UPDATE_RECOMMENDED_LIST_IMDB
    worker = RecommendedShowQueueItem(imdb)
    # Use a real completed thread, without executing a recommendation fetch.
    worker.run = lambda: None
    worker.start()
    worker.join(timeout=5)
    assert not worker.is_alive()
    recommended_queue.current_item = worker

    scheduler = RecommendedShowUpdateScheduler()
    scheduler.run()

    assert [item.action_id for item in recommended_queue.queue].count(imdb) == 1
    generic_update_queue.log.exception.assert_not_called()
    assert scheduler.amActive is False


@pytest.mark.parametrize('disabled, expected', [
    (None, [1, 2, 3, 4]),
    ('CACHE_RECOMMENDED_SHOWS', []),
    ('CACHE_RECOMMENDED_TRAKT', [2, 3, 4]),
    ('USE_TRAKT', [2, 3, 4]),
    ('CACHE_RECOMMENDED_IMDB', [1, 3, 4]),
    ('CACHE_RECOMMENDED_ANIDB', [1, 2, 4]),
    ('CACHE_RECOMMENDED_ANILIST', [1, 2, 3]),
])
def test_scheduler_respects_enabled_providers(recommended_queue, monkeypatch, disabled, expected):
    """Only enabled providers are queued, and even an early return clears activity."""
    if disabled:
        monkeypatch.setattr(app, disabled, False)
    scheduler = RecommendedShowUpdateScheduler()

    scheduler.run()

    assert [item.action_id for item in recommended_queue.queue] == expected
    assert scheduler.amActive is False


def test_unexpected_scheduling_failure_clears_activity(recommended_queue, monkeypatch):
    """Unexpected failures remain visible and do not leave the scheduler active."""
    scheduler = RecommendedShowUpdateScheduler()

    def fail(action):
        assert scheduler.amActive is True
        raise RuntimeError('Cannot enqueue update')

    monkeypatch.setattr(recommended_queue, 'add_recommended_show_update', fail)
    scheduler.run()

    generic_update_queue.log.exception.assert_called_once()
    assert scheduler.amActive is False


def test_failed_imdb_chart_warns_without_exposing_response(requests_mock, imdb_warnings):
    """The queue should identify a failed recommendations chart with one warning."""
    requests_mock.post('https://api.graphql.imdb.com/', status_code=403, text='private response')
    item = RecommendedShowQueueItem(GenericQueueActions.UPDATE_RECOMMENDED_LIST_IMDB)
    item._get_imdb_shows()
    warnings = [record.getMessage() for record in imdb_warnings.records if record.name == 'medusa.generic_update_queue']
    assert len(warnings) == 1
    assert 'IMDb recommendations' in warnings[0]
    assert 'HTTP 403' in warnings[0]
    assert 'private response' not in imdb_warnings.text
