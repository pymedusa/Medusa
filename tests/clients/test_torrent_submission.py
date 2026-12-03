# coding=utf-8
"""Torrent submission failures must not crash searches or lose accepted downloads."""

import logging

from medusa.clients.torrent.generic import GenericClient
from medusa.clients.torrent.qbittorrent import QBittorrentAPI
from medusa.helper.exceptions import DownloadClientConnectionException
from medusa.init.logconfig import standard_logger
from medusa.logger import ContextFilter

from mock import Mock

import pytest

from requests.exceptions import ConnectionError, Timeout


SETTINGS = ('state', 'label', 'ratio', 'seed_time', 'path', 'priority')


@pytest.fixture(autouse=True)
def capture_client_logs(monkeypatch, caplog):
    # Legacy test collection configures Medusa loggers without root propagation.
    for module in ('generic', 'qbittorrent'):
        logger = standard_logger('medusa.clients.torrent.' + module)
        monkeypatch.setattr(logger, 'handlers', [caplog.handler])
        monkeypatch.setattr(logger, 'propagate', False)
        monkeypatch.setattr(logger, 'filters', [ContextFilter()])
        caplog.set_level(logging.DEBUG, logger=logger.name)


@pytest.fixture
def client(monkeypatch):
    client = GenericClient('Test client', 'http://client.test', 'user', 'password')
    for name in SETTINGS:
        monkeypatch.setattr(client, '_set_torrent_' + name, Mock(return_value=True))
    monkeypatch.setattr(client, '_add_torrent_uri', Mock(return_value=True))
    monkeypatch.setattr(client, '_add_torrent_file', Mock(return_value=True))
    return client


@pytest.fixture
def result():
    return Mock(url='magnet:?xt=urn:btih:abc', hash='abc', priority=1)


@pytest.mark.parametrize('method, url', [
    ('_add_torrent_uri', 'magnet:?xt=urn:btih:abc'),
    ('_add_torrent_file', 'https://tracker.test/download'),
])
@pytest.mark.parametrize('error', [ConnectionError, Timeout, DownloadClientConnectionException])
def test_submission_connection_failure_returns_false(client, result, caplog, method, url, error):
    result.url = url
    getattr(client, method).side_effect = error('client unavailable')
    with caplog.at_level(logging.WARNING):
        assert client.send_torrent(result) is False
    client._set_torrent_state.assert_not_called()
    assert 'Unable to send torrent' in caplog.text
    assert 'client unavailable' in caplog.text
    assert not any(record.exc_info for record in caplog.records)


@pytest.mark.parametrize('setting', SETTINGS)
@pytest.mark.parametrize('accepted', [True, 'client-torrent-id'])
def test_configuration_failure_preserves_accepted_download(client, result, caplog, setting, accepted):
    client._add_torrent_uri.return_value = accepted
    getattr(client, '_set_torrent_' + setting).side_effect = Timeout('client disconnected')
    with caplog.at_level(logging.WARNING):
        assert client.send_torrent(result) == accepted
    client._add_torrent_uri.assert_called_once_with(result)
    assert 'Torrent added, but unable to finish configuration' in caplog.text
    assert 'client disconnected' in caplog.text


def test_rejected_submission_does_not_configure_torrent(client, result):
    client._add_torrent_uri.return_value = False
    assert client.send_torrent(result) is False
    for name in SETTINGS:
        getattr(client, '_set_torrent_' + name).assert_not_called()


def test_successful_submission_retains_client_id_and_configures_torrent(client, result):
    client._add_torrent_uri.return_value = 'client-torrent-id'
    assert client.send_torrent(result) == 'client-torrent-id'
    for name in SETTINGS:
        getattr(client, '_set_torrent_' + name).assert_called_once_with(result)


def test_unexpected_submission_error_retains_debug_traceback(client, result, caplog):
    client._add_torrent_uri.side_effect = ValueError('invalid client response')
    with caplog.at_level(logging.DEBUG):
        assert client.send_torrent(result) is False
    assert any(record.levelno == logging.ERROR for record in caplog.records)
    assert any(record.levelno == logging.DEBUG and record.exc_info for record in caplog.records)
    assert not any(record.levelno >= logging.WARNING and record.exc_info for record in caplog.records)


@pytest.mark.parametrize('method, legacy_get', [
    ('_get_auth_v2', False), ('_get_auth_legacy', False), ('_get_auth_legacy', True),
])
def test_qbittorrent_connection_failure_logs_traceback_only_at_debug(method, legacy_get, caplog):
    client = QBittorrentAPI.__new__(QBittorrentAPI)
    GenericClient.__init__(client, 'qBittorrent', 'http://client.test/', 'user', 'password')
    client.session = Mock()
    if legacy_get:
        client.session.post.return_value.status_code = 404
        client.session.get.side_effect = ConnectionError('client unavailable')
    else:
        client.session.post.side_effect = ConnectionError('client unavailable')
    with caplog.at_level(logging.DEBUG):
        assert getattr(client, method)() is None
    assert any(record.levelno == logging.WARNING for record in caplog.records)
    assert any(record.levelno == logging.DEBUG and record.exc_info for record in caplog.records)
    assert not any(record.levelno >= logging.WARNING and record.exc_info for record in caplog.records)


@pytest.mark.parametrize('error', [ConnectionError, Timeout])
def test_request_failure_keeps_normal_logs_free_of_tracebacks(client, result, caplog, error):
    client.url = 'http://client.test/add'
    client.session.request = Mock(side_effect=error('client unavailable'))
    client._add_torrent_uri.side_effect = lambda result: client._request(method='post')
    with caplog.at_level(logging.WARNING):
        assert client.send_torrent(result) is False
    assert 'Error occurred during request' in caplog.text
    assert 'Unable to send torrent' in caplog.text
    assert not any(record.exc_info for record in caplog.records)
