# coding=utf-8
"""Test nightly file rescans independently of metadata updates."""
from __future__ import unicode_literals

import time
from datetime import datetime, timedelta, timezone

from medusa import app
from medusa.helper.exceptions import CantUpdateShowException
from medusa.indexers.config import INDEXER_IMDB
from medusa.indexers.exceptions import IndexerShowUpdatesNotSupported, IndexerUnavailable
from medusa.indexers.imdb import api as imdb_api
from medusa.indexers.tmdb import api as tmdb_api
from medusa.queues import show_queue
from medusa.queues.generic_queue import QueuePriorities
from medusa.queues.show_queue import QueueItemRefresh, ShowQueue, ShowQueueActions
from medusa.schedulers import show_updater

from mock.mock import Mock

import pytest

from requests import Session


@pytest.fixture
def nightly_updater(monkeypatch):
    """Run the real updater and show queue with isolated indexer services."""
    updater = show_updater.ShowUpdater.__new__(show_updater.ShowUpdater)
    updater.amActive = False
    updater.update_cache = Mock()
    updater.update_cache.get_pending_updates.return_value = {}
    updater.update_cache.get_last_indexer_update.return_value = int(time.time()) - 86400
    indexer = Mock()
    indexer.get_last_updated_series.return_value = []
    provider = Mock()
    provider.name = 'Test Indexer'
    provider.api_params = {}
    provider.indexer.return_value = indexer
    monkeypatch.setattr(show_updater, 'indexerApi', Mock(return_value=provider))
    monkeypatch.setattr(show_updater.network_timezones, 'update_network_dict', Mock())
    monkeypatch.setattr(show_updater, 'refresh_exceptions_cache', Mock())
    monkeypatch.setattr(show_updater.ui.ProgressIndicators, 'setIndicator', Mock())
    monkeypatch.setattr(show_updater.ui, 'QueueProgressIndicator', Mock())
    monkeypatch.setattr(show_updater, 'logger', Mock())
    queue = ShowQueue()
    monkeypatch.setattr(app, 'show_queue_scheduler', Mock(action=queue))
    monkeypatch.setattr(app, 'showList', [])
    return updater, indexer, provider, queue


def make_show(identifier, paused=False, ended=False):
    """Provide a show that has recently been checked for metadata changes."""
    show = Mock()
    show.name = 'Example {0}'.format(identifier)
    show.indexer = 1
    show.indexerid = show.series_id = identifier
    show.paused = paused
    show.status = 'Ended' if ended else 'Continuing'
    show.last_update_indexer = int(time.time())
    show.to_json.return_value = {'id': {'slug': 'tvdb{0}'.format(identifier)}}
    return show


def test_rescans_paused_ended_and_unchanged_shows(nightly_updater):
    """Paused, ended, and unchanged shows only need local file checks."""
    updater, indexer, _, queue = nightly_updater
    app.showList = [make_show(1, paused=True), make_show(2, ended=True), make_show(3)]

    updater.run()

    expected = [show for show in app.showList if show_updater.local_file_check_due(show, time.time())]
    assert [item.show for item in queue.queue] == expected
    assert all(item.action_id == ShowQueueActions.REFRESH and not item.force for item in queue.queue)
    assert all(item.local_only and item.priority == QueuePriorities.LOW for item in queue.queue)
    indexer.get_last_updated_seasons.assert_not_called()
    assert updater.amActive is False


def test_indexer_failure_still_schedules_file_rescans(nightly_updater):
    """An unavailable indexer does not stop local rescan scheduling."""
    updater, _, provider, queue = nightly_updater
    app.showList = [make_show(1), make_show(2)]
    provider.indexer.side_effect = IndexerUnavailable('offline')

    updater.run()

    assert [item.show for item in queue.queue] == app.showList
    assert all(item.action_id == ShowQueueActions.REFRESH for item in queue.queue)


def test_second_run_only_retries_incomplete_file_checks(nightly_updater, monkeypatch):
    """Changing the update hour after the queue drains must not rescan the same shows."""
    updater, _, _, queue = nightly_updater
    now = datetime(2026, 12, 11, 11)
    monkeypatch.setattr(show_updater.time, 'time', lambda: now.timestamp())
    active = make_show(1)
    inactive = make_show(4589, paused=True, ended=True)
    inactive.indexer = 4
    retry = make_show(2)
    retry.reconcile_local_files.side_effect = [False, True]
    app.showList = [active, inactive, retry]
    monkeypatch.setattr(show_queue.ws, 'Message', Mock())
    monkeypatch.setattr(show_queue.QueueItemRefresh, 'finish', Mock())

    updater.run()
    assert [item.show for item in queue.queue] == app.showList
    while queue.queue:
        queue.queue.pop(0).run()

    now += timedelta(hours=1)
    updater.run()
    assert [item.show for item in queue.queue] == [retry]
    queue.queue.pop().run()
    updater.run()
    assert not queue.queue

    now += timedelta(days=1)
    updater.run()
    assert [item.show for item in queue.queue] == [active, retry]
    queue.queue.clear()
    now += timedelta(days=6)
    updater.run()
    assert [item.show for item in queue.queue] == app.showList


def test_full_rescan_also_covers_todays_automatic_check(nightly_updater, monkeypatch):
    """A later manual refresh remains available after the automatic check is satisfied."""
    updater, _, _, queue = nightly_updater
    now = datetime(2026, 12, 11, 11)
    monkeypatch.setattr(show_updater.time, 'time', lambda: now.timestamp())
    monkeypatch.setattr(show_queue.ws, 'Message', Mock())
    monkeypatch.setattr(show_queue.scene_numbering, 'xem_refresh', Mock())
    monkeypatch.setattr(show_queue.QueueItemRefresh, 'finish', Mock())
    show = make_show(1)
    app.showList = [show]
    QueueItemRefresh(show, force=True).run()

    updater.run()
    assert not queue.queue
    manual = queue.refreshShow(show, force=True)
    assert queue.queue == [manual]
    assert manual.force and not manual.local_only


def test_does_not_duplicate_queued_or_running_rescans(nightly_updater):
    """Reuse a rescan that is already scheduled or in progress."""
    updater, _, _, queue = nightly_updater
    app.showList = [make_show(1), make_show(2)]
    queued = queue.refreshShow(app.showList[0])
    queue.current_item = QueueItemRefresh(app.showList[1])

    updater.run()

    assert queue.queue == [queued]


@pytest.mark.parametrize('running', [False, True])
def test_season_update_blocks_duplicate_work_only_for_its_show(running):
    queue = ShowQueue()
    show = make_show(42)
    other = make_show(42)
    other.indexer = 4
    update = queue.updateShow(show, season=[2])
    if running:
        queue.current_item = queue.queue.pop()

    with pytest.raises(CantUpdateShowException):
        queue.updateShow(show, season=[2])
    assert queue.refreshShow(show, local_only=True) is None
    accepted = queue.updateShow(other)
    assert queue.queue == ([accepted] if running else [update, accepted])


def test_file_checks_distinguish_same_id_on_different_indexers(nightly_updater):
    updater, _, _, queue = nightly_updater
    first, second = make_show(42), make_show(42)
    second.indexer = 4
    app.showList = [first, second]

    updater.run()

    assert [item.show for item in queue.queue] == [first, second]
    assert all(item.local_only for item in queue.queue)


def test_rejected_season_update_does_not_force_a_rescan(nightly_updater):
    updater, indexer, _, queue = nightly_updater
    show = make_show(42)
    app.showList = [show]
    indexer.get_last_updated_series.return_value = [42]
    indexer.get_last_updated_seasons.return_value = {42: [1]}
    pending = queue.updateShow(show)

    updater.run()

    assert queue.queue == [pending]
    updater.update_cache.set_last_indexer_update.assert_not_called()


def test_tmdb_repeated_changes_do_not_trigger_full_updates(nightly_updater, monkeypatch, requests_mock):
    """TMDB's daily ID list can include edits already handled on an earlier run."""
    updater, _, provider, queue = nightly_updater
    show = make_show(2710)
    show.indexer = 4
    app.showList = [show]
    now = datetime(2026, 12, 11, 10, tzinfo=timezone.utc)
    show.last_update_indexer = int(now.replace(hour=0).timestamp())
    monkeypatch.setattr(show_updater.time, 'time', lambda: now.timestamp())
    monkeypatch.setattr(tmdb_api, 'TMDB_API_KEY', 'test')
    monkeypatch.setattr(tmdb_api.tmdb, 'API_KEY', 'test')
    monkeypatch.setattr(tmdb_api.tmdb, 'REQUESTS_SESSION', None)
    base = 'https://api.themoviedb.org/3'
    requests_mock.get(base + '/configuration', json={'images': {}})
    requests_mock.get(base + '/tv/changes', json={'page': 1, 'total_pages': 1, 'results': [{'id': 2710}]})
    image = {'key': 'images', 'items': [{'action': 'added', 'time': '2026-12-11 00:45:42 UTC'}]}
    season = {'key': 'season', 'items': [{'time': '2026-12-11 11:15:00 UTC', 'value': {'season_number': 18}}]}
    details = requests_mock.get(base + '/tv/2710/changes', [
        {'json': {'changes': [image]}}, {'json': {'changes': [image]}},
        {'json': {'changes': [image, season]}}, {'json': {'changes': [image, season]}},
    ])
    provider.indexer.return_value = tmdb_api.Tmdb(session=Session())
    updater.update_cache.get_last_indexer_update.return_value = int((now - timedelta(days=1)).timestamp())

    def run():
        updater.run()
        actions = [item.action_id for item in queue.queue if not getattr(item, 'local_only', False)]
        queue.queue.clear()
        updater.update_cache.get_last_indexer_update.return_value = int(now.timestamp())
        return actions

    assert run() == [ShowQueueActions.UPDATE]
    now += timedelta(hours=1)
    assert run() == []
    now += timedelta(hours=1)
    assert run() == [ShowQueueActions.SEASON_UPDATE, ShowQueueActions.REFRESH]
    now += timedelta(days=1)
    assert run() == []
    assert details.call_count == 4


@pytest.mark.parametrize('new_episode', [False, True])
def test_imdb_season_is_checked_only_after_a_successful_update(nightly_updater, show_update_cache, monkeypatch, new_episode):
    """A failed job retries and a successful import immediately covers the next check."""
    updater, indexer, _, queue = nightly_updater
    monkeypatch.setattr(show_updater.time, 'time', lambda: 1800000000)
    show = make_show(472954)
    show.indexer = INDEXER_IMDB
    app.showList = [show]
    monkeypatch.setattr(imdb_api.Show, 'find_by_id', Mock(return_value=show))
    monkeypatch.setattr(show_queue.ws, 'Message', Mock())
    monkeypatch.setattr(show_queue.QueueItemSeasonUpdate, 'finish', Mock())
    indexer.get_last_updated_series.side_effect = IndexerShowUpdatesNotSupported()
    imdb = imdb_api.Imdb(session=Session())
    indexer.get_last_updated_seasons.side_effect = imdb.get_last_updated_seasons
    imdb.imdb_api = Mock()
    episodes = [{'season': 1, 'episode': 1}]
    if new_episode:
        episodes.append({'season': 1, 'episode': 2})
    imdb.imdb_api.get_title_episodes.return_value = {'seasons': [{'season': 1, 'episodes': episodes}]}
    show.get_all_episodes.return_value = [Mock(season=1, episode=1, airdate=datetime(2026, 12, 1).date())]
    show.load_episodes_from_db.return_value = {}
    show.load_episodes_from_indexer.side_effect = [IndexerUnavailable(), {1: {ep['episode']: True for ep in episodes}}]
    updater.update_cache = show_update_cache

    updater.run()
    assert show_update_cache.get_last_update_season(INDEXER_IMDB, 472954, 1) == 0
    queue.queue.pop(0).run()
    assert show_update_cache.get_last_update_season(INDEXER_IMDB, 472954, 1) == 0
    queue.queue.clear()

    updater.run()
    queue.queue.pop(0).run()
    assert show_update_cache.get_last_update_season(INDEXER_IMDB, 472954, 1) == 1800000000
    queue.queue.clear()
    if new_episode:
        show.get_all_episodes.return_value.append(Mock(season=1, episode=2, airdate=datetime(2026, 12, 2).date()))
    updater.run()
    assert all(item.local_only for item in queue.queue)


def test_imdb_does_not_repeat_an_unchanged_partial_import(show_update_cache, monkeypatch):
    """An incomplete episode can remain unimportable even after the job succeeds."""
    now = 1800000000
    monkeypatch.setattr(show_updater.time, 'time', lambda: now)
    show = make_show(472954)
    show.indexer = INDEXER_IMDB
    show.get_all_episodes.return_value = [Mock(season=1, episode=1, airdate=None)]
    monkeypatch.setattr(imdb_api.Show, 'find_by_id', Mock(return_value=show))
    client = imdb_api.Imdb(session=Session())
    client.imdb_api = Mock()
    episodes = [{'season': 1, 'episode': 1}, {'season': 1, 'episode': 2}]
    client.imdb_api.get_title_episodes.return_value = {'seasons': [{'season': 1, 'episodes': episodes}]}

    def check():
        return client.get_last_updated_seasons([472954], cache=show_update_cache)

    assert check() == {472954: [1]}
    show_update_cache.finish_update(show, {1: {1: True}})
    now += 3600
    assert check() == {472954: []}
    episodes.append({'season': 1, 'episode': 3})
    assert check() == {472954: [1]}
    assert check() == {472954: [1]}  # failed before saving
    show_update_cache.finish_update(show, {1: {1: True}})
    assert check() == {472954: []}
    now += 2 * 86400
    assert check() == {472954: [1]}


def test_full_update_keeps_its_own_rescan(nightly_updater):
    """A full metadata update already schedules a rescan when it finishes."""
    updater, indexer, _, queue = nightly_updater
    app.showList = [make_show(1)]
    indexer.get_last_updated_series.return_value = [1]
    indexer.get_last_updated_seasons.return_value = {1: []}

    updater.run()

    assert [item.action_id for item in queue.queue] == [ShowQueueActions.UPDATE]


def test_season_updates_keep_their_existing_forced_rescan(nightly_updater):
    """Preserve the existing rescan behavior for partial metadata updates."""
    updater, indexer, _, queue = nightly_updater
    app.showList = [make_show(1)]
    indexer.get_last_updated_series.return_value = [1]
    indexer.get_last_updated_seasons.return_value = {1: [2]}

    updater.run()

    assert [item.action_id for item in queue.queue] == [ShowQueueActions.SEASON_UPDATE, ShowQueueActions.REFRESH]
    assert queue.queue[-1].force is True


@pytest.mark.parametrize('paused, ended', [(True, False), (False, True), (True, True)])
def test_paused_and_ended_shows_never_request_nightly_metadata(nightly_updater, paused, ended):
    """A stale metadata timestamp must not reactivate an inactive show."""
    updater, indexer, provider, queue = nightly_updater
    show = make_show(1, paused=paused, ended=ended)
    show.last_update_indexer = 0
    app.showList = [show]
    indexer.get_last_updated_series.return_value = [1]

    updater.run()

    provider.indexer.assert_not_called()
    indexer.get_last_updated_seasons.assert_not_called()
    due_today = show_updater.local_file_check_due(show, time.time())
    assert len(queue.queue) == int(due_today)
    assert all(item.local_only for item in queue.queue)


@pytest.mark.parametrize('running', [False, True])
def test_previous_file_check_pass_finishes_before_another_starts(nightly_updater, running):
    """Finished shows are not requeued while an older automatic pass remains."""
    updater, _, _, queue = nightly_updater
    app.showList = [make_show(1, paused=True), make_show(2, paused=True)]
    pending = QueueItemRefresh(app.showList[1], local_only=True)
    if running:
        queue.current_item = pending
    else:
        queue.add_item(pending)

    updater.run()

    assert queue.queue == ([] if running else [pending])


def test_manual_rescan_upgrades_a_queued_local_file_check():
    """A pending automatic check cannot swallow a requested full refresh."""
    queue = ShowQueue()
    show = make_show(1)
    pending = queue.refreshShow(show, local_only=True)

    manual = queue.refreshShow(show, True)

    assert queue.queue == [pending]
    assert manual is pending
    assert manual.local_only is False
    assert manual.force is True
    assert manual.priority == QueuePriorities.HIGH
    assert manual.to_json['priority'] == QueuePriorities.HIGH
    assert queue.hasPendingFileChecks() is False


def test_manual_rescan_can_follow_a_running_local_file_check():
    """A lightweight scan in progress must not block a manual full refresh."""
    queue = ShowQueue()
    show = make_show(1)
    queue.current_item = QueueItemRefresh(show, local_only=True)

    manual = queue.refreshShow(show)

    assert queue.queue == [manual]
    assert manual.local_only is False
    assert manual.priority == QueuePriorities.HIGH


def test_automatic_check_reuses_a_pending_manual_rescan():
    """Nightly scheduling must not downgrade higher-priority manual work."""
    queue = ShowQueue()
    show = make_show(1)
    manual = queue.refreshShow(show, True)

    result = queue.refreshShow(show, local_only=True)

    assert result is None
    assert queue.queue == [manual]
    assert manual.local_only is False
    assert manual.force is True


@pytest.mark.parametrize('complete', [True, False])
def test_local_file_check_has_no_full_refresh_side_effects(monkeypatch, complete):
    """The automatic path must never invoke metadata, caches, or XEM refreshes."""
    show = make_show(1, paused=True, ended=True)
    show.reconcile_local_files.return_value = complete
    item = QueueItemRefresh(show, local_only=True)
    monkeypatch.setattr(item, 'finish', Mock())
    monkeypatch.setattr('medusa.queues.show_queue.ws.Message', Mock())
    xem_refresh = Mock()
    monkeypatch.setattr('medusa.queues.show_queue.scene_numbering.xem_refresh', xem_refresh)

    item.run()

    assert item.success is complete
    show.reconcile_local_files.assert_called_once_with()
    show.refresh_dir.assert_not_called()
    show.update_metadata.assert_not_called()
    show.write_metadata.assert_not_called()
    show.populate_cache.assert_not_called()
    xem_refresh.assert_not_called()
    item.finish.assert_called_once_with()


def test_manual_full_refresh_retains_metadata_and_xem(monkeypatch):
    """An explicitly forced rescan keeps its existing behavior."""
    show = make_show(1, paused=True, ended=True)
    item = QueueItemRefresh(show, force=True)
    monkeypatch.setattr(item, 'finish', Mock())
    monkeypatch.setattr('medusa.queues.show_queue.ws.Message', Mock())
    xem_refresh = Mock()
    monkeypatch.setattr('medusa.queues.show_queue.scene_numbering.xem_refresh', xem_refresh)

    item.run()

    assert item.success is True
    show.reconcile_local_files.assert_not_called()
    show.refresh_dir.assert_called_once_with()
    show.update_metadata.assert_called_once_with()
    show.write_metadata.assert_called_once_with()
    show.populate_cache.assert_called_once_with()
    xem_refresh.assert_called_once_with(show, force=True)


@pytest.mark.parametrize('running', [False, True])
def test_season_update_keeps_full_rescan_during_an_older_file_check_pass(nightly_updater, running):
    """An earlier automatic check must not replace the season update's full rescan."""
    updater, indexer, _, queue = nightly_updater
    show = make_show(1)
    app.showList = [show]
    indexer.get_last_updated_series.return_value = [1]
    indexer.get_last_updated_seasons.return_value = {1: [2]}
    pending = QueueItemRefresh(show, local_only=True)
    if running:
        queue.current_item = pending
    else:
        queue.add_item(pending)

    updater.run()

    rescans = [item for item in queue.queue if item.action_id == ShowQueueActions.REFRESH]
    assert len(rescans) == 1
    assert rescans[0].local_only is False
    assert rescans[0].force is True
    assert rescans[0].priority == QueuePriorities.HIGH


def test_repeated_manual_requests_reuse_pending_full_rescan():
    """Repeated requests retain a forced full rescan without duplicate work."""
    queue = ShowQueue()
    show = make_show(1)
    pending = queue.refreshShow(show, True)

    manual = queue.refreshShow(show)

    assert queue.queue == [pending]
    assert manual is pending
    assert manual.force is True


def test_weekly_batch_after_downtime_does_not_replay_missed_days(nightly_updater, monkeypatch):
    """Restarting schedules only today's bucket, without replaying missed weekdays."""
    updater, indexer, provider, queue = nightly_updater
    shows = [make_show(identifier, ended=True) for identifier in range(1, 141)]
    app.showList = shows
    monday = datetime(2026, 11, 16, 3)
    clock = Mock(wraps=time)
    monkeypatch.setattr(show_updater, 'time', clock)
    clock.time.return_value = monday.timestamp()

    updater.run()

    monday_shows = {item.show for item in queue.queue}
    expected = {show for show in shows if show_updater.local_file_check_due(show, clock.time())}
    assert monday_shows == expected
    assert 0 < len(monday_shows) < len(shows)

    # Pending work is in memory; a new process starts with a new queue.
    restarted_queue = ShowQueue()
    app.show_queue_scheduler.action = restarted_queue
    clock.time.return_value = (monday + timedelta(days=4)).timestamp()

    updater.run()

    friday_shows = {item.show for item in restarted_queue.queue}
    expected = {show for show in shows if show_updater.local_file_check_due(show, clock.time())}
    assert friday_shows == expected
    assert monday_shows.isdisjoint(friday_shows)
    assert 0 < len(friday_shows) < len(shows)
    provider.indexer.assert_not_called()
    indexer.get_last_updated_seasons.assert_not_called()

    updater.run()

    assert {item.show for item in restarted_queue.queue} == friday_shows
    assert len(restarted_queue.queue) == len(friday_shows)


def test_nightly_weekly_batch_starts_without_daytime_delay(nightly_updater, monkeypatch):
    """The due weekday's jobs can start as soon as the nightly updater queues them."""
    updater, _, _, queue = nightly_updater
    app.showList = [make_show(identifier, ended=True) for identifier in range(1, 141)]
    clock = Mock(wraps=time)
    clock.time.return_value = datetime(2026, 11, 16, 3).timestamp()
    monkeypatch.setattr(show_updater, 'time', clock)

    updater.run()

    batch = list(queue.queue)
    assert batch
    for item in batch:
        monkeypatch.setattr(item, 'start', Mock())

    queue.run()

    assert queue.current_item in batch
    queue.current_item.start.assert_called_once_with()
    assert queue.current_item.local_only is True
    assert queue.current_item.priority == QueuePriorities.LOW


@pytest.mark.parametrize('response', [{}, None, [], {29713007: None}, {29713007: 'invalid'}, {999: [1]}, IndexerUnavailable('offline')])
def test_bad_season_response_does_not_stop_other_shows(nightly_updater, response):
    """Continue metadata updates and file rescans after a missing or failed season lookup."""
    updater, indexer, _, queue = nightly_updater
    missing, healthy = make_show(29713007), make_show(2)
    app.showList = [missing, healthy]
    indexer.get_last_updated_series.return_value = [29713007, 2]
    indexer.get_last_updated_seasons.side_effect = [response, {2: [1]}]

    updater.run()

    updates = [item for item in queue.queue if item.action_id in (ShowQueueActions.UPDATE, ShowQueueActions.SEASON_UPDATE)]
    assert len(updates) == 1
    assert updates[0].show is healthy
    assert updates[0].action_id == ShowQueueActions.SEASON_UPDATE
    assert any(item.show is missing and item.action_id == ShowQueueActions.REFRESH and item.local_only for item in queue.queue)
    assert indexer.get_last_updated_seasons.call_count == 2
    show_updater.logger.warning.assert_called()
    assert updater.amActive is False


def test_missing_season_result_does_not_advance_update_cache(nightly_updater):
    """A failed lookup remains eligible for a later metadata update."""
    updater, indexer, _, queue = nightly_updater
    app.showList = [make_show(29713007)]
    indexer.get_last_updated_series.return_value = [29713007]
    indexer.get_last_updated_seasons.return_value = {}

    updater.run()

    updater.update_cache.set_last_indexer_update.assert_not_called()
    assert len(queue.queue) == 1
    assert queue.queue[0].action_id == ShowQueueActions.REFRESH
    assert queue.queue[0].local_only
    assert updater.amActive is False


def test_unexpected_failure_resets_active_state(nightly_updater, monkeypatch):
    """Reset the active flag even if an unrelated operation aborts a run."""
    updater, _, _, _ = nightly_updater

    def fail():
        assert updater.amActive is True
        raise RuntimeError('timezone update failed')

    monkeypatch.setattr(show_updater.network_timezones, 'update_network_dict', fail)
    with pytest.raises(RuntimeError, match='timezone update failed'):
        updater.run()
    assert updater.amActive is False
