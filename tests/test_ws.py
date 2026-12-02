# coding=utf-8
"""Tests for medusa/ws/*.py."""
from __future__ import unicode_literals

import json

from medusa import ws

import pytest


@pytest.mark.parametrize('p', [
    {  # p0
        'event': 'notification',
        'data': {
            'title': 'Medusa',
            'body': 'Welcome',
            'type': 'notice',
            'hash': 1234
        }
    },
])
def test_message_class(p):
    # Given
    event = p['event']
    data = p['data']
    expected = {
        'event': event,
        'data': data
    }

    # When
    msg = ws.Message(event, data)

    # Then
    assert expected == msg.content
    assert json.dumps(expected) == msg.json()


def test_no_subscribers_skips_json_and_lazy_payload(monkeypatch):
    """Offline updates do not build model payloads or call the JSON encoder."""
    from unittest.mock import Mock
    from medusa.ws import handler

    monkeypatch.setattr(handler, 'clients', [])
    payload = Mock(side_effect=AssertionError('Unnecessary payload generation'))
    encode = Mock(side_effect=AssertionError('Unnecessary JSON encoding'))
    monkeypatch.setattr(ws.json, 'dumps', encode)
    assert not ws.Message.lazy('episodeUpdated', payload).push()
    assert not ws.Message('notification', {'body': 'unused'}).push()
    payload.assert_not_called()
    encode.assert_not_called()
    assert not ws.has_clients()


def test_closed_subscribers_do_not_trigger_payload_generation(monkeypatch):
    """Overflowed or disconnected clients are excluded before producing data."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from medusa.ws import handler

    monkeypatch.setattr(handler, 'clients', [SimpleNamespace(closed=True)])
    payload = Mock()
    assert not ws.Message.lazy('episodeUpdated', payload).push()
    payload.assert_not_called()
    assert not ws.has_clients()




@pytest.mark.parametrize('connected', [False, True])
def test_lazy_push_releases_factory_captures(monkeypatch, connected):
    """Neither an idle message nor the outgoing queue retains its operation object."""
    import gc
    import weakref
    from types import SimpleNamespace
    from medusa.ws import handler

    class Operation:
        """Represent a large queue operation captured by an event factory."""

    sent = []
    subscribers = [SimpleNamespace(closed=False, enqueue_message=sent.append)] if connected else []
    monkeypatch.setattr(handler, 'clients', subscribers)
    operation = Operation()
    reference = weakref.ref(operation)
    message = ws.Message.lazy('update', lambda operation=operation: {'type': type(operation).__name__})
    del operation
    assert reference() is not None
    message.push()
    gc.collect()
    assert reference() is None
    assert message._data_factory is None
    assert len(sent) == int(connected)
    if connected:
        assert json.loads(sent[0]) == {'event': 'update', 'data': {'type': 'Operation'}}
