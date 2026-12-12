# coding=utf-8
"""Exercise Deluge seeding actions through the client parsers and scheduler."""
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from deluge_client.client import RemoteException

from medusa import app, providers
from medusa.clients.torrent import deluge, deluged
from medusa.schedulers.download_handler import ClientStatus, DownloadHandler

import pytest

import requests_mock


@pytest.fixture(params=['web', 'daemon'])
def seeding(request, tmp_path, monkeypatch):
    source = tmp_path / 'Example.S01E01.mkv'
    source.write_bytes(b'completed download')
    info_hash = 'a' * 40
    # Deluge 2.2.0 core/torrent.py exposes download completion independently
    # of the ratio. See https://github.com/deluge-torrent/deluge/blob/deluge-2.2.0/deluge/core/torrent.py
    torrent = dict(hash=info_hash, name=source.name, progress=100.0, state='Seeding',
                   ratio=0.227, stop_ratio=1.0, stop_at_ratio=True, is_seed=True,
                   is_finished=True, paused=False, download_location=str(tmp_path),
                   files=[dict(index=0, path=source.name, offset=0, size=source.stat().st_size)])
    state = SimpleNamespace(torrent=torrent, removed=False, requests=[], source=source, reject_removal=False)

    def remote(method, params):
        if method == 'auth.login':
            return True
        if method == 'web.connected':
            return True
        if method == 'daemon.get_version':
            return '2.2.0'
        if method == 'core.get_torrent_status':
            assert params[0] == info_hash
            return {key: torrent[key] for key in params[1]}
        if method == 'core.remove_torrent':
            state.requests.append((method, list(params)))
            assert params[0] == info_hash
            if state.reject_removal:
                raise RemoteException('Removal rejected')
            state.removed = True
            if params[1]:
                source.unlink()
            return True
        pytest.fail('Unexpected Deluge RPC: ' + method)

    database = sqlite3.connect(':memory:')
    database.row_factory = sqlite3.Row
    database.execute('CREATE TABLE history (info_hash, resource, provider, provider_type, client_status, part_of_batch)')
    initial_status = ClientStatus(status_string='Completed').status | ClientStatus(status_string='Postprocessed').status
    database.execute('INSERT INTO history VALUES (?, ?, ?, ?, ?, ?)',
                     (info_hash, source.name, 'Test Provider', 'torrent', initial_status, False))

    def select(query, params):
        return [dict(row) for row in database.execute(query, params)]

    def action(query, params):
        database.execute(query, params)
        database.commit()

    monkeypatch.setattr('medusa.schedulers.download_handler.db.DBConnection',
                        lambda: SimpleNamespace(select=select, action=action))
    provider = SimpleNamespace(ratio=1.0)
    monkeypatch.setattr(providers, 'get_provider_class', lambda name: provider)
    monkeypatch.setattr(app, 'TORRENT_SEED_ACTION', 'remove')
    monkeypatch.setattr(app, 'TORRENT_SEED_RATIO', 2.0)
    monkeypatch.setattr(app, 'TORRENT_VERIFY_CERT', False)

    with requests_mock.Mocker() as http:
        if request.param == 'web':
            def respond(request, context):
                body = json.loads(request.text)
                try:
                    result = remote(body['method'], body['params'])
                except RemoteException:
                    return dict(id=body['id'], result=None, error={'message': 'Removal rejected', 'code': 1})
                return dict(id=body['id'], result=result, error=None)

            http.post('http://deluge.test/json', json=respond)
            client = deluge.DelugeAPI(host='http://deluge.test/', password='test-password')
        else:
            rpc = Mock()
            rpc.daemon.get_version.return_value = '2.2.0'
            rpc.core.get_torrent_status.side_effect = lambda *args: remote('core.get_torrent_status', args)
            rpc.core.remove_torrent.side_effect = lambda *args: remote('core.remove_torrent', args)
            monkeypatch.setattr(deluged, 'DelugeRPCClient', Mock(return_value=rpc))
            client = deluged.DelugeDAPI(host='http://localhost:58846/', username='test', password='test-password')
        yield SimpleNamespace(
            client=client, worker=DownloadHandler(), provider=provider, state=state,
            status=lambda: database.execute('SELECT client_status FROM history').fetchone()[0],
            initial_status=initial_status, info_hash=info_hash,
        )
        client.session.close()
    database.close()


@pytest.mark.parametrize('ratio,target', [(0.227, 1), (0.870, 5), (0.999, 1)])
def test_download_completion_does_not_bypass_seed_ratio(seeding, ratio, target):
    seeding.state.torrent.update(ratio=ratio, stop_ratio=target)
    seeding.provider.ratio = target

    seeding.worker._check_torrent_ratio(seeding.client)
    seeding.worker._check_torrent_ratio(seeding.client)

    assert seeding.state.removed is False
    assert seeding.state.source.read_bytes() == b'completed download'
    assert seeding.status() == seeding.initial_status
    assert seeding.state.requests == []


@pytest.mark.parametrize('global_ratio,actual,remove', [(2, 1.99, False), (2, 2, True), (-1, 100, False)])
def test_disabled_provider_ratio_uses_global_policy(seeding, monkeypatch, global_ratio, actual, remove):
    seeding.provider.ratio = -1
    monkeypatch.setattr(app, 'TORRENT_SEED_RATIO', global_ratio)
    seeding.state.torrent.update(ratio=actual)

    seeding.worker._check_torrent_ratio(seeding.client)

    assert seeding.state.removed is remove
    assert seeding.state.source.read_bytes() == b'completed download'
    expected_status = ClientStatus(status_string='SeededAction').status if remove else seeding.initial_status
    assert seeding.status() == expected_status


@pytest.mark.parametrize('action', ['remove', 'remove_with_data'])
def test_ratio_threshold_uses_the_requested_removal_action(seeding, monkeypatch, action):
    monkeypatch.setattr(app, 'TORRENT_SEED_ACTION', action)
    seeding.state.torrent.update(ratio=0.999)
    seeding.worker._check_torrent_ratio(seeding.client)
    assert seeding.state.removed is False

    seeding.state.torrent.update(ratio=1.0)
    seeding.worker._check_torrent_ratio(seeding.client)

    assert seeding.state.requests == [('core.remove_torrent', [seeding.info_hash, action == 'remove_with_data'])]
    assert seeding.state.removed is True
    assert seeding.state.source.exists() is (action == 'remove')
    assert seeding.status() == ClientStatus(status_string='SeededAction').status
    seeding.worker._check_torrent_ratio(seeding.client)
    assert len(seeding.state.requests) == 1


def test_resumed_download_cannot_trigger_removal(seeding):
    seeding.state.torrent.update(state='Downloading', progress=40, is_finished=False, is_seed=False, ratio=10)
    seeding.worker._check_torrent_ratio(seeding.client)
    assert seeding.state.removed is False
    assert seeding.state.source.read_bytes() == b'completed download'
    assert seeding.status() == seeding.initial_status


def test_zero_ratio_removes_finished_torrent_without_deleting_data(seeding):
    seeding.provider.ratio = 0
    seeding.state.torrent.update(ratio=0)
    seeding.worker._check_torrent_ratio(seeding.client)
    assert seeding.state.requests == [('core.remove_torrent', [seeding.info_hash, False])]
    assert seeding.state.source.read_bytes() == b'completed download'
    assert seeding.status() == ClientStatus(status_string='SeededAction').status


@pytest.mark.parametrize('method', ['remove_torrent', 'remove_torrent_data'])
def test_rejected_removal_returns_false_and_preserves_files(seeding, method):
    seeding.state.reject_removal = True
    assert getattr(seeding.client, method)(seeding.info_hash) is False
    assert seeding.state.removed is False
    assert seeding.state.source.read_bytes() == b'completed download'


@pytest.mark.parametrize('action', ['remove', 'remove_with_data'])
def test_rejected_removal_retries_until_success(seeding, monkeypatch, action):
    monkeypatch.setattr(app, 'TORRENT_SEED_ACTION', action)
    seeding.state.torrent.update(ratio=1.0)
    removal = ('core.remove_torrent', [seeding.info_hash, action == 'remove_with_data'])

    seeding.state.reject_removal = True
    seeding.worker._check_torrent_ratio(seeding.client)
    assert seeding.state.requests == [removal]
    assert seeding.state.removed is False
    assert seeding.state.source.read_bytes() == b'completed download'
    assert seeding.status() == seeding.initial_status

    seeding.state.reject_removal = False
    seeding.worker._check_torrent_ratio(seeding.client)
    assert seeding.state.requests == [removal, removal]
    assert seeding.state.removed is True
    assert seeding.state.source.exists() is (action == 'remove')
    assert seeding.status() == ClientStatus(status_string='SeededAction').status

    seeding.worker._check_torrent_ratio(seeding.client)
    assert seeding.state.requests == [removal, removal]
