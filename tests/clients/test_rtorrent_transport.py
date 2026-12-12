"""Regression tests for rTorrent HTTP transport failures."""

from xmlrpc.client import ProtocolError, dumps

from medusa.clients.torrent.rtorrent import RTorrentAPI
from medusa.helper.exceptions import DownloadClientConnectionException

import pytest

from requests.exceptions import ConnectTimeout, ConnectionError, ReadTimeout, SSLError

from rtorrent.lib.xmlrpc.requests_transport import RequestsTransport


@pytest.fixture(params=['basic', 'digest'])
def transport(request):
    """Exercise both supported authentication transports."""
    return RequestsTransport(authtype=request.param, username='test', password='test')


@pytest.mark.parametrize('error_type', [ConnectionError, ConnectTimeout, ReadTimeout, SSLError])
def test_request_preserves_failure_without_response(transport, requests_mock, error_type):
    """Keep the original network exception when no HTTP response exists."""
    error = error_type('Could not connect to rTorrent')
    requests_mock.post('https://rtorrent.test/RPC2', exc=error)

    with pytest.raises(error_type) as caught:
        transport.request('rtorrent.test', '/RPC2', b'<methodCall/>')

    assert caught.value is error


@pytest.mark.parametrize('status', [401, 403, 500])
def test_http_error_preserves_protocol_details(transport, requests_mock, status):
    """Keep server status and headers when an HTTP error response exists."""
    url = 'https://rtorrent.test/RPC2'
    requests_mock.post(url, status_code=status, headers={'X-Test-Error': 'server-response'})

    with pytest.raises(ProtocolError) as caught:
        transport.request('rtorrent.test', '/RPC2', b'<methodCall/>')

    assert caught.value.url == url
    assert caught.value.errcode == status
    assert caught.value.headers['X-Test-Error'] == 'server-response'
    assert 'HTTPError' in caught.value.errmsg


def test_successful_response_is_parsed(transport, requests_mock):
    """Continue decoding successful XML-RPC responses."""
    requests_mock.post('https://rtorrent.test/RPC2', text=dumps(('0.9.8',), methodresponse=True))

    assert transport.request('rtorrent.test', '/RPC2', b'<methodCall/>') == ('0.9.8',)


@pytest.mark.parametrize('auth_type', ['basic', 'digest'])
def test_client_connection_error_keeps_original_cause(app_config, requests_mock, auth_type):
    """Report the underlying connection problem during client initialization."""
    app_config('TORRENT_AUTH_TYPE', auth_type)
    error = ConnectionError('No address associated with hostname')
    requests_mock.post('https://rtorrent.test/RPC2', exc=error)

    with pytest.raises(DownloadClientConnectionException, match='No address associated with hostname'):
        RTorrentAPI(host='https://rtorrent.test/RPC2', username='test', password='test')
