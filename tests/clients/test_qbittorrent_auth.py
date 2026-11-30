# coding=utf-8
"""Regression tests for qBittorrent API detection before torrent submission."""

from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa.clients.torrent.qbittorrent import QBittorrentAPI

import pytest

from requests.exceptions import ConnectionError, Timeout


HOST = 'http://qbittorrent.test/'


@pytest.fixture
def result(request, monkeypatch):
    """Build a result for either magnet or torrent-file submission."""
    monkeypatch.setattr(app, 'TORRENT_PATH', '')
    monkeypatch.setattr(app, 'TORRENT_LABEL', '')
    monkeypatch.setattr(app, 'TORRENT_PAUSED', False)
    monkeypatch.setattr(app, 'TORRENT_STOPPED', False)
    return SimpleNamespace(
        url='magnet:?xt=urn:btih:' + 'a' * 40 if request.param == 'magnet' else HOST + 'show.torrent',
        hash='a' * 40, name='Show.S01E01', content=b'torrent content', priority=0,
        series=SimpleNamespace(is_anime=False), provider=Mock(seed_ratio=Mock(return_value=-1)),
    )


@pytest.mark.parametrize('result', ['magnet', 'file'], indirect=True)
@pytest.mark.parametrize('response', [
    {'text': ''}, {'text': '<html>Bad gateway</html>'}, {'status_code': 403, 'text': '2.15.1'},
    {'status_code': 500, 'text': '2.15.1'}, {'exc': Timeout}, {'exc': ConnectionError},
    {'text': '2.-1.0'}, {'text': '2.1.0.5'},
])
def test_failed_version_detection_blocks_submission(requests_mock, result, response):
    """Reject unusable version responses without upload or state-change requests."""
    requests_mock.post(HOST + 'api/v2/auth/login', text='Ok.')
    requests_mock.get(HOST + 'api/v2/app/webapiVersion', **response)

    client = QBittorrentAPI(HOST)
    assert client.send_torrent(result) is False
    assert client.api is None
    assert client.auth is None
    assert 'API version' in client.message
    assert len(requests_mock.request_history) == 2


@pytest.mark.parametrize('result', ['magnet', 'file'], indirect=True)
@pytest.mark.parametrize('response', [{'text': 'Fails.'}, {'status_code': 401}, {'exc': ConnectionError}])
def test_failed_login_blocks_submission(requests_mock, result, response):
    """Stop both submission paths when login itself fails."""
    requests_mock.post(HOST + 'api/v2/auth/login', **response)

    client = QBittorrentAPI(HOST)
    assert client.send_torrent(result) is False
    assert client.api is None
    assert len(requests_mock.request_history) == 1


@pytest.mark.parametrize('result', ['magnet', 'file'], indirect=True)
def test_authentication_retry_recovers(requests_mock, result):
    """Allow submission after a later authentication attempt detects the version."""
    requests_mock.post(HOST + 'api/v2/auth/login', text='Ok.')
    requests_mock.get(HOST + 'api/v2/app/webapiVersion', [
        {'text': 'invalid'}, {'text': '2.15.1'},
    ])
    upload = requests_mock.post(HOST + 'api/v2/torrents/add', text='Ok.')
    start = requests_mock.post(HOST + 'api/v2/torrents/start', text='')
    client = QBittorrentAPI(HOST)
    assert client.send_torrent(result) is False

    assert client._get_auth()
    assert client.message is None
    assert client.api == (2, 15, 1)
    assert client.send_torrent(result) is True
    assert upload.call_count == 1
    assert start.call_count == 1
    if result.url.startswith('magnet:'):
        assert upload.last_request.text.startswith('urls=magnet')
    else:
        assert 'multipart/form-data' in upload.last_request.headers['Content-Type']
        assert b'torrent content' in upload.last_request.body


@pytest.mark.parametrize('failure', ['login', 'version'])
def test_failed_reauthentication_clears_previous_state(requests_mock, failure):
    """Do not retain a previously detected version after authentication fails."""
    requests_mock.post(HOST + 'api/v2/auth/login', [
        {'text': 'Ok.'}, {'text': 'Fails.' if failure == 'login' else 'Ok.'},
    ])
    requests_mock.get(HOST + 'api/v2/app/webapiVersion', [{'text': '2.15.1'}, {'text': 'invalid'}])
    client = QBittorrentAPI(HOST)
    assert client.api == (2, 15, 1)

    assert not client._get_auth()
    assert client.api is None
    assert client.auth is None


def test_connection_test_reports_version_failure_and_recovery(requests_mock):
    """The settings connection test must reflect version detection failures."""
    requests_mock.post(HOST + 'api/v2/auth/login', text='Ok.')
    requests_mock.get(HOST + 'api/v2/app/webapiVersion', [
        {'text': 'invalid'}, {'text': 'invalid'}, {'text': '2.15.1'},
    ])
    client = QBittorrentAPI(HOST)
    success, message = client.test_authentication()
    assert success is False
    assert 'API version' in message
    success, message = client.test_authentication()
    assert success is True
    assert 'Success' in message


@pytest.mark.parametrize('version,expected', [('2', (2, 0, 0)), ('2.3', (2, 3, 0)), ('2.15.1\n', (2, 15, 1))])
def test_valid_version_formats(requests_mock, version, expected):
    """Preserve supported short and whitespace-terminated version responses."""
    requests_mock.post(HOST + 'api/v2/auth/login', text='Ok.')
    requests_mock.get(HOST + 'api/v2/app/webapiVersion', text=version)
    client = QBittorrentAPI(HOST)
    assert client.auth
    assert client.api == expected


@pytest.mark.parametrize('result', ['magnet', 'file'], indirect=True)
@pytest.mark.parametrize('version,expected', [('17', (1, 17, 0)), ('unavailable', (1, 0, 0))])
def test_legacy_submission(requests_mock, result, version, expected):
    """Keep legacy submission and its API 1.0 version fallback working."""
    requests_mock.post(HOST + 'api/v2/auth/login', status_code=404)
    requests_mock.post(HOST + 'login', status_code=200)
    requests_mock.get(HOST + 'version/api', text=version)
    command = 'download' if result.url.startswith('magnet:') else 'upload'
    upload = requests_mock.post(HOST + 'command/' + command, text='')
    resume = requests_mock.post(HOST + 'command/resume', text='')

    client = QBittorrentAPI(HOST)
    assert client.api == expected
    assert client.send_torrent(result) is True
    assert upload.call_count == 1
    assert resume.call_count == 1
