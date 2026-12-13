# coding=utf-8
"""Regression coverage for uTorrent status responses and download handling."""

import json
from pathlib import Path
from unittest.mock import Mock

from medusa import app
from medusa.clients.torrent.utorrent import UTorrentAPI
from medusa.helper.exceptions import DownloadClientConnectionException
from medusa.process_tv import PostProcessQueueItem
from medusa.schedulers.download_handler import ClientStatus, DownloadHandler

import pytest


@pytest.fixture
def torrent_row():
    """Load a full WebUI response, with a completed torrent and nonzero ratio."""
    response = Path(__file__).parent / 'responses' / 'utorrent_properties.json'
    row = json.loads(response.read_text())['torrents'][0]
    row[1], row[4], row[7] = 1, 1000, 1500
    return row


@pytest.fixture
def client(requests_mock):
    """Exercise the real client against HTTP responses without a live server."""
    requests_mock.get('http://utorrent.test/gui/token.html', text='<div>token</div>')
    return UTorrentAPI('http://utorrent.test/', 'user', 'password')


@pytest.mark.parametrize('length', [8, 19, 26, 29])
@pytest.mark.parametrize('state,progress,expected', [
    (1, 1000, 'Completed'), (1, 456, 'Downloading'), (32, 456, 'Paused'),
    (16, 456, 'Failed'), (152, 456, 'Aborted'),
])
def test_status_fields(client, requests_mock, torrent_row, length, state, progress, expected):
    """Preserve the available status fields for full and shortened responses."""
    torrent_row[1], torrent_row[4] = state, progress
    requests_mock.get(client.url, json={'torrents': [torrent_row[:length]]})

    status = client.get_status(torrent_row[0].lower())

    assert str(status) == expected
    assert status.progress == int(progress / 10)
    assert status.ratio == 1.5
    assert status.resource == torrent_row[2]
    assert status.destination == (torrent_row[26] if length > 26 else '')
    assert client.torrent_completed(torrent_row[0]) is (expected == 'Completed')
    assert client.torrent_progress(torrent_row[0]) == status.progress
    assert client.torrent_ratio(torrent_row[0]) == 1.5


@pytest.mark.parametrize('payload', [
    None, [], {}, {'error': 'invalid token'}, {'torrents': None},
    {'torrents': {}}, {'torrents': [[]]}, {'torrents': [None]},
    {'torrents': ['invalid']}, {'torrents': [[None]]},
])
def test_invalid_list_response(client, requests_mock, payload):
    """Reject malformed lists instead of treating them as missing torrents."""
    requests_mock.get(client.url, json=payload)
    with pytest.raises(DownloadClientConnectionException):
        client.get_status('a' * 40)


@pytest.mark.parametrize('field,value', [
    (1, None), (1, '1'), (2, None), (2, ''),
    (4, '1000'), (4, None), (7, None), (7, '1500'), (26, []),
])
def test_invalid_status_fields(client, requests_mock, torrent_row, field, value):
    """Report unusable status fields through the handled client exception."""
    torrent_row[field] = value
    requests_mock.get(client.url, json={'torrents': [torrent_row]})
    with pytest.raises(DownloadClientConnectionException):
        client.get_status(torrent_row[0])


def test_truncated_required_fields(client, requests_mock, torrent_row):
    """Require the core fields needed to track status and ratio."""
    requests_mock.get(client.url, json={'torrents': [torrent_row[:7]]})
    with pytest.raises(DownloadClientConnectionException):
        client.get_status(torrent_row[0])


@pytest.mark.parametrize('destination', [None, ''])
def test_empty_destination(client, requests_mock, torrent_row, destination):
    """Normalize absent destinations to the ClientStatus empty-path default."""
    torrent_row[26] = destination
    requests_mock.get(client.url, json={'torrents': [torrent_row]})
    assert client.get_status(torrent_row[0]).destination == ''


@pytest.mark.parametrize('status_code,text', [(401, '{}'), (500, '{}'), (200, '<html>Error</html>')])
def test_failed_request(client, requests_mock, status_code, text):
    """Keep authentication, server and decoding failures distinct from absence."""
    requests_mock.get(client.url, status_code=status_code, text=text)
    with pytest.raises(DownloadClientConnectionException):
        client.get_status('a' * 40)


@pytest.mark.parametrize('empty', [True, False])
def test_missing_torrent(client, requests_mock, torrent_row, empty):
    """Continue to return None when a valid list does not contain the torrent."""
    requests_mock.get(client.url, json={'torrents': [] if empty else [torrent_row]})
    assert client.get_status('a' * 40) is None


def test_malformed_response_preserves_history(client, requests_mock, torrent_row):
    """Keep history unchanged and skip processing when required data is missing."""
    requests_mock.get(client.url, json={'torrents': [torrent_row[:7]]})
    handler = object.__new__(DownloadHandler)
    handler._get_history_results_from_db = Mock(return_value=[{
        'info_hash': torrent_row[0], 'client_status': ClientStatus(status_string='Completed').status,
        'resource': torrent_row[2],
    }])
    handler.save_status_to_history = Mock()
    handler._postprocess = Mock()

    handler._update_status(client)
    handler._check_postprocess(client)
    handler._clean(client)

    handler.save_status_to_history.assert_not_called()
    handler._postprocess.assert_not_called()


@pytest.mark.parametrize('configured_directory', [False, True])
def test_short_response_processing_directory(client, requests_mock, torrent_row, monkeypatch,
                                             tmp_path, configured_directory):
    """Use only the configured processing directory when the response omits it."""
    requests_mock.get(client.url, json={'torrents': [torrent_row[:19]]})
    monkeypatch.setattr(app, 'TV_DOWNLOAD_DIR', str(tmp_path) if configured_directory else '')
    monkeypatch.setattr('medusa.process_tv.ws.Message', Mock())
    status = client.get_status(torrent_row[0])
    item = PostProcessQueueItem(status.destination, torrent_row[0], resource_name=status.resource,
                                process_single_resource=True)
    item.process_path = Mock(return_value=Mock(_output=''))

    item.run()

    if configured_directory:
        item.process_path.assert_called_once_with()
        assert item.path == str(tmp_path)
        assert item.resource_name == torrent_row[2]
        assert item.process_single_resource is True
    else:
        item.process_path.assert_not_called()
        assert item.path == ''
