"""History cleanup uses fresh client responses and retains downloaded data."""
from unittest.mock import Mock

from medusa import app
from medusa.clients.nzb import nzbget, sab
from medusa.clients.nzb.tracking import task_prefix

import pytest


@pytest.fixture
def config(monkeypatch):
    for key, value in {'SAB_HOST': 'https://sab.example/', 'SAB_USERNAME': '',
                       'SAB_PASSWORD': '', 'SAB_APIKEY': 'secret',
                       'NZBGET_HOST': 'nzb.example:6789', 'NZBGET_USERNAME': 'user',
                       'NZBGET_PASSWORD': 'secret', 'NZBGET_USE_HTTPS': False}.items():
        monkeypatch.setattr(app, key, value)


@pytest.mark.parametrize('status', ['Completed', 'Failed', 'Downloading', None])
def test_sab_cleanup(config, requests_mock, status, tmp_path):
    media = tmp_path / 'episode.mkv'
    media.write_bytes(b'video')
    slots = [{'nzo_id': 'SABnzbd_nzo_123', 'status': status, 'storage': str(media)}] if status else []
    endpoint = requests_mock.get('https://sab.example/api', [
        {'json': {'history': {'slots': slots}}}, {'json': {'status': True}},
    ])
    result = sab.remove_history(task_prefix('sabnzbd') + 'SABnzbd_nzo_123')
    assert result is (status == 'Completed')
    assert endpoint.call_count == (2 if result else 1)
    assert endpoint.request_history[0].qs['nzo_ids'] == ['sabnzbd_nzo_123']
    if result:
        assert endpoint.last_request.qs == {
            'ma_username': [''], 'ma_password': [''],
            'apikey': ['secret'], 'output': ['json'], 'mode': ['history'],
            'nzo_ids': ['sabnzbd_nzo_123'], 'name': ['delete'],
            'value': ['sabnzbd_nzo_123'], 'del_files': ['0'],
        }
    assert media.read_bytes() == b'video'


@pytest.mark.parametrize('client, method, task', [(sab, 'sabnzbd', 'SABnzbd_nzo_123'), (nzbget, 'nzbget', '123')])
def test_cleanup_rejects_unowned_ids(config, monkeypatch, client, method, task):
    owned = task_prefix(method) + task
    assert client.remove_history(task) is False
    monkeypatch.setattr(app, 'SAB_HOST' if method == 'sabnzbd' else 'NZBGET_HOST', 'other.example')
    assert client.remove_history(owned) is False
    assert client.get_nzb_by_id(owned) is False


@pytest.mark.parametrize('version', ['17.1', '21.0'])
@pytest.mark.parametrize('status', ['SUCCESS/ALL', 'FAILURE/UNPACK', 'DELETED/MANUAL'])
def test_nzbget_cleanup(config, monkeypatch, version, status):
    rpc = Mock()
    rpc.history.return_value = [{'NZBID': 123, 'Status': status}]
    rpc.version.return_value = version
    rpc.editqueue.return_value = True
    proxy = Mock()
    proxy.__enter__ = Mock(return_value=rpc)
    proxy.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(nzbget, 'ServerProxy', Mock(return_value=proxy))
    assert nzbget.remove_history(task_prefix('nzbget') + '123') is status.startswith('SUCCESS/')
    if status.startswith('SUCCESS/'):
        args = ('HistoryDelete', 0, '', [123]) if version == '17.1' else ('HistoryDelete', '', [123])
        rpc.editqueue.assert_called_once_with(*args)
    else:
        rpc.editqueue.assert_not_called()


def test_sab_failure_then_retry(config, requests_mock):
    task = task_prefix('sabnzbd') + 'SABnzbd_nzo_123'
    history = {'history': {'slots': [{'nzo_id': 'SABnzbd_nzo_123', 'status': 'Completed'}]}}
    requests_mock.get('https://sab.example/api', [
        {'json': history}, {'json': {'status': False}},
        {'json': history}, {'json': {'status': True}},
        {'json': {'history': {'slots': []}}},
    ])
    assert sab.remove_history(task) is False
    assert sab.remove_history(task) is True
    assert sab.remove_history(task) is False


def test_nzbget_xmlrpc_transport(config, monkeypatch):
    """Parse representative XML-RPC responses through the real client transport."""
    import io
    from xmlrpc.client import Transport, dumps, loads

    responses = []
    for value in ([{'NZBID': 123, 'Status': 'SUCCESS/ALL'}], '21.0', True):
        response = Mock()
        response.status = 200
        response.getheader.return_value = None
        response.read.side_effect = io.BytesIO(dumps((value,), methodresponse=True).encode()).read
        responses.append(response)
    connection = Mock()
    connection.getresponse.side_effect = responses
    monkeypatch.setattr(Transport, 'make_connection', Mock(return_value=connection))
    assert nzbget.remove_history(task_prefix('nzbget') + '123') is True
    payloads = [loads(call.args[0]) for call in connection.endheaders.call_args_list]
    assert payloads == [((), 'history'), ((), 'version'), (('HistoryDelete', '', [123]), 'editqueue')]
