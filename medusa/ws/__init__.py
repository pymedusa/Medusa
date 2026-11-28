# coding: utf-8
"""WebSocket module."""

from __future__ import unicode_literals

import json
import logging
import threading

from medusa.logger.adapters.style import BraceAdapter
from medusa.ws.handler import backlogged_msgs, broadcast, broadcast_lazy, clients, has_clients  # noqa: F401

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class Message(object):
    """Represents a WebSocket message."""

    def __init__(self, event, data):
        """
        Construct a new WebSocket message.

        :param event: A string representing the type of message (e.g. notification)
        :param data: A JSON-serializable object containing the message data.
        """
        self.event = event
        self.data = data
        self._data_factory = None
        self._payload_lock = threading.Lock()

    @classmethod
    def lazy(cls, event, data_factory):
        """Build an optional UI payload only when a subscriber will receive it."""
        message = cls(event, None)
        message._data_factory = data_factory
        return message

    @property
    def content(self):
        """Get the message content, resolving a lazy payload at most once."""
        with self._payload_lock:
            if self._data_factory is not None:
                self.data = self._data_factory()
                self._data_factory = None
        return {
            'event': self.event,
            'data': self.data
        }

    def json(self):
        """Return the message content as a JSON-serialized string."""
        try:
            return json.dumps(self.content)
        except TypeError as error:
            log.warning('Unhashable type encountered. Please report this warning to the developers.\n{error!r}', {
                'error': error,
                'exc_info': True
            })
            # Fall back to using the APIv2 default encoder. This is a safety measure.
            from medusa.server.api.v2.base import json_default_encoder
            return json.dumps(self.content, default=json_default_encoder)

    def push(self):
        """Publish once, releasing unneeded factory captures even without listeners."""
        try:
            return broadcast_lazy(self.json)
        finally:
            with self._payload_lock:
                self._data_factory = None
