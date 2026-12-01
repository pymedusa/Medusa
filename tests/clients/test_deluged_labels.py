# coding=utf-8
"""Regression tests for Deluge daemon label handling."""
from __future__ import unicode_literals

import logging
from types import SimpleNamespace

from deluge_client.client import RemoteException

from medusa import app
from medusa.clients.torrent import deluged
from medusa.logger.adapters.style import BraceAdapter

from mock.mock import Mock, call

import pytest


@pytest.fixture
def rpc(monkeypatch, caplog):
    """Use the real Medusa wrapper with a fake remote RPC client."""
    client = Mock()
    client.core.get_enabled_plugins.return_value = ['Label']
    client.label.get_labels.return_value = ['tv']
    factory = Mock(return_value=client)
    monkeypatch.setattr(deluged, 'DelugeRPCClient', factory)
    monkeypatch.setattr(deluged, 'log', BraceAdapter(logging.getLogger('test.deluged_labels')))
    caplog.set_level(logging.WARNING, logger='test.deluged_labels')
    wrapper = deluged.DelugeRPC()
    return wrapper, client, factory


def test_existing_label_is_assigned_without_creation(rpc):
    """Void RPC responses are successful when the existing label is assigned."""
    wrapper, client, factory = rpc
    client.label.set_torrent.return_value = None

    assert wrapper.set_torrent_label('torrent-id', 'tv') is True

    assert client.label.mock_calls == [call.get_labels(), call.set_torrent('torrent-id', 'tv')]
    client.disconnect.assert_called_once_with()


def test_missing_label_is_created_before_assignment(rpc):
    """Match the WebUI client's behavior for a new configured label."""
    wrapper, client, factory = rpc
    client.label.get_labels.return_value = []
    client.label.add.return_value = None

    assert wrapper.set_torrent_label('torrent-id', 'tv') is True

    assert client.label.mock_calls == [call.get_labels(), call.add('tv'), call.set_torrent('torrent-id', 'tv')]
    client.disconnect.assert_called_once_with()


def test_disabled_plugin_gives_actionable_guidance(rpc, caplog):
    """Do not invoke missing label methods or silently enable a plugin."""
    wrapper, client, factory = rpc
    client.core.get_enabled_plugins.return_value = []

    assert wrapper.set_torrent_label('torrent-id', 'tv') is False

    assert 'Label plugin is not enabled' in caplog.text
    assert 'Enable it in Deluge or clear the torrent label in Medusa' in caplog.text
    assert not client.label.mock_calls
    client.core.enable_plugin.assert_not_called()
    client.disconnect.assert_called_once_with()


@pytest.mark.parametrize('method,operation', [
    ('connect', 'connecting to the daemon'),
    ('core.get_enabled_plugins', 'checking enabled plugins'),
    ('label.get_labels', 'listing labels'),
    ('label.add', 'creating the label'),
    ('label.set_torrent', 'assigning the label'),
])
def test_rpc_error_reports_failed_operation(rpc, caplog, method, operation):
    """Keep the remote reason instead of reducing every error to a generic failure."""
    wrapper, client, factory = rpc
    if method == 'label.add':
        client.label.get_labels.return_value = []
    target = client
    for part in method.split('.'):
        target = getattr(target, part)
    target.side_effect = RemoteException('Remote operation rejected')

    assert wrapper.set_torrent_label('torrent-id', 'tv') is False

    assert operation in caplog.text
    assert 'Remote operation rejected' in caplog.text
    assert 'torrent-id' in caplog.text
    if method != 'label.set_torrent':
        client.label.set_torrent.assert_not_called()
    client.disconnect.assert_called_once_with()


def test_connection_construction_failure_is_not_masked(rpc, caplog):
    """Failure before a client exists must not raise from cleanup."""
    wrapper, client, factory = rpc
    factory.side_effect = OSError('Socket creation failed')

    assert wrapper.set_torrent_label('torrent-id', 'tv') is False

    assert 'Socket creation failed' in caplog.text
    assert 'connecting to the daemon' in caplog.text
    client.disconnect.assert_not_called()


def test_concurrent_label_creation_can_still_assign(rpc):
    """Another client creating the same label between listing and adding is harmless."""
    wrapper, client, factory = rpc
    client.label.get_labels.side_effect = [[], ['tv']]
    client.label.add.side_effect = RemoteException('Label already exists')

    assert wrapper.set_torrent_label('torrent-id', 'tv') is True

    client.label.add.assert_called_once_with('tv')
    client.label.set_torrent.assert_called_once_with('torrent-id', 'tv')


@pytest.mark.parametrize('assignment_succeeds', [True, False])
def test_disconnect_failure_preserves_label_result(rpc, caplog, assignment_succeeds):
    """Cleanup failures must not escape and invalidate an accepted torrent."""
    wrapper, client, factory = rpc
    if not assignment_succeeds:
        client.label.set_torrent.side_effect = RemoteException('Assignment failed')
    client.disconnect.side_effect = OSError('Disconnect failed')

    assert wrapper.set_torrent_label('torrent-id', 'tv') is assignment_succeeds

    assert 'Unable to disconnect' in caplog.text
    assert 'Disconnect failed' in caplog.text


@pytest.mark.parametrize('anime,label', [(False, 'tv'), (True, 'anime')])
def test_label_selection_and_normalization(rpc, monkeypatch, anime, label):
    """Normal and anime labels are still selected and lowercased before RPC calls."""
    wrapper, client, factory = rpc
    monkeypatch.setattr(app, 'TORRENT_LABEL', 'TV')
    monkeypatch.setattr(app, 'TORRENT_LABEL_ANIME', 'Anime')
    api = object.__new__(deluged.DelugeDAPI)
    api.drpc = wrapper
    api.name = 'DelugeD'
    result = SimpleNamespace(hash='torrent-id', series=SimpleNamespace(is_anime=anime))

    assert api._set_torrent_label(result) is True

    client.label.set_torrent.assert_called_once_with('torrent-id', label)


def test_empty_label_skips_rpc(rpc, monkeypatch):
    """Leaving the label blank must continue to disable label assignment."""
    wrapper, client, factory = rpc
    monkeypatch.setattr(app, 'TORRENT_LABEL', '')
    api = object.__new__(deluged.DelugeDAPI)
    api.drpc = wrapper
    result = SimpleNamespace(hash='torrent-id', series=SimpleNamespace(is_anime=False))

    assert api._set_torrent_label(result) is True

    factory.assert_not_called()


@pytest.mark.parametrize('submission', ['magnet', 'file'])
@pytest.mark.parametrize('failure', ['plugin_disabled', 'assignment'])
def test_label_failure_preserves_accepted_torrent(rpc, monkeypatch, submission, failure):
    """The real send path submits once and returns the accepted torrent ID on label failure."""
    wrapper, client, factory = rpc
    monkeypatch.setattr(app, 'TORRENT_LABEL', 'tv')
    monkeypatch.setattr(app, 'TORRENT_PATH', '')
    monkeypatch.setattr(app, 'TORRENT_PAUSED', False)
    if failure == 'plugin_disabled':
        client.core.get_enabled_plugins.return_value = []
    else:
        client.label.set_torrent.side_effect = RemoteException('Unknown Torrent')
    client.core.add_torrent_magnet.return_value = 'accepted-id'
    client.core.add_torrent_file.return_value = 'accepted-id'
    api = object.__new__(deluged.DelugeDAPI)
    api.drpc = wrapper
    api.name = 'DelugeD'
    result = SimpleNamespace(
        hash='local-id', name='Example.Show.S01E01', content=b'torrent data', priority=0,
        url='magnet:?xt=urn:btih:local-id' if submission == 'magnet' else 'https://example.test/file.torrent',
        series=SimpleNamespace(is_anime=False), provider=Mock(**{'seed_ratio.return_value': None}))

    assert api.send_torrent(result) == 'accepted-id'

    assert result.hash == 'accepted-id'
    assert client.core.add_torrent_magnet.call_count == (submission == 'magnet')
    assert client.core.add_torrent_file.call_count == (submission == 'file')
