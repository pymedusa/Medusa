# coding=utf-8
"""Download status transitions, postprocessing and seeding decisions."""
from types import SimpleNamespace

from medusa import providers
from medusa.schedulers import download_handler as module

from mock.mock import Mock

import pytest


@pytest.fixture
def env(monkeypatch):
    db = Mock()
    db.select.return_value = []
    monkeypatch.setattr(module.db, 'DBConnection', Mock(return_value=db))
    monkeypatch.setattr(module.ws, 'Message', Mock())
    for key, value in {'USE_TORRENTS': True, 'TORRENT_METHOD': 'test', 'USE_NZBS': True,
                       'NZB_METHOD': 'sabnzbd', 'TORRENT_SEED_ACTION': 'pause', 'TORRENT_SEED_RATIO': 2}.items():
        monkeypatch.setattr(module.app, key, value)
    client = Mock(spec=module.GenericClient, get_status=Mock(), pause_torrent=Mock(),
                  remove_torrent=Mock(), remove_torrent_data=Mock())
    client.name = 'Test client'
    monkeypatch.setattr(module.torrent, 'get_client_class', Mock(return_value=Mock(return_value=client)))
    queue = Mock()
    monkeypatch.setattr(module.app, 'post_processor_queue_scheduler', SimpleNamespace(action=queue))
    row = {'info_hash': 'hash', 'resource': 'release', 'client_status': 0, 'provider': 'Test Provider',
           'part_of_batch': False, 'indexer_id': 1, 'showid': 42, 'season': 1, 'episode': 2}
    return SimpleNamespace(worker=module.DownloadHandler(), db=db, client=client, row=row, queue=queue)


def test_history_filters_and_batch_deduplication(env):
    batch = dict(env.row, info_hash='batch', part_of_batch=True)
    env.db.select.return_value = [env.row, batch, dict(batch, episode=3)]
    rows = list(env.worker._get_history_results_from_db(env.client, exclude_status=[16, 32], include_status=[128]))
    assert rows == [env.row, batch]
    query, params = env.db.select.call_args.args
    assert params == ['torrent', 16, 32, 128]
    assert 'not in (?,?)' in query and 'in (?)' in query and 'client_status < 1024' in query


@pytest.mark.parametrize('state', ['changed', 'unchanged', 'missing', 'offline'])
def test_status_updates(env, state):
    env.db.select.return_value = [env.row]
    status = module.ClientStatus(status_string='Completed')
    env.client.get_status.return_value = status
    if state == 'unchanged':
        env.row['client_status'] = status.status
    elif state == 'missing':
        env.client.get_status.return_value = None
    elif state == 'offline':
        env.client.get_status.side_effect = module.DownloadClientConnectionException()
    env.worker._update_status(env.client)
    if state == 'changed':
        env.db.action.assert_called_once_with(
            'UPDATE history set client_status = ? WHERE info_hash = ? AND resource = ?', [128, 'hash', 'release'])
    else:
        env.db.action.assert_not_called()


@pytest.mark.parametrize('destination,resource,history_resource,failed,expected', [
    ('/downloads', 'release', 'old', False, True), ('', '', 'release', True, True),
    ('', '', '', False, False), ('', 'release', '', False, True),
])
def test_postprocess_requires_a_resource(env, monkeypatch, destination, resource, history_resource, failed, expected):
    env.row['resource'] = history_resource
    env.db.select.return_value = [env.row]
    status = module.ClientStatus(status_string='Failed' if failed else 'Completed')
    status.destination, status.resource = destination, resource
    env.client.get_status.return_value = status
    postprocess = Mock()
    monkeypatch.setattr(env.worker, '_postprocess', postprocess)
    env.worker._check_postprocess(env.client)
    if expected:
        postprocess.assert_called_once_with(destination, 'hash', resource or history_resource, failed=failed, client_type='torrent')
    else:
        postprocess.assert_not_called()


@pytest.mark.parametrize('operation', ['_check_postprocess', '_check_torrent_ratio', '_clean'])
@pytest.mark.parametrize('offline', [False, True])
def test_missing_or_unreachable_downloads(env, monkeypatch, operation, offline):
    env.db.select.return_value = [env.row]
    monkeypatch.setattr(providers, 'get_provider_class', Mock(return_value=SimpleNamespace(ratio=2)))
    env.client.get_status.return_value = None
    if offline:
        env.client.get_status.side_effect = module.DownloadClientConnectionException()
    getattr(env.worker, operation)(env.client)
    if operation == '_clean' and not offline:
        assert env.db.action.call_args.args[1] == [1024, 'hash', 'release']
    else:
        env.db.action.assert_not_called()


@pytest.mark.parametrize('action,provider_ratio,actual,expected', [
    ('pause', 2, 2, 'pause_torrent'), ('remove', 2, 3, 'remove_torrent'),
    ('remove_with_data', 0, 0, 'remove_torrent_data'), ('pause', '', 2, 'pause_torrent'),
    ('pause', 'invalid', 2, 'pause_torrent'), ('pause', -1, 1, None), ('invalid', 2, 3, None),
    ('', 2, 3, None),
])
def test_seed_ratio_actions(env, monkeypatch, action, provider_ratio, actual, expected):
    monkeypatch.setattr(module.app, 'TORRENT_SEED_ACTION', action)
    monkeypatch.setattr(providers, 'get_provider_class', Mock(return_value=SimpleNamespace(ratio=provider_ratio)))
    env.db.select.return_value = [env.row]
    status = module.ClientStatus(status_string='Completed')
    status.ratio = actual
    env.client.get_status.return_value = status
    env.worker._check_torrent_ratio(env.client)
    for method in ('pause_torrent', 'remove_torrent', 'remove_torrent_data'):
        if method == expected:
            getattr(env.client, method).assert_called_once_with('hash')
        else:
            getattr(env.client, method).assert_not_called()
    assert env.db.action.called is bool(expected)


@pytest.mark.parametrize('failed_result', [False, None])
def test_failed_pause_does_not_skip_the_next_torrent(env, monkeypatch, failed_result):
    monkeypatch.setattr(providers, 'get_provider_class', lambda name: SimpleNamespace(ratio=2))
    env.db.select.return_value = [env.row, dict(env.row, info_hash='next')]
    status = module.ClientStatus(status_string='Completed')
    status.ratio = 2
    env.client.get_status.return_value = status
    # rTorrent returns integer zero for a successful pause.
    env.client.pause_torrent.side_effect = [failed_result, 0]

    env.worker._check_torrent_ratio(env.client)

    env.db.action.assert_called_once_with(
        'UPDATE history set client_status = ? WHERE info_hash = ? AND resource = ?',
        [module.ClientStatusEnum.SEEDACTION.value, 'next', 'release'])


@pytest.mark.parametrize('provider', [None, SimpleNamespace(ratio=-1)])
def test_unconfigured_provider_ratio_does_nothing(env, monkeypatch, provider):
    monkeypatch.setattr(module.app, 'TORRENT_SEED_RATIO', -1)
    monkeypatch.setattr(providers, 'get_provider_class', Mock(return_value=provider))
    env.db.select.return_value = [env.row]
    env.worker._check_torrent_ratio(env.client)
    env.client.get_status.assert_not_called()


def test_postprocess_resolves_library_episodes(env, monkeypatch):
    env.db.select.return_value = [env.row, dict(env.row, showid=99)]
    show = Mock()
    monkeypatch.setattr(module.Show, 'find_by_id', Mock(side_effect=[show, None]))
    factory = Mock()
    monkeypatch.setattr(module, 'PostProcessQueueItem', factory)
    env.worker._postprocess('/downloads', 'hash', 'release', failed=True, client_type='nzb')
    show.get_episode.assert_called_once_with(1, 2)
    factory.assert_called_once_with('/downloads', 'hash', resource_name='release', failed=True,
                                    episodes=[show.get_episode.return_value], client_type='nzb', process_single_resource=True)
    env.queue.add_item.assert_called_once_with(factory.return_value)


def test_cleanup_preserves_existing_status_bits(env):
    env.row['client_status'] = 128
    env.db.select.return_value = [env.row]
    env.client.get_status.return_value = None
    env.worker._clean(env.client)
    assert env.db.action.call_args.args[1][0] == 128 | 1024
    env.db.action.reset_mock()
    env.client.get_status.return_value = module.ClientStatus(status_string='Completed')
    env.worker._clean(env.client)
    env.db.action.assert_not_called()


@pytest.mark.parametrize('enabled,method', [(False, 'sabnzbd'), (True, 'blackhole'), (True, 'sabnzbd'), (True, 'nzbget')])
def test_run_dispatch_and_notifications(env, monkeypatch, enabled, method):
    monkeypatch.setattr(module.app, 'USE_TORRENTS', enabled)
    monkeypatch.setattr(module.app, 'USE_NZBS', enabled)
    monkeypatch.setattr(module.app, 'NZB_METHOD', method)
    monkeypatch.setattr(module.app, 'TORRENT_METHOD', 'blackhole' if method == 'blackhole' else 'test')
    steps = {}
    for name in ('_update_status', '_check_postprocess', '_check_torrent_ratio', '_clean'):
        steps[name] = Mock()
        monkeypatch.setattr(env.worker, name, steps[name])
    env.worker.run()
    assert steps['_update_status'].call_count == (2 if enabled and method != 'blackhole' else 0)
    if enabled and method != 'blackhole':
        assert steps['_update_status'].call_args.args == (module.sab if method == 'sabnzbd' else module.nzbget,)
        steps['_check_torrent_ratio'].assert_called_once_with(env.client)
    assert env.worker.amActive is False
    snapshots = [call.args[1] for call in module.ws.Message.call_args_list]
    assert [state['isActive'] for state in snapshots] == [True, False]


@pytest.mark.parametrize('error', [NotImplementedError(), module.RequestException(), module.DownloadClientConnectionException(), RuntimeError()])
def test_client_failures_do_not_leave_handler_active(env, monkeypatch, error):
    update = Mock(side_effect=error)
    monkeypatch.setattr(env.worker, '_update_status', update)
    env.worker.run()
    assert update.call_count == 2
    assert env.worker.amActive is False


def test_active_handler_does_not_run_twice(env):
    env.worker.amActive = True
    env.worker.run()
    module.ws.Message.assert_not_called()
    env.db.select.assert_not_called()


def test_history_selection_against_sqlite(tmp_path, monkeypatch, request):
    monkeypatch.setattr(module.db, 'db_cons', {})
    monkeypatch.setattr(module.db, 'db_locks', {})
    monkeypatch.setattr(module.app, 'DATA_DIR', str(tmp_path))
    monkeypatch.setattr(module.db.DBConnection, 'path', property(lambda self: str(tmp_path / 'history.db')))
    worker = module.DownloadHandler()
    request.addfinalizer(worker.main_db_con.connection.close)
    worker.main_db_con.action('CREATE TABLE history (info_hash TEXT, provider_type TEXT, client_status INTEGER, part_of_batch INTEGER)')
    client = Mock(spec=module.GenericClient, task_id_prefix=None)
    rows = [
        ('ready', 'torrent', 128, 0), ('wrong-client', 'nzb', 128, 0),
        (None, 'torrent', 128, 0), ('removed', 'torrent', 128 | 1024, 0),
        ('downloading', 'torrent', 2, 0), ('batch', 'torrent', 128, 1), ('batch', 'torrent', 128, 1),
    ]
    for row in rows:
        worker.main_db_con.action('INSERT INTO history VALUES (?, ?, ?, ?)', row)
    selected = list(worker._get_history_results_from_db(client, include_status=[128]))
    assert [row['info_hash'] for row in selected] == ['ready', 'batch']
    selected = list(worker._get_history_results_from_db(client, exclude_status=[128]))
    assert [row['info_hash'] for row in selected] == ['downloading']
