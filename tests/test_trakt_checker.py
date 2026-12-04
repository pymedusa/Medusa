# coding=utf-8
"""Offline tests of Trakt scheduling, matching and synchronization."""
import datetime
import sqlite3
import threading
from types import SimpleNamespace

from medusa.indexers.config import INDEXER_TVDBV2
from medusa.schedulers import trakt_checker as module

from mock.mock import Mock

import pytest

from trakt import core


@pytest.mark.parametrize('list_type,refresh,endpoint', [
    ('Collection', '_get_show_collection', 'sync/collection/shows'),
    ('Episode', '_get_episode_watchlist', 'sync/watchlist/episodes'),
])
def test_episode_membership_from_trakt_response(monkeypatch, list_type, refresh, endpoint):
    show = {'title': 'Example', 'ids': {'trakt': 99, 'tvdb': 42}}
    if list_type == 'Collection':
        entry = {'show': show, 'seasons': [{'number': 1, 'episodes': [{'number': 2}]}]}
    else:
        entry = {'show': show, 'episode': {'season': 1, 'number': 2, 'ids': {'tvdb': 1234}}}
    request = Mock(return_value=[entry])
    monkeypatch.setattr(core.CORE, '_bootstrap', lambda: None)
    monkeypatch.setattr(core.CORE, '_handle_request', request)
    checker = module.TraktChecker()
    assert getattr(checker, refresh)()
    assert checker._check_list(indexer=INDEXER_TVDBV2, indexer_id=42, season=1, episode=2, list_type=list_type)
    assert not checker._check_list(indexer=INDEXER_TVDBV2, indexer_id=42, season=1, episode=3, list_type=list_type)
    request.assert_called_once_with('get', core.BASE_URL + endpoint)


@pytest.fixture
def env(monkeypatch):
    for key in ('USE_TRAKT', 'TRAKT_SYNC', 'TRAKT_SYNC_REMOVE', 'TRAKT_SYNC_WATCHLIST',
                'TRAKT_SYNC_TO_WATCHLIST', 'TRAKT_REMOVE_WATCHLIST', 'TRAKT_REMOVE_SHOW_FROM_APPLICATION'):
        monkeypatch.setattr(module.app, key, True)
    monkeypatch.setattr(module.app, 'ROOT_DIRS', ['0', '/shows'])
    monkeypatch.setattr(module.app, 'TRAKT_DEFAULT_INDEXER', 1)
    monkeypatch.setattr(module.app, 'TRAKT_METHOD_ADD', 0)
    monkeypatch.setattr(module.app, 'QUALITY_DEFAULT', 0)
    monkeypatch.setattr(module.app, 'SEASON_FOLDERS_DEFAULT', 1)
    monkeypatch.setattr(module.app, 'TRAKT_START_PAUSED', False)
    monkeypatch.setattr(module, 'indexerConfig', {1: {'id': 1, 'identifier': 'TVDB'}})
    monkeypatch.setattr(module, 'get_trakt_indexer', lambda indexer: 'tvdb' if indexer == 1 else None)
    sync = Mock(spec=module.sync)
    sync.get_collection.return_value = []
    sync.get_watchlist.return_value = []
    monkeypatch.setattr(module, 'sync', sync)
    monkeypatch.setattr(module, 'get_trakt_user', Mock(return_value=SimpleNamespace(watchlist_shows=[])))
    monkeypatch.setattr(module.tv, 'TVShow', Mock())
    monkeypatch.setattr(module.time, 'sleep', Mock())
    monkeypatch.setattr(module.ui.notifications, 'error', Mock())
    db = Mock()
    db.select.return_value = []
    monkeypatch.setattr(module.db, 'DBConnection', Mock(return_value=db))
    episode = SimpleNamespace(season=1, episode=2, status=module.SKIPPED,
                              airdate=datetime.date(2020, 1, 1), lock=threading.Lock(), save_to_db=Mock())
    show = SimpleNamespace(indexer=1, indexerid=42, series_id=42, name='Example', start_year=2020,
                           imdb_id='tt1234567', externals={'tvdb_id': 42, 'trakt_id': 99}, paused=False,
                           status='Ended', get_episode=Mock(return_value=episode))
    monkeypatch.setattr(module.app, 'showList', [show])
    find = Mock(return_value=show)
    monkeypatch.setattr(module.Show, 'find_by_id', find)
    monkeypatch.setattr(module, 'show_in_library', Mock(return_value=None))
    queue = Mock()
    monkeypatch.setattr(module.app, 'show_queue_scheduler', SimpleNamespace(action=queue))
    monkeypatch.setattr(module.app, 'search_queue_scheduler', SimpleNamespace(action=Mock()))
    return SimpleNamespace(checker=module.TraktChecker(), sync=sync, db=db, show=show, episode=episode,
                           queue=queue, find=find)


def test_find_show_by_tvdb_from_collection_response(monkeypatch):
    collection = [{'show': {'title': 'Example', 'ids': {'trakt': 99, 'tvdb': 42}}}]
    monkeypatch.setattr(core.CORE, '_bootstrap', lambda: None)
    monkeypatch.setattr(core.CORE, '_handle_request', Mock(return_value=collection))
    matches = module.TraktChecker().find_show(42, INDEXER_TVDBV2)
    assert [show.title for show in matches] == ['Example']


@pytest.mark.parametrize('status,valid_date,present,wanted', [
    (module.SKIPPED, True, True, True), (module.DOWNLOADED, True, True, False),
    (module.SKIPPED, False, True, False), (module.SKIPPED, True, False, False),
])
def test_wanted_only_for_skipped_dated_episodes(env, monkeypatch, status, valid_date, present, wanted):
    env.episode.status = status
    if not valid_date:
        env.episode.airdate = datetime.date.fromordinal(1)
    if not present:
        env.show.get_episode.return_value = None
    factory = Mock()
    monkeypatch.setattr(module, 'BacklogQueueItem', factory)
    module.set_episode_to_wanted(env.show, 1, 2)
    assert env.episode.save_to_db.called is wanted
    if wanted:
        assert env.episode.status == module.WANTED
        factory.assert_called_once_with(env.show, [env.episode])
        module.app.search_queue_scheduler.action.add_item.assert_called_once_with(factory.return_value)
    else:
        factory.assert_not_called()


@pytest.mark.parametrize('enabled,error', [(False, False), (True, False), (True, True)])
def test_run_syncs_when_enabled_and_contains_errors(env, monkeypatch, enabled, error):
    monkeypatch.setattr(module.app, 'TRAKT_SYNC_WATCHLIST', enabled)
    watch = Mock(side_effect=module.RequestException('offline') if error else None)
    library = Mock()
    monkeypatch.setattr(env.checker, 'sync_watchlist', watch)
    monkeypatch.setattr(env.checker, 'sync_library', library)
    env.checker.run()
    assert watch.called is enabled
    assert library.called is (not error)
    assert env.checker.amActive is False


def test_missing_root_directory_only_skips_watchlist(env, monkeypatch):
    monkeypatch.setattr(module.app, 'ROOT_DIRS', [])
    watch = Mock()
    monkeypatch.setattr(env.checker, 'sync_watchlist', watch)
    library = Mock()
    monkeypatch.setattr(env.checker, 'sync_library', library)
    env.checker.run()
    library.assert_called_once_with()
    watch.assert_not_called()
    module.ui.notifications.error.assert_called_once()
    assert env.checker.amActive is False


@pytest.mark.parametrize('result,expected', [
    ([], False), ([SimpleNamespace(ids={'ids': {'tvdb': 42}})], True),
    ([SimpleNamespace(ids={'ids': {'tvdb': 99}})], False),
])
def test_find_show_matches_indexer_id(env, result, expected):
    env.sync.get_collection.return_value = result
    assert bool(env.checker.find_show(42, 1)) is expected


def test_find_show_handles_collection_failure(env):
    env.sync.get_collection.side_effect = module.RequestException('offline')
    assert env.checker.find_show(42, 1) is None


@pytest.mark.parametrize('response,expected', [({'added': 1}, True), ({'existing': 1}, True), ({}, False), (None, False)])
def test_add_show_collection_result(env, response, expected):
    env.sync.add_to_collection.return_value = response
    assert env.checker.add_show_trakt_library(env.show) is expected
    payload = env.sync.add_to_collection.call_args.args[0]
    assert payload['ids']['tvdb'] == 42


@pytest.mark.parametrize('existing,supported,error', [(True, True, False), (False, False, False), (False, True, True)])
def test_add_show_collection_guards(env, existing, supported, error):
    env.sync.get_collection.return_value = [SimpleNamespace(ids={'ids': {'tvdb': 42}})] if existing else []
    env.show.indexer = 1 if supported else 999
    if error:
        env.sync.add_to_collection.side_effect = module.RequestException('offline')
    assert env.checker.add_show_trakt_library(env.show) is None
    assert env.sync.add_to_collection.called is error


@pytest.mark.parametrize('error', [False, True])
def test_remove_show_collection(env, monkeypatch, error):
    monkeypatch.setattr(env.checker, 'find_show', Mock(return_value=True))
    remove = Mock(side_effect=module.RequestException('offline') if error else None)
    monkeypatch.setattr(env.checker, 'remove_episode_trakt_collection', remove)
    if error:
        env.sync.remove_from_collection.side_effect = module.RequestException('offline')
    env.checker.remove_show_trakt_library(env.show)
    remove.assert_called_once_with(filter_show=env.show)
    assert env.sync.remove_from_collection.call_args.args[0]['ids']['tvdb'] == 42


@pytest.mark.parametrize('method,api,refresh', [
    ('add_episode_trakt_collection', 'add_to_collection', 'get_collection'),
    ('remove_episode_trakt_collection', 'remove_from_collection', 'get_collection'),
    ('add_episode_watchlist', 'add_to_watchlist', 'get_watchlist'),
    ('remove_episode_watchlist', 'remove_from_watchlist', 'get_watchlist'),
])
@pytest.mark.parametrize('mode', ['disabled', 'empty', 'success', 'error'])
def test_episode_sync_batches_supported_shows(env, monkeypatch, method, api, refresh, mode):
    if mode == 'disabled':
        monkeypatch.setattr(module.app, 'USE_TRAKT', False)
    elif mode != 'empty':
        env.db.select.return_value = [
            {'indexer': 1, 'indexer_id': 42, 'season': 1, 'episode': 2},
            {'indexer': 1, 'indexer_id': 42, 'season': 1, 'episode': 3},
            {'indexer': 999, 'indexer_id': 99, 'season': 1, 'episode': 1},
        ]
    # The real membership logic must select only absent episodes for additions,
    # and only present episodes for removals.
    env.checker.collection_list = [collected_show(2)]
    env.checker.episode_watchlist = [watch_episode()]
    env.show.get_episode.side_effect = lambda season, episode: SimpleNamespace(season=season, episode=episode)
    if mode == 'error':
        getattr(env.sync, api).side_effect = module.RequestException('offline')
    kwargs = {'filter_show': env.show} if method == 'remove_episode_trakt_collection' else {}
    getattr(env.checker, method)(**kwargs)
    if mode in ('disabled', 'empty'):
        getattr(env.sync, api).assert_not_called()
    else:
        getattr(env.sync, api).assert_called_once()
        if method == 'remove_episode_watchlist':
            env.sync.remove_from_collection.assert_not_called()
        payload = getattr(env.sync, api).call_args.args[0]
        assert payload['shows'][0]['ids']['tvdb'] == 42
        expected_episode = 3 if method.startswith('add_') else 2
        assert payload['shows'][0]['seasons'] == [{'number': 1, 'episodes': [{'number': expected_episode}]}]
        assert getattr(env.sync, refresh).called is (mode == 'success')
        if kwargs:
            assert env.db.select.call_args.args[1][-2:] == [42, 1]


@pytest.mark.parametrize('enabled,available,remove', [(False, True, True), (True, False, True), (True, True, False), (True, True, True)])
def test_library_sync_orchestration(env, monkeypatch, enabled, available, remove):
    monkeypatch.setattr(module.app, 'TRAKT_SYNC', enabled)
    monkeypatch.setattr(module.app, 'TRAKT_SYNC_REMOVE', remove)
    monkeypatch.setattr(env.checker, '_get_show_collection', Mock(return_value=available))
    add, delete = Mock(), Mock()
    monkeypatch.setattr(env.checker, 'add_episode_trakt_collection', add)
    monkeypatch.setattr(env.checker, 'remove_episode_trakt_collection', delete)
    env.checker.sync_library()
    assert add.called is (enabled and available)
    assert delete.called is (enabled and available and remove)


@pytest.mark.parametrize('enabled,available,to_watchlist', [(False, True, True), (True, False, False), (True, True, True)])
def test_watchlist_sync_orchestration(env, monkeypatch, enabled, available, to_watchlist):
    monkeypatch.setattr(module.app, 'USE_TRAKT', enabled)
    monkeypatch.setattr(module.app, 'TRAKT_SYNC_TO_WATCHLIST', to_watchlist)
    methods = {}
    for name in ('remove_from_library', '_get_show_watchlist', 'sync_trakt_shows', 'add_show_watchlist',
                 '_get_episode_watchlist', 'remove_episode_watchlist', 'sync_trakt_episodes', 'add_episode_watchlist'):
        methods[name] = Mock(return_value=available)
        monkeypatch.setattr(env.checker, name, methods[name])
    env.checker.sync_watchlist()
    assert methods['sync_trakt_shows'].called is (enabled and available)
    assert methods['sync_trakt_episodes'].called is (enabled and available)
    assert methods['add_show_watchlist'].called is (enabled and to_watchlist)
    assert methods['add_episode_watchlist'].called is (enabled and available)


@pytest.mark.parametrize('mode', ['disabled', 'empty', 'existing', 'add', 'error'])
def test_show_watchlist_addition(env, monkeypatch, mode):
    if mode == 'disabled':
        monkeypatch.setattr(module.app, 'USE_TRAKT', False)
    if mode == 'empty':
        monkeypatch.setattr(module.app, 'showList', [])
    if mode == 'existing':
        env.checker.show_watchlist = [SimpleNamespace(tvdb=42)]
    if mode == 'error':
        env.sync.add_to_watchlist.side_effect = module.RequestException('offline')
    env.checker.add_show_watchlist()
    assert env.sync.add_to_watchlist.called is (mode in ('add', 'error'))
    if mode == 'add':
        assert env.sync.add_to_watchlist.call_args.args[0]['shows'][0]['ids']['tvdb'] == 42


@pytest.mark.parametrize('status,ids,progress,remove', [
    ('Continuing', True, {'aired': 2, 'completed': 2}, False),
    ('Ended', False, {}, False), ('Ended', True, {'aired': 2, 'completed': 1}, False),
    ('Ended', True, {'aired': 2, 'completed': 2}, True), ('Ended', True, {}, False),
])
def test_remove_only_completed_ended_shows(env, status, ids, progress, remove):
    env.show.status = status
    if not ids:
        env.show.externals = {}
        env.show.imdb_id = None
    module.tv.TVShow.return_value = SimpleNamespace(progress=progress)
    env.checker.remove_from_library()
    assert env.queue.removeShow.called is remove
    if remove:
        env.queue.removeShow.assert_called_once_with(env.show, full=True)


def test_remove_library_handles_remote_failure(env):
    module.tv.TVShow.side_effect = module.RequestException('offline')
    env.checker.remove_from_library()
    env.queue.removeShow.assert_not_called()


@pytest.mark.parametrize('method,api,attribute', [
    ('_get_episode_watchlist', 'get_watchlist', 'episode_watchlist'),
    ('_get_show_collection', 'get_collection', 'collection_list'),
])
@pytest.mark.parametrize('error', [False, True])
def test_remote_list_refresh(env, method, api, attribute, error):
    getattr(env.sync, api).return_value = ['entry']
    if error:
        getattr(env.sync, api).side_effect = module.RequestException('offline')
    assert getattr(env.checker, method)() is (not error)
    assert getattr(env.checker, attribute) == ([] if error else ['entry'])


@pytest.mark.parametrize('season,episode,expected', [(1, 2, True), (1, 3, False), (2, 2, False)])
def test_collection_episode_matching(env, season, episode, expected):
    env.checker.collection_list = [SimpleNamespace(tvdb=99), collected_show(2)]
    assert bool(env.checker._check_list(indexer=1, indexer_id=42, season=season, episode=episode, list_type='Collection')) is expected


def test_collection_without_seasons(env):
    env.checker.collection_list = [collected_show()]
    assert env.checker._check_list(indexer=1, indexer_id=42, list_type='Collection') is False


def watch_episode(season=1, episode=2):
    return module.tv.TVEpisode('Example', season, episode, show_ids={'tvdb': 42}, ids={'tvdb': 1234})


def collected_show(*episodes):
    return SimpleNamespace(tvdb=42, collected_seasons=[
        {'number': 1, 'episodes': [{'number': number} for number in episodes]}
    ])


@pytest.mark.parametrize('episode,expected', [(2, True), (3, False)])
def test_watchlist_episode_matching(env, episode, expected):
    env.checker.episode_watchlist = [watch_episode()]
    assert env.checker._check_list(indexer=1, indexer_id=42, season=1, episode=episode) is expected


@pytest.mark.parametrize('present,paused,season', [(True, False, 1), (True, True, 1), (True, False, 0), (False, False, 1)])
def test_sync_watchlisted_episodes(env, monkeypatch, present, paused, season):
    env.show.paused = paused
    env.checker.episode_watchlist = [watch_episode(season), watch_episode(season, 3)]
    env.find.return_value = env.show if present else None
    wanted, add = Mock(), Mock()
    monkeypatch.setattr(module, 'set_episode_to_wanted', wanted)
    monkeypatch.setattr(env.checker, 'add_show', add)
    env.checker.sync_trakt_episodes()
    assert wanted.call_count == (2 if present and not paused and season else 0)
    if not present:
        add.assert_called_once_with(1, 42, 'Example', module.SKIPPED)
    else:
        add.assert_not_called()


@pytest.mark.parametrize('mode,status', [(0, module.SKIPPED), (1, module.SKIPPED), (2, module.WANTED)])
def test_sync_watchlisted_shows(env, monkeypatch, mode, status):
    monkeypatch.setattr(module.app, 'TRAKT_METHOD_ADD', mode)
    env.checker.show_watchlist = [SimpleNamespace(year=2020, title='Example', ids={'ids': {'tvdb': 42, 'slug': 'example-2020'}})]
    env.find.return_value = None
    add = Mock()
    monkeypatch.setattr(env.checker, 'add_show', add)
    env.checker.sync_trakt_shows()
    add.assert_called_once_with(1, 42, 'Example (2020)', status)
    assert env.checker.todo_wanted == ([(1, 42, 1, 1)] if mode == 1 else [])


def test_sync_existing_and_unmapped_shows(env, monkeypatch):
    entry = SimpleNamespace(year=None, title='Example', ids={'ids': {'tvdb': 42, 'slug': 'example'}})
    env.checker.show_watchlist = [entry]
    add = Mock()
    monkeypatch.setattr(env.checker, 'add_show', add)
    module.show_in_library.return_value = env.show
    env.checker.sync_trakt_shows()
    add.assert_not_called()
    module.show_in_library.return_value = None
    env.find.return_value = None
    entry.ids['ids'].pop('tvdb')
    env.checker.sync_trakt_shows()
    add.assert_not_called()


@pytest.mark.parametrize('mode', ['existing', 'no_root', 'added', 'timeout'])
def test_add_show_uses_defaults_and_bounded_wait(env, monkeypatch, mode):
    if mode == 'existing':
        env.find.return_value = env.show
    elif mode == 'added':
        env.find.side_effect = [None, None, env.show]
    else:
        env.find.return_value = None
    if mode == 'no_root':
        monkeypatch.setattr(module.app, 'ROOT_DIRS', [])
    env.checker.add_show(1, 42, 'Example', module.SKIPPED)
    if mode in ('added', 'timeout'):
        env.queue.addShow.assert_called_once_with(
            1, 42, None, default_status=module.SKIPPED,
            quality={'allowed': [], 'preferred': []}, season_folders=1,
            paused=False, default_status_after=module.SKIPPED, root_dir='/shows')
        assert module.time.sleep.call_count == (1 if mode == 'added' else 3)
    else:
        env.queue.addShow.assert_not_called()


def test_pending_wanted_episodes_are_consumed_for_matching_show(env, monkeypatch):
    env.checker.todo_wanted = [(1, 42, 1, 2), (1, 99, 1, 3)]
    wanted = Mock()
    monkeypatch.setattr(module, 'set_episode_to_wanted', wanted)
    env.checker.manage_new_show(env.show)
    wanted.assert_called_once_with(env.show, 1, 2)
    assert env.checker.todo_wanted == [(1, 99, 1, 3)]


def test_bulk_payload_groups_shows_and_seasons(env):
    result = env.checker.trakt_bulk_data_generate([
        (42, 1, 'Example', 2020, 1, 1), (42, 1, 'Example', 2020, 1, 2),
        (42, 1, 'Example', 2020, 2, 1), (99, 1, 'Other', 2021, 1, 1),
    ])
    assert result == {'shows': [
        {'title': 'Example', 'year': 2020, 'ids': {'tvdb': 42}, 'seasons': [
            {'number': 1, 'episodes': [{'number': 1}, {'number': 2}]}, {'number': 2, 'episodes': [{'number': 1}]}]},
        {'title': 'Other', 'year': 2021, 'ids': {'tvdb': 99}, 'seasons': [{'number': 1, 'episodes': [{'number': 1}]}]},
    ]}
    assert env.checker.trakt_bulk_data_generate([]) == {'shows': []}


@pytest.mark.parametrize('present,supported', [(False, True), (True, False)])
def test_remove_collection_requires_existing_supported_show(env, monkeypatch, present, supported):
    monkeypatch.setattr(env.checker, 'find_show', Mock(return_value=present))
    if not supported:
        env.show.indexer = 999
    env.checker.remove_show_trakt_library(env.show)
    env.sync.remove_from_collection.assert_not_called()


@pytest.mark.parametrize('enabled', [False, True])
def test_library_removal_disabled_or_empty(env, monkeypatch, enabled):
    monkeypatch.setattr(module.app, 'TRAKT_REMOVE_SHOW_FROM_APPLICATION', enabled)
    monkeypatch.setattr(module.app, 'showList', [])
    env.checker.remove_from_library()
    module.tv.TVShow.assert_not_called()
    env.queue.removeShow.assert_not_called()


def test_empty_watchlists_do_not_add_shows(env, monkeypatch):
    add = Mock()
    monkeypatch.setattr(env.checker, 'add_show', add)
    env.checker.sync_trakt_shows()
    env.checker.sync_trakt_episodes()
    add.assert_not_called()


def test_new_show_pilot_is_marked_wanted(env, monkeypatch):
    monkeypatch.setattr(module.app, 'TRAKT_METHOD_ADD', 1)
    env.checker.show_watchlist = [SimpleNamespace(year=None, title='Example', ids={'ids': {'tvdb': 42}})]
    env.find.side_effect = [None, None, env.show]
    add, wanted = Mock(), Mock()
    monkeypatch.setattr(env.checker, 'add_show', add)
    monkeypatch.setattr(module, 'set_episode_to_wanted', wanted)
    env.checker.sync_trakt_shows()
    wanted.assert_called_once_with(env.show, 1, 1)
    assert env.checker.todo_wanted == []


def test_episode_sync_skips_unsupported_indexers(env, monkeypatch):
    monkeypatch.setattr(module, 'indexerConfig', {999: {'id': 999}, 1: {'id': 1}})
    env.checker.episode_watchlist = [watch_episode()]
    wanted = Mock()
    monkeypatch.setattr(module, 'set_episode_to_wanted', wanted)
    env.checker.sync_trakt_episodes()
    env.find.assert_called_once_with(module.app.showList, 1, 42)
    wanted.assert_called_once_with(env.show, 1, 2)


def test_collection_cleanup_without_show_filter(env):
    env.checker.remove_episode_trakt_collection()
    query, parameters = env.db.select.call_args.args
    assert parameters == [module.DOWNLOADED, module.ARCHIVED]
    assert 'AND s.indexer_id = ?' not in query
    env.sync.remove_from_collection.assert_not_called()


@pytest.mark.parametrize('method', ['sync_watchlist', 'sync_library'])
def test_unexpected_sync_failure_releases_active_state(env, monkeypatch, method):
    monkeypatch.setattr(env.checker, 'sync_watchlist', Mock())
    monkeypatch.setattr(env.checker, 'sync_library', Mock())
    getattr(env.checker, method).side_effect = RuntimeError('sync failed')
    with pytest.raises(RuntimeError, match='sync failed'):
        env.checker.run()
    assert env.checker.amActive is False


def test_watchlist_removal_does_not_depend_on_collection_membership(env):
    env.db.select.return_value = [{'indexer': 1, 'indexer_id': 42, 'season': 1, 'episode': 2}]
    env.checker.episode_watchlist = [watch_episode()]
    env.checker.collection_list = []
    env.checker.remove_episode_watchlist()
    env.sync.remove_from_watchlist.assert_called_once()
    assert env.sync.remove_from_watchlist.call_args.args[0]['shows'][0]['seasons'] == [
        {'number': 1, 'episodes': [{'number': 2}]}]
    env.sync.remove_from_collection.assert_not_called()


def test_watchlist_removal_respects_setting(env, monkeypatch):
    monkeypatch.setattr(module.app, 'TRAKT_REMOVE_WATCHLIST', False)
    env.checker.remove_episode_watchlist()
    env.db.select.assert_not_called()
    env.sync.remove_from_watchlist.assert_not_called()


@pytest.mark.parametrize('method,api', [
    ('add_episode_trakt_collection', 'add_to_collection'), ('remove_episode_trakt_collection', 'remove_from_collection'),
    ('add_episode_watchlist', 'add_to_watchlist'), ('remove_episode_watchlist', 'remove_from_watchlist'),
])
def test_already_in_sync_does_not_write_to_trakt(env, method, api):
    env.db.select.return_value = [{'indexer': 1, 'indexer_id': 42, 'season': 1, 'episode': 2}]
    if method.startswith('add_'):
        env.checker.collection_list = [collected_show(2)]
        env.checker.episode_watchlist = [watch_episode()]
    getattr(env.checker, method)()
    getattr(env.sync, api).assert_not_called()
    env.show.get_episode.assert_not_called()


@pytest.mark.parametrize('method,expected', [
    ('add_episode_trakt_collection', [2, 4]), ('remove_episode_trakt_collection', [3]),
    ('add_episode_watchlist', [5, 6]), ('remove_episode_watchlist', [2, 3, 4]),
])
def test_episode_sync_sql_filters_status_location_and_paused_shows(env, method, expected):
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, startyear INTEGER, show_name TEXT, paused INTEGER)')
        connection.execute('CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER, status INTEGER, location TEXT)')
        connection.executemany('INSERT INTO tv_shows VALUES (?, ?, ?, ?, ?)', [(1, 42, 2020, 'Example', 0), (1, 99, 2020, 'Paused', 1)])
        connection.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?, ?)', [
            (1, 42, 1, 2, module.DOWNLOADED, '/shows/episode2.mkv'),
            (1, 42, 1, 3, module.DOWNLOADED, ''),
            (1, 42, 1, 4, module.ARCHIVED, '/shows/episode4.mkv'),
            (1, 42, 1, 5, module.WANTED, ''), (1, 42, 1, 6, module.SNATCHED, ''),
            (1, 42, 1, 7, module.SKIPPED, ''), (1, 99, 1, 8, module.WANTED, ''),
        ])
        env.db.select.side_effect = lambda sql, params: list(connection.execute(sql, params))
        # Keep the real list matching; only the external payload sink is mocked.
        if method.startswith('remove_'):
            env.checker.collection_list = [collected_show(2, 3, 4)]
            env.checker.episode_watchlist = [watch_episode(episode=n) for n in (2, 3, 4)]
        env.show.get_episode.side_effect = lambda season, episode: SimpleNamespace(season=season, episode=episode)
        getattr(env.checker, method)()
        api = {'add_episode_trakt_collection': 'add_to_collection', 'remove_episode_trakt_collection': 'remove_from_collection',
               'add_episode_watchlist': 'add_to_watchlist', 'remove_episode_watchlist': 'remove_from_watchlist'}[method]
        payload = getattr(env.sync, api).call_args.args[0]
        assert payload['shows'][0]['seasons'] == [{'number': 1, 'episodes': [{'number': n} for n in expected]}]
    finally:
        connection.close()
