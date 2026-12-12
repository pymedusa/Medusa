# coding=utf-8
"""Show update selection, failure isolation and cache persistence."""
from types import SimpleNamespace

from medusa.queues import show_queue
from medusa.schedulers import show_updater as module

from mock.mock import Mock

import pytest

from requests.exceptions import HTTPError, RequestException


@pytest.fixture
def env(monkeypatch):
    api = Mock()
    api.get_last_updated_series.return_value = [42]
    api.get_last_updated_seasons.return_value = {42: [1, 2]}
    wrapper = Mock(api_params={})
    wrapper.name = 'test-indexer'
    wrapper.indexer.return_value = api
    monkeypatch.setattr(module, 'indexerApi', Mock(return_value=wrapper))
    monkeypatch.setattr(module, 'MedusaSession', Mock())
    cache = Mock()
    cache.get_last_indexer_update.return_value = 9999000
    cache.get_pending_updates.return_value = {}
    monkeypatch.setattr(module, 'UpdateCache', Mock(return_value=cache))
    monkeypatch.setattr(module.time, 'time', lambda: 10000000)
    monkeypatch.setattr(module.network_timezones, 'update_network_dict', Mock())
    monkeypatch.setattr(module, 'refresh_exceptions_cache', Mock())
    indicator = Mock()
    monkeypatch.setattr(module.ui.ProgressIndicators, 'setIndicator', indicator)
    monkeypatch.setattr(module.ui, 'QueueProgressIndicator', Mock())
    show = Mock(indexer=1, indexerid=42, series_id=42, status='Continuing', paused=False, last_update_indexer=9999000)
    show.name = 'Test show'
    monkeypatch.setattr(module.app, 'showList', [show])
    queue = Mock()
    queue.hasPendingFileChecks.return_value = False
    queue.isBeingRefreshed.return_value = False
    monkeypatch.setattr(module.app, 'show_queue_scheduler', SimpleNamespace(action=queue))
    return SimpleNamespace(worker=module.ShowUpdater(), api=api, wrapper=wrapper, cache=cache,
                           queue=queue, show=show, indicator=indicator)


@pytest.mark.parametrize('seasons', [[1, 2], []])
def test_updates_changed_show(env, seasons):
    env.api.get_last_updated_seasons.return_value = {42: seasons}
    env.worker.run()
    if seasons:
        env.queue.updateShow.assert_called_once_with(env.show, season=seasons, update_cache=env.cache)
        env.queue.refreshShow.assert_called_once_with(env.show, True)
    else:
        env.queue.updateShow.assert_called_once_with(env.show, update_cache=env.cache)
        env.queue.refreshShow.assert_called_once_with(env.show, local_only=True)
    env.cache.set_last_indexer_update.assert_called_once_with('test-indexer', 10000000)
    assert env.worker.amActive is False
    env.indicator.assert_called_once()


@pytest.mark.parametrize('paused,stale,expected', [(True, False, False), (False, False, False), (False, True, True)])
def test_unchanged_and_paused_shows(env, paused, stale, expected):
    env.show.paused = paused
    env.show.last_update_indexer = 1 if stale else 9999000
    env.api.get_last_updated_series.return_value = []
    env.worker.run()
    assert env.queue.updateShow.called is expected
    if paused:
        env.wrapper.indexer.assert_not_called()


@pytest.mark.parametrize('timestamp,expected', [(None, 9913600), (1, 9395200), (9999000, 9999000)])
def test_indexer_update_window(env, timestamp, expected):
    env.cache.get_last_indexer_update.return_value = timestamp
    env.worker.run()
    env.api.get_last_updated_series.assert_called_once_with(expected, 12)


@pytest.mark.parametrize('error', [module.IndexerShowUpdatesNotSupported(), module.IndexerUnavailable()])
def test_series_update_failure_falls_back_to_full_update(env, error):
    env.api.get_last_updated_series.side_effect = error
    env.api.get_last_updated_seasons.side_effect = module.IndexerSeasonUpdatesNotSupported()
    env.worker.run()
    env.queue.updateShow.assert_called_once_with(env.show, update_cache=env.cache)


@pytest.mark.parametrize('stage,error', [
    ('connect', module.IndexerUnavailable()),
    ('series', module.IndexerException()), ('series', RequestException('offline')),
    ('series', HTTPError(response=SimpleNamespace(status_code=503))),
    ('series', HTTPError(response=SimpleNamespace(status_code=429))),
    ('series', RuntimeError('unexpected')),
    ('seasons', module.IndexerUnavailable()), ('seasons', module.IndexerException()),
    ('seasons', RuntimeError('unexpected')),
])
def test_indexer_errors_do_not_queue_updates(env, stage, error):
    method = {'connect': env.wrapper.indexer, 'series': env.api.get_last_updated_series,
              'seasons': env.api.get_last_updated_seasons}[stage]
    method.side_effect = error
    env.worker.run()
    env.queue.updateShow.assert_not_called()
    assert env.worker.amActive is False


@pytest.mark.parametrize('seasons,error', [
    ([], module.CantUpdateShowException()), ([], module.CantRefreshShowException()), ([], RuntimeError()),
    ([1], module.CantUpdateShowException()), ([1], RuntimeError()),
])
def test_queue_update_errors_are_contained(env, seasons, error):
    env.api.get_last_updated_seasons.return_value = {42: seasons}
    env.queue.updateShow.side_effect = error
    env.worker.run()
    assert env.worker.amActive is False
    env.indicator.assert_called_once()


@pytest.mark.parametrize('error', [module.CantRefreshShowException(), RuntimeError()])
def test_refresh_errors_are_contained(env, error):
    env.queue.refreshShow.side_effect = error
    env.worker.run()
    assert env.worker.amActive is False
    env.cache.set_last_indexer_update.assert_called_once()


def test_indexer_request_shared_across_shows(env, monkeypatch):
    other = Mock(indexer=1, indexerid=43, series_id=43, status='Continuing', paused=False, last_update_indexer=9999000)
    monkeypatch.setattr(module.app, 'showList', [env.show, other])
    env.worker.run()
    env.api.get_last_updated_series.assert_called_once()
    env.wrapper.indexer.assert_called_once()
    env.cache.get_last_indexer_update.assert_called_once()
    env.queue.updateShow.assert_called_once_with(env.show, season=[1, 2], update_cache=env.cache)


def test_unavailable_feed_is_checked_once_and_each_episode_change_can_retry(env, monkeypatch):
    other = Mock(indexer=1, indexerid=43, series_id=43, status='Continuing', paused=False, last_update_indexer=9999000)
    monkeypatch.setattr(module.app, 'showList', [env.show, other])
    env.api.get_last_updated_series.side_effect = module.IndexerUnavailable()
    env.api.get_last_updated_seasons.return_value = {42: [1], 43: []}
    env.worker.run()

    env.api.get_last_updated_series.assert_called_once()
    assert env.api.get_last_updated_seasons.call_count == 2
    env.queue.updateShow.assert_called_once_with(env.show, season=[1], update_cache=env.cache)
    env.cache.start_updates.assert_called_once_with({(1, 42): 9999000})


def test_update_cache_round_trip(show_update_cache, monkeypatch):
    monkeypatch.setattr(module.time, 'time', lambda: 123456)
    cache = show_update_cache
    assert cache.get_last_indexer_update('test') is None
    assert cache.get_last_update_season(1, 42, 1) == 0
    cache.set_last_indexer_update('test')
    cache.set_last_update_season(1, 42, 1)
    assert cache.get_last_indexer_update('test') == 123456
    assert cache.get_last_update_season(1, 42, 1) == 123456
    assert cache.get_last_update_season(1, 42, 2) == 0
    cache.start_updates({(1, 42): 123000, (4, 42): 122000})
    cache.finish_update(SimpleNamespace(indexer=1, series_id=42), {})
    assert cache.get_pending_updates() == {(4, 42): 122000}
    assert cache.get_last_update_season(1, 42, 1) == 123456


def test_failed_show_retries_from_original_cutoff(show_update_cache, env, monkeypatch):
    """A successful sibling can advance the feed without losing the failed show's edit."""
    monkeypatch.setattr(show_queue.ws, 'Message', Mock())
    monkeypatch.setattr(show_queue.QueueItemSeasonUpdate, 'finish', Mock())
    monkeypatch.setattr(show_queue.QueueItemUpdate, 'finish', Mock())
    monkeypatch.setattr(show_queue, 'replace_images', Mock())
    queue = show_queue.ShowQueue()
    monkeypatch.setattr(module.app, 'show_queue_scheduler', SimpleNamespace(action=queue))
    env.worker.update_cache = show_update_cache
    now = 10000000
    monkeypatch.setattr(module.time, 'time', lambda: now)
    other = Mock(indexer=1, indexerid=43, series_id=43, status='Continuing', paused=False, last_update_indexer=9999000)
    other.name = 'Second show'
    monkeypatch.setattr(module.app, 'showList', [env.show, other])
    for show in module.app.showList:
        show.to_json.return_value = {}
        show.load_episodes_from_db.return_value = {}
    env.show.load_episodes_from_indexer.side_effect = [module.IndexerUnavailable(), {1: {1: True}}]
    other.load_episodes_from_indexer.return_value = {1: {1: True}}
    env.api.get_last_updated_series.side_effect = [[42, 43], [], []]
    env.api.get_last_updated_seasons.return_value = {42: [1], 43: []}
    env.worker.run()
    for item in list(queue.queue):
        if isinstance(item, (show_queue.QueueItemUpdate, show_queue.QueueItemSeasonUpdate)):
            item.run()
    queue.queue.clear()
    assert show_update_cache.get_last_indexer_update('test-indexer') == now
    assert show_update_cache.get_pending_updates() == {(1, 42): now - 86400}

    now += 3600
    env.worker.run()
    updates = [item for item in queue.queue if isinstance(item, (show_queue.QueueItemUpdate, show_queue.QueueItemSeasonUpdate))]
    assert [item.show for item in updates] == [env.show]
    assert env.api.get_last_updated_seasons.call_args.kwargs['from_time'] == 10000000 - 86400
    updates[0].run()
    queue.queue.clear()
    now += 3600
    env.worker.run()
    assert all(item.local_only for item in queue.queue)
    assert show_update_cache.get_pending_updates() == {}


def test_no_season_updates_for_stale_unchanged_show(env):
    env.show.last_update_indexer = 1
    env.api.get_last_updated_series.return_value = []
    env.api.get_last_updated_seasons.return_value = {42: []}
    env.worker.run()
    env.queue.updateShow.assert_not_called()
    env.cache.set_last_indexer_update.assert_not_called()


def test_fallback_checks_episodes_once_per_change(env, monkeypatch):
    """A failed series feed must not restart the episode check at midnight."""
    env.api.get_last_updated_series.side_effect = module.IndexerUnavailable()
    env.show.last_update_indexer = 9936000
    env.api.get_last_updated_seasons.side_effect = lambda shows, from_time, **kw: {42: [2] if from_time < 9999500 else []}
    env.worker.run()
    env.cache.get_last_indexer_update.return_value = 10000000
    monkeypatch.setattr(module.time, 'time', lambda: 10003600)
    env.worker.run()
    env.queue.updateShow.assert_called_once_with(env.show, season=[2], update_cache=env.cache)


def test_other_http_error_is_contained(env):
    env.api.get_last_updated_series.side_effect = HTTPError(response=SimpleNamespace(status_code=500))
    env.worker.run()
    env.queue.updateShow.assert_not_called()
    assert env.worker.amActive is False


def test_timezone_refresh_failure_releases_active_state(env, monkeypatch):
    monkeypatch.setattr(module.network_timezones, 'update_network_dict', Mock(side_effect=RuntimeError('refresh failed')))
    with pytest.raises(RuntimeError, match='refresh failed'):
        env.worker.run()
    assert env.worker.amActive is False
    env.queue.updateShow.assert_not_called()
