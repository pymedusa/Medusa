"""Compatibility checks for the native FastAPI command API."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from medusa import app
from medusa.server.api.v1 import core

import pytest


@pytest.fixture
def api_client(monkeypatch):
    """Expose the real API endpoint with isolated command implementations."""
    monkeypatch.setattr(app, 'API_KEY', 'test-key')
    application = FastAPI()
    application.add_api_route('/api/{api_key}', core.get_api_v1, methods=['GET'])
    with TestClient(application) as client:
        yield client


def test_invalid_api_key(api_client):
    """A wrong key cannot reach command dispatch."""
    assert api_client.get('/api/wrong?cmd=shows').status_code == 404


def test_command_arguments_and_jsonp(api_client, monkeypatch):
    """Keep repeated query arguments and existing JSONP response behavior."""
    received = []

    def dispatch(self, args, kwargs):
        received.append((args, kwargs))
        return {'result': 'success', 'data': 'café'}

    monkeypatch.setattr(core.ApiCommandDispatcher, 'call_dispatcher', dispatch)
    response = api_client.get('/api/test-key?cmd=shows&tag=a&tag=b&callback=done')
    assert response.status_code == 200
    assert response.text == 'done({"data": "café", "result": "success"});'
    assert received[0][1]['tag'] == ['a', 'b']
    assert response.headers['content-type'] == 'application/json;charset=UTF-8'


def test_image_response(api_client, monkeypatch):
    """Image commands preserve their binary payload and media type."""
    from types import SimpleNamespace

    monkeypatch.setattr(core.ApiCommandDispatcher, 'call_dispatcher', lambda *args: {
        'outputType': 'image', 'image': SimpleNamespace(media=b'image-data', media_type='image/png'),
    })
    response = api_client.get('/api/test-key?cmd=show.getposter')
    assert response.content == b'image-data'
    assert response.headers['content-type'] == 'image/png'


def test_command_errors_preserve_v1_envelope(api_client, monkeypatch):
    """Existing integrations still receive the established fatal envelope."""
    def fail(*args):
        raise ValueError('broken command')

    monkeypatch.setattr(core.ApiCommandDispatcher, 'call_dispatcher', fail)
    response = api_client.get('/api/test-key?cmd=shows')
    assert response.status_code == 200
    assert response.json()['result'] == 'fatal'
    assert response.json()['data']['error_msg'] == 'broken command'


def test_command_context_is_per_request(monkeypatch):
    """Threadpool requests must not share client information via command classes."""
    class Command:
        def __init__(self, args, kwargs):
            pass

        def run(self):
            return {'ip': self.rh.remote_ip}

    monkeypatch.setitem(core.function_mapper, 'testcontext', Command)
    first = core.ApiCommandDispatcher('first-client')
    second = core.ApiCommandDispatcher('second-client')
    assert first.call_dispatcher((), {'cmd': 'testcontext'}) == {'ip': 'first-client'}
    assert second.call_dispatcher((), {'cmd': 'testcontext'}) == {'ip': 'second-client'}
    assert not hasattr(Command, 'rh')
