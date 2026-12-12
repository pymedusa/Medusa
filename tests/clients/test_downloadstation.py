"""Regression tests for Download Station uploads and API errors."""

import logging
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from urllib.parse import parse_qs

from medusa.clients.torrent.downloadstation import DownloadStationAPI
from medusa.init.logconfig import standard_logger

import pytest


HOST = 'http://downloadstation.test:5000/'


@pytest.fixture
def client(app_config, requests_mock, monkeypatch, caplog):
    """Authenticate through the real HTTP client against mocked responses."""
    # Medusa's logging initialization disables propagation in the full suite.
    logger = standard_logger(DownloadStationAPI.__module__)
    monkeypatch.setattr(logger, 'handlers', [caplog.handler])
    caplog.set_level(logging.WARNING, logger=logger.name)
    app_config('TORRENT_HOST', HOST)
    app_config('TORRENT_PATH', 'downloads')
    requests_mock.get(HOST + 'webapi/auth.cgi', json={'success': True})
    return DownloadStationAPI(host=HOST, username='test', password='test')


@pytest.mark.parametrize('name, filename', [
    ('Show.S01E01', 'Show.S01E01.torrent'),
    ('Show.S01E01.אנגלית', 'Show.S01E01.אנגלית.torrent'),
    ('Outlander.S05E04.iNTERNAL.1080p.WEB.H264-GHOSTSאנגלית./.תרגום.בצד',
     'Outlander.S05E04.iNTERNAL.1080p.WEB.H264-GHOSTSאנגלית.-.תרגום.בצד.torrent'),
    ('Show\\English/Subtitles', 'Show-English-Subtitles.torrent'),
    ('Show\r\n"name"\x00', 'Showname.torrent'),
    (' .<>:"|?\x00 ', 'torrent.torrent'),
])
def test_upload_uses_safe_filename_without_changing_torrent(client, requests_mock, name, filename):
    """Send a safe multipart filename while preserving Unicode and torrent bytes."""
    requests_mock.post(HOST + 'webapi/entry.cgi', json={'success': True, 'data': {'task_id': 'dbid_1'}})
    content = b'd4:infod4:name4:teste8:encoding5:UTF-8e'
    result = SimpleNamespace(name=name, content=content)

    assert client._add_torrent_file(result) is True

    request = requests_mock.last_request
    headers = ('Content-Type: ' + request.headers['Content-Type'] + '\r\n\r\n').encode('ascii')
    multipart = BytesParser(policy=policy.default).parsebytes(headers + request.body)
    parts = {part.get_param('name', header='content-disposition'): part for part in multipart.iter_parts()}
    assert parts['torrent'].get_filename() == filename
    assert parts['torrent'].get_payload(decode=True) == content
    assert parts['file'].get_payload(decode=True) == b'["torrent"]'
    assert result.name == name
    assert result.content == content


@pytest.mark.parametrize('operation', ['upload', 'url', 'login', 'shares'])
@pytest.mark.parametrize('error, message', [
    ({'code': 108}, 'Unknown error (code 108)'),
    ({'code': 9876}, 'Unknown error (code 9876)'),
    ({'code': 106}, 'Session timeout (code 106)'),
    ({}, 'Unknown error (code 100)'),
])
def test_api_errors_return_failure_with_code(client, requests_mock, caplog, operation, error, message):
    """Preserve unknown codes and common errors instead of raising KeyError."""
    response = {'success': False, 'error': error}
    requests_mock.get(HOST + 'webapi/auth.cgi', json=response)
    requests_mock.get(HOST + 'webapi/entry.cgi', json=response)
    requests_mock.post(HOST + 'webapi/entry.cgi', json=response)
    result = SimpleNamespace(name='Show.S01E01', content=b'torrent', url='magnet:?xt=urn:btih:123')

    if operation == 'upload':
        success = client._add_torrent_file(result)
    elif operation == 'url':
        success = client._add_torrent_uri(result)
    elif operation == 'login':
        success = client._get_auth()
        assert client.auth is False
    else:
        success = client._check_path()

    assert success is False
    assert message in caplog.text
    if operation in ('login', 'shares'):
        assert message in client.message


@pytest.mark.parametrize('operation, message', [
    ('login', 'No such account or incorrect password (code 400)'),
    ('upload', 'File upload failed (code 400)'),
])
def test_error_descriptions_remain_specific_to_api(client, requests_mock, caplog, operation, message):
    """Do not confuse authentication error codes with task error codes."""
    response = {'success': False, 'error': {'code': 400}}
    requests_mock.get(HOST + 'webapi/auth.cgi', json=response)
    requests_mock.post(HOST + 'webapi/entry.cgi', json=response)

    if operation == 'login':
        assert client._get_auth() is False
    else:
        assert client._add_torrent_file(SimpleNamespace(name='Show', content=b'torrent')) is False

    assert message in caplog.text


def test_url_submission_is_unchanged(client, requests_mock):
    """Continue submitting URL tasks without turning them into file uploads."""
    requests_mock.post(HOST + 'webapi/entry.cgi', json={'success': True, 'data': {'task_id': 'dbid_2'}})
    result = SimpleNamespace(url='magnet:?xt=urn:btih:123&dn=Example')

    assert client._add_torrent_uri(result) is True

    assert requests_mock.last_request.headers['Content-Type'] == 'application/x-www-form-urlencoded'
    fields = parse_qs(requests_mock.last_request.text)
    assert fields['url'] == [result.url]
    assert fields['type'] == ['"url"']
