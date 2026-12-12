# coding=utf-8
"""Regression tests for Deluge WebUI authentication and daemon diagnostics."""
import json
import logging
from types import SimpleNamespace

from medusa.clients.torrent import deluge
from medusa.logger.adapters.style import BraceAdapter

import pytest

from requests.exceptions import ConnectionError

import requests_mock


@pytest.fixture
def deluge_webui(monkeypatch, caplog):
    """Exercise the real client with a mocked Deluge JSON-RPC endpoint."""
    state = {
        'login': False,
        'error': None,
        'connected': False,
        'hosts': [['daemon-id', 'localhost', 58846, 'Online']],
        'connect_succeeds': True,
        'unreachable': False,
    }
    calls = []
    monkeypatch.setattr(deluge, 'log', BraceAdapter(logging.getLogger('test.deluge_authentication')))
    caplog.set_level(logging.WARNING, logger='test.deluge_authentication')

    def respond(request, context):
        body = json.loads(request.text)
        method = body['method']
        calls.append(method)
        error = None
        if method == 'auth.login':
            assert body['params'] == ['test-webui-password']
            if state['unreachable']:
                raise ConnectionError('WebUI unavailable')
            result, error = state['login'], state['error']
        elif state['login'] is not True or state['error']:
            result, error = None, {'code': 1, 'message': 'Not authenticated'}
        elif method == 'web.connected':
            result = state['connected']
        elif method == 'web.get_hosts':
            result = state['hosts']
        elif method == 'web.connect':
            assert body['params'] == ['daemon-id']
            state['connected'] = state['connect_succeeds']
            result = None
        elif method == 'daemon.get_version':
            result = '2.1.1'
        else:
            pytest.fail('Unexpected RPC: {0}'.format(method))
        return {'id': body['id'], 'result': result, 'error': error}

    with requests_mock.Mocker() as http:
        http.post('http://deluge.test/json', json=respond)
        yield SimpleNamespace(
            state=state, calls=calls,
            create=lambda: deluge.DelugeAPI(host='http://deluge.test/', password='test-webui-password'),
        )


def test_rejected_password_stops_before_daemon_requests(deluge_webui, caplog):
    """Both construction and the Test button stop after a rejected login."""
    client = deluge_webui.create()
    assert deluge_webui.calls == ['auth.login']
    assert client.auth is False
    deluge_webui.calls.clear()

    success, message = client.test_authentication()

    assert success is False
    assert 'Deluge WebUI rejected the password' in message
    assert 'Deluge WebUI rejected the password' in caplog.text
    assert deluge_webui.calls == ['auth.login']
    assert 'does not contain daemons' not in caplog.text
    assert 'test-webui-password' not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.parametrize('result', [None, False])
def test_login_rpc_error_is_not_reported_as_wrong_password(deluge_webui, caplog, result):
    """A failed RPC does not establish that the supplied password was rejected."""
    deluge_webui.state.update(login=result, error={'code': 2, 'message': 'Server error'})
    client = deluge_webui.create()
    deluge_webui.calls.clear()

    success, message = client.test_authentication()

    assert success is False
    assert 'authentication failed' in message
    assert 'rejected the password' not in caplog.text
    assert 'does not contain daemons' not in caplog.text
    assert deluge_webui.calls == ['auth.login']


@pytest.mark.parametrize('connected', [False, True])
def test_valid_login_preserves_daemon_connection_flow(deluge_webui, connected):
    """Successful login still connects a configured daemon and retrieves its version."""
    deluge_webui.state.update(login=True, connected=connected)
    client = deluge_webui.create()
    expected = ['auth.login', 'web.connected']
    if not connected:
        expected.extend(['web.get_hosts', 'web.connect', 'web.connected'])
    assert deluge_webui.calls == expected + ['daemon.get_version']
    assert client.version == (2, 1)
    assert client.test_authentication() == (True, 'Success: Connected and Authenticated')


@pytest.mark.parametrize('hosts,connect_succeeds,expected', [
    ([], True, 'WebUI does not contain daemons'),
    ([['daemon-id', 'localhost', 58846, 'Online']], False, 'WebUI could not connect to daemon'),
])
def test_authenticated_daemon_errors_remain_distinct(deluge_webui, caplog, hosts, connect_succeeds, expected):
    """Real daemon configuration errors are still reported after successful login."""
    deluge_webui.state.update(login=True, hosts=hosts, connect_succeeds=connect_succeeds)
    client = deluge_webui.create()

    success, message = client.test_authentication()

    assert success is False
    assert expected in caplog.text
    assert 'rejected the password' not in caplog.text
    assert 'rejected the password' not in message
    assert 'daemon.get_version' not in deluge_webui.calls


def test_successful_retry_clears_password_error(deluge_webui):
    """Correcting credentials must replace the failed Test result with success."""
    client = deluge_webui.create()
    assert 'rejected the password' in client.message
    deluge_webui.state.update(login=True, connected=True)

    assert client.test_authentication() == (True, 'Success: Connected and Authenticated')
    assert client.message is None
    assert client.auth is True


@pytest.mark.parametrize('previous_login', [False, True])
def test_connection_failure_clears_previous_authentication_state(deluge_webui, previous_login):
    """A new connection failure must not reuse an old password error or authenticated flag."""
    deluge_webui.state.update(login=previous_login, connected=True)
    client = deluge_webui.create()
    deluge_webui.state['unreachable'] = True
    deluge_webui.calls.clear()

    success, message = client.test_authentication()

    assert success is False
    assert client.auth is None
    assert client.message is None
    assert 'rejected the password' not in message
    assert deluge_webui.calls == ['auth.login']
