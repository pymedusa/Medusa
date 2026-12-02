# coding=utf-8
"""Download Station handler contract using HTTP fixtures from Synology's API guide."""

import sqlite3
from types import SimpleNamespace

from medusa import app, history
from medusa.classes import TorrentSearchResult
from medusa.clients.torrent.downloadstation import DownloadStationAPI
from medusa.clients.torrent.qbittorrent import QBittorrentAPI
from medusa.common import SNATCHED
from medusa.helper.exceptions import DownloadClientConnectionException
from medusa.schedulers.download_handler import ClientStatus, ClientStatusEnum, DownloadHandler

from mock import Mock

import pytest

from requests.exceptions import ConnectionError


HOST = 'http://synology.test:5000/'
AUTH = HOST + 'webapi/auth.cgi'
ENTRY = HOST + 'webapi/entry.cgi'
TASK = HOST + 'webapi/DownloadStation/task.cgi'
HASH = 'a' * 40


@pytest.fixture
def client(monkeypatch, requests_mock, tmp_path):
    """Authenticate through HTTP without contacting a NAS."""
    monkeypatch.setattr(app, 'TORRENT_HOST', HOST)
    monkeypatch.setattr(app, 'TORRENT_PATH', 'downloads/tv')
    monkeypatch.setattr(app, 'TV_DOWNLOAD_DIR', str(tmp_path))
    requests_mock.get(AUTH, json={'success': True, 'data': {'sid': 'test-session'}})
    return DownloadStationAPI(HOST, 'test-user', 'test-password', 'downloads/tv')


@pytest.fixture
def task():
    """Provide a documented task with detail and transfer objects."""
    return {
        'id': 'dbid_42', 'type': 'bt', 'title': 'Example.S01E01.mkv', 'size': '1000', 'status': 'downloading',
        'additional': {
            'detail': {'destination': 'downloads/tv'},
            'transfer': {'size_downloaded': '500', 'size_uploaded': '250'}
        }
    }


def task_id(client):
    """Use the ID that would be persisted after submission."""
    return client.task_id_prefix + 'dbid_42'


def result():
    """Build a real result with an unchanged torrent hash."""
    provider = Mock(name='provider')
    provider.name = 'test'
    provider.provider_type = 'torrent'
    provider.seed_ratio.return_value = -1
    item = TorrentSearchResult(provider, None)
    item.name = 'Example.S01E01'
    item.hash = HASH
    item.url = 'magnet:?xt=urn:btih:' + HASH
    item.content = b'test torrent bytes'
    item.priority = 0
    return item


@pytest.mark.parametrize('magnet', [True, False])
def test_submission_keeps_task_id_separate_from_hash(client, requests_mock, magnet):
    """Both submission routes preserve an opaque task ID for history."""
    requests_mock.post(ENTRY, json={'success': True, 'data': {'task_id': 'dbid_42'}})
    item = result()
    if not magnet:
        item.url = 'https://provider.test/example.torrent'

    assert client.send_torrent(item)
    assert item.hash == HASH
    assert item.client_id == task_id(client)
    # A new client after a restart must recognize the persisted ID.
    fresh_client = DownloadStationAPI(HOST, 'test-user', 'test-password', 'downloads/tv')
    assert fresh_client._task_id(item.client_id) == 'dbid_42'


@pytest.mark.parametrize('data', [{}, ['dbid_42'], {'task_id': None}, {'task_id': ['dbid_42']},
                                  {'task_id': 'dbid_42,dbid_43'}])
def test_accepted_submission_without_valid_id_is_not_retried(client, requests_mock, data):
    """Keep an accepted download, but do not reuse a stale task ID or submit twice."""
    requests_mock.post(ENTRY, json={'success': True, 'data': data})
    item = result()
    item.client_id = task_id(client)
    assert client.send_torrent(item)
    assert item.client_id is None
    assert len([request for request in requests_mock.request_history if request.method == 'POST']) == 1


def test_account_change_does_not_reuse_task_number(client, requests_mock):
    """A task number on another account is not the same download."""
    other = DownloadStationAPI(HOST, 'another-user', 'test-password', 'downloads/tv')
    with pytest.raises(DownloadClientConnectionException):
        other.pause_torrent(task_id(client))


@pytest.mark.parametrize('state, expected', [
    ('waiting', ''), ('filehosting_waiting', ''), ('downloading', 'Downloading'),
    ('paused', 'Paused'), ('hash_checking', ''), ('finishing', ''),
    ('extracting', 'Extracting'), ('seeding', 'Completed'), ('finished', 'Completed'),
    ('error', 'Failed'), ('future-status', '')
])
def test_status_mapping(client, task, requests_mock, state, expected):
    """Only published finished/seeding states report completion."""
    task['status'] = state
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})

    status = client.get_status(task_id(client))

    assert str(status) == expected
    assert status.ratio == 0.5
    assert status.progress == (100 if state in ('seeding', 'finished') else 50)
    assert status.resource == task['title']
    assert requests_mock.last_request.qs['additional'] == ['detail,transfer']
    assert requests_mock.last_request.qs['id'] == ['dbid_42']


@pytest.mark.parametrize('size, downloaded, uploaded, progress, ratio', [
    ('0', '0', '0', 0, 0), ('100', '200', '300', 100, 1.5), ('100', '0', '50', 0, 0)
])
def test_transfer_totals(client, task, requests_mock, size, downloaded, uploaded, progress, ratio):
    """Avoid division by zero and clamp progress when counters exceed the task size."""
    task['size'] = size
    task['additional']['transfer'].update(size_downloaded=downloaded, size_uploaded=uploaded)
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    status = client.get_status(task_id(client))
    assert status.progress == progress
    assert status.ratio == ratio


@pytest.mark.parametrize('response', [
    {'success': False, 'error': {'code': 404}},
    {'success': True, 'data': {'tasks': []}},
    {'success': True, 'data': {'tasks': [{'id': 'dbid_42', 'error': 404}]}}
])
def test_explicit_missing_task(client, requests_mock, response):
    """Only an explicit absence permits history cleanup to mark a task removed."""
    requests_mock.get(TASK, json=response)
    assert client.get_status(task_id(client)) is None


@pytest.mark.parametrize('response', [
    {'success': False, 'error': {'code': 105}},
    {'success': False, 'error': {'code': 999}},
    {'success': True}, {'success': True, 'data': {}},
    {'success': True, 'data': {'tasks': None}},
    {'success': True, 'data': {'tasks': [{'id': 'dbid_43'}]}},
    {'success': True, 'data': {'tasks': [{'id': 'dbid_42', 'type': 'bt'}]}}
])
def test_errors_preserve_history(client, requests_mock, response):
    """API errors and partial responses must never look like a removed download."""
    requests_mock.get(TASK, json=response)
    handler = DownloadHandler()
    handler._get_history_results_from_db = Mock(return_value=[{'info_hash': task_id(client)}])
    handler.save_status_to_history = Mock()
    handler._postprocess = Mock()

    with pytest.raises(DownloadClientConnectionException):
        client.get_status(task_id(client))
    handler._update_status(client)
    handler._check_postprocess(client)
    handler._clean(client)
    handler.save_status_to_history.assert_not_called()
    handler._postprocess.assert_not_called()


@pytest.mark.parametrize('state', ['downloading', 'waiting', 'paused', 'hash_checking', 'finishing', 'extracting'])
def test_stale_completed_history_does_not_process_active_task(client, task, requests_mock, state):
    """Recheck the current task state before using an older completed history row."""
    task['status'] = state
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    handler = DownloadHandler()
    handler._get_history_results_from_db = Mock(return_value=[{
        'info_hash': task_id(client), 'resource': task['title'], 'client_status': 128
    }])
    handler._postprocess = Mock()
    handler._check_postprocess(client)
    handler._postprocess.assert_not_called()


@pytest.mark.parametrize('failure', ['transport', 'html', 'http'])
def test_request_failures(client, requests_mock, failure):
    """Transport and HTTP failures do not turn into missing-task results."""
    options = {'transport': {'exc': ConnectionError('offline')},
               'html': {'text': '<html>login</html>'}, 'http': {'status_code': 401}}[failure]
    requests_mock.get(TASK, **options)
    with pytest.raises((ConnectionError, DownloadClientConnectionException)):
        client.get_status(task_id(client))


def test_expired_session_reauthenticates_once(client, task, requests_mock):
    """Retry a read after the server expires the login session."""
    requests_mock.get(TASK, [
        {'json': {'success': False, 'error': {'code': 106}}},
        {'json': {'success': True, 'data': {'tasks': [task]}}}
    ])
    assert str(client.get_status(task_id(client))) == 'Downloading'
    assert len([r for r in requests_mock.request_history if r.path == '/webapi/auth.cgi']) == 2


def test_persistent_session_failure_stops_retrying(client, requests_mock):
    """Repeated session expiry must not loop forever or report a missing task."""
    requests_mock.get(TASK, json={'success': False, 'error': {'code': 106}})
    with pytest.raises(DownloadClientConnectionException):
        client.get_status(task_id(client))
    assert len([r for r in requests_mock.request_history if r.path.lower() == '/webapi/downloadstation/task.cgi']) == 2


@pytest.mark.parametrize('identifier', [HASH, 'dbid_42', 'downloadstation:another-nas:dbid_42'])
def test_legacy_or_foreign_identifiers_are_not_guessed(client, requests_mock, identifier):
    """Never operate on a similarly named task from a different NAS/account."""
    before = len(requests_mock.request_history)
    with pytest.raises(DownloadClientConnectionException):
        client.get_status(identifier)
    assert len(requests_mock.request_history) == before


@pytest.mark.parametrize('method, operation', [('pause_torrent', 'pause'), ('remove_torrent', 'delete')])
@pytest.mark.parametrize('error', [0, 405])
def test_task_actions(client, requests_mock, method, operation, error):
    """Check the per-task result before considering a seed action successful."""
    requests_mock.get(TASK, json={'success': True, 'data': [{'id': 'dbid_42', 'error': error}]})
    if error:
        with pytest.raises(DownloadClientConnectionException):
            getattr(client, method)(task_id(client))
    else:
        assert getattr(client, method)(task_id(client)) is True
    assert requests_mock.last_request.qs['method'] == [operation]
    if operation == 'delete':
        assert requests_mock.last_request.qs['force_complete'] == ['false']


def test_remove_with_data_is_not_claimed_supported(client, requests_mock):
    """The documented task API cannot remove destination files."""
    before = len(requests_mock.request_history)
    with pytest.raises(NotImplementedError):
        client.remove_torrent_data(task_id(client))
    assert len(requests_mock.request_history) == before


def test_destination_mapping(client, task, requests_mock, monkeypatch, tmp_path):
    """Use the configured mount, preserving subdirectories, or resolve the NAS share."""
    task['status'] = 'finished'
    task['additional']['detail']['destination'] = 'downloads/tv/subdirectory'
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    assert client.get_status(task_id(client)).destination == str(tmp_path / 'subdirectory')

    monkeypatch.setattr(app, 'TV_DOWNLOAD_DIR', '')
    requests_mock.get(ENTRY, json={'success': True, 'data': {
        'shares': [{'name': 'downloads', 'vol_path': '/volume2'}]
    }})
    assert client.get_status(task_id(client)).destination == '/volume2/downloads/tv/subdirectory'


@pytest.mark.parametrize('destination', ['../downloads', 'downloads/../other', 'other/tv', '', None])
def test_invalid_destination_does_not_queue_processing(client, task, requests_mock, destination):
    """Do not guess a processing directory from invalid or unrelated task paths."""
    task['status'] = 'finished'
    task['additional']['detail']['destination'] = destination
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    with pytest.raises(DownloadClientConnectionException):
        client.get_status(task_id(client))


@pytest.mark.parametrize('title', ['', None, '../other', '/downloads', 'other\\file', '.'])
def test_invalid_resource_is_not_processed(client, task, requests_mock, title):
    """Never widen processing to the download root or an unrelated path."""
    task['title'] = title
    task['status'] = 'finished'
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    with pytest.raises(DownloadClientConnectionException):
        client.get_status(task_id(client))


@pytest.fixture
def database(monkeypatch):
    """Use SQLite for history persistence and the handler's real selection queries."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE history (action, date, indexer_id, showid, season, episode, quality, '
                       'resource, provider, version, proper_tags, manually_searched, info_hash, size, '
                       'provider_type, client_status, part_of_batch)')
    database = Mock()
    database.action.side_effect = lambda query, args: connection.execute(query, args)
    database.mass_action.side_effect = lambda statements: [connection.execute(sql, args) for sql, args in statements]
    database.select.side_effect = lambda query, args: [dict(row) for row in connection.execute(query, args)]
    monkeypatch.setattr(history.db, 'DBConnection', Mock(return_value=database))
    monkeypatch.setattr(history, 'create_history_item', lambda row: row)
    monkeypatch.setattr(history.ws, 'Message', Mock())
    yield database
    connection.close()


@pytest.mark.parametrize('state, failed', [('finished', False), ('seeding', False), ('error', True)])
def test_submission_history_and_postprocessing(client, task, requests_mock, database, monkeypatch, state, failed):
    """Track a submitted torrent through persisted history to one processing job."""
    requests_mock.post(ENTRY, json={'success': True, 'data': {'task_id': 'dbid_42'}})
    task['status'] = state
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    item = result()
    episode = SimpleNamespace(series=SimpleNamespace(indexer=1, series_id=123),
                              season=1, episode=1, quality=0, version=1)
    assert client.send_torrent(item)
    history._log_history_item(SNATCHED, episode, search_result=item)
    rows = database.select('SELECT * FROM history', [])
    assert rows[0]['info_hash'] == task_id(client)
    assert item.hash == HASH

    handler = DownloadHandler()
    queue = Mock()
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'post_processor_queue_scheduler', SimpleNamespace(action=queue))
    handler._update_status(client)
    handler._check_postprocess(client)

    queue.add_item.assert_called_once()
    job = queue.add_item.call_args[0][0]
    assert job.path == app.TV_DOWNLOAD_DIR
    assert job.resource_name == task['title']
    assert job.info_hash == task_id(client)
    assert job.failed is failed
    assert job.process_single_resource is True


@pytest.fixture
def ratio_handler(client, monkeypatch):
    """Select a post-processed task whose current ratio meets the configured threshold."""
    monkeypatch.setattr(app, 'TORRENT_SEED_ACTION', 'pause')
    monkeypatch.setattr(app, 'TORRENT_SEED_RATIO', 0.5)
    monkeypatch.setattr('medusa.providers.get_provider_class', lambda identifier: SimpleNamespace(ratio=''))
    handler = DownloadHandler()
    handler._get_history_results_from_db = Mock(return_value=[{'info_hash': task_id(client), 'provider': 'test'}])
    handler.save_status_to_history = Mock()
    return handler


@pytest.mark.parametrize('error', [0, 405])
def test_ratio_action_records_only_success(client, task, requests_mock, ratio_handler, error):
    """Update history only after the seed action succeeds."""
    task['status'] = 'seeding'
    requests_mock.get(TASK, [
        {'json': {'success': True, 'data': {'tasks': [task]}}},
        {'json': {'success': True, 'data': [{'id': 'dbid_42', 'error': error}]}}
    ])

    if error:
        with pytest.raises(DownloadClientConnectionException):
            ratio_handler._check_torrent_ratio(client)
        ratio_handler.save_status_to_history.assert_not_called()
    else:
        ratio_handler._check_torrent_ratio(client)
        ratio_handler.save_status_to_history.assert_called_once()
        assert str(ratio_handler.save_status_to_history.call_args[0][1]) == 'SeededAction'


@pytest.mark.parametrize('state', ['downloading', 'hash_checking', 'error'])
def test_ratio_action_skips_unfinished_task(client, task, requests_mock, ratio_handler, monkeypatch, state):
    """A stale completed history row must never authorize removal of an unfinished download."""
    monkeypatch.setattr(app, 'TORRENT_SEED_ACTION', 'remove')
    task['status'] = state
    requests_mock.get(TASK, json={'success': True, 'data': {'tasks': [task]}})
    client.remove_torrent = Mock()
    ratio_handler._check_torrent_ratio(client)
    client.remove_torrent.assert_not_called()
    ratio_handler.save_status_to_history.assert_not_called()


@pytest.mark.parametrize('state,progress,finished', [
    ('Seeded', 50, False), ('Seeded', 100, True), ('Downloading', 100, False), ('Paused', 100, True),
])
def test_seed_ratio_flag_requires_finished_download(state, progress, finished):
    """Deluge can set Seeded alongside its current download state."""
    status = ClientStatus(status_string=state)
    status.add_status_string('Seeded')
    status.progress = progress
    assert status.download_finished is finished


@pytest.mark.parametrize('batched', [False, True])
def test_cleanup_after_switching_clients(client, database, monkeypatch, batched):
    """Only the client that can track a history ID may mark it removed."""
    foreign_id = task_id(DownloadStationAPI(HOST, 'other-user', 'test-password'))
    local_id = task_id(client)
    for identifier in (HASH, local_id, foreign_id):
        database.action('INSERT INTO history (provider_type, info_hash, resource, client_status) '
                        'VALUES (?, ?, ?, ?)', ['torrent', identifier, 'Example', 0])

    handler = DownloadHandler()
    qbittorrent = object.__new__(QBittorrentAPI)
    qbittorrent.get_status = Mock(return_value=None)
    if batched:
        handler._run_client(qbittorrent, 'torrent')
    else:
        handler._clean(qbittorrent)
    qbittorrent.get_status.assert_called_once_with(HASH)

    monkeypatch.setattr(client, 'get_status', Mock(return_value=None))
    if batched:
        handler._run_client(client, 'torrent')
    else:
        handler._clean(client)
    client.get_status.assert_called_once_with(local_id)
    statuses = {row['info_hash']: row['client_status'] for row in database.select('SELECT * FROM history', [])}
    removed = ClientStatusEnum.REMOVED.value
    assert statuses == {HASH: removed, local_id: removed, foreign_id: 0}


def test_regular_torrent_history_keeps_info_hash(database):
    """Other torrent clients continue storing the original info hash."""
    item = result()
    episode = SimpleNamespace(series=SimpleNamespace(indexer=1, series_id=123),
                              season=1, episode=1, quality=0, version=1)
    history._log_history_item(SNATCHED, episode, search_result=item)
    assert database.select('SELECT info_hash FROM history', [])[0]['info_hash'] == HASH
