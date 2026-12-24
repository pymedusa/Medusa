# coding=utf-8
"""Tests for the Medusa requests sessions."""
from __future__ import unicode_literals

import logging

from medusa.session.core import IndexerSession, ProviderSession

import pytest

import requests

URL = 'https://api.example.test/series/1'


@pytest.mark.parametrize('error', [
    requests.exceptions.ConnectTimeout('connect timed out'),
    requests.exceptions.ConnectionError('Connection reset by peer'),
])
def test_indexer_session_warns_why_it_could_not_connect(requests_mock, caplog, error):
    requests_mock.get(URL, exc=error)

    with caplog.at_level(logging.DEBUG, logger='medusa.session.core'):
        response = IndexerSession().request('GET', URL)

    assert response is None
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert URL in message
    assert type(error).__name__ in message
    assert str(error) in message


def test_indexer_session_keeps_http_errors_quiet(requests_mock, caplog):
    requests_mock.get(URL, status_code=503)

    with caplog.at_level(logging.DEBUG, logger='medusa.session.core'):
        response = IndexerSession().request('GET', URL)

    assert response.status_code == 503
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]


def test_provider_session_connection_errors_stay_debug_messages(requests_mock, caplog):
    requests_mock.get(URL, exc=requests.exceptions.ConnectTimeout('connect timed out'))

    with caplog.at_level(logging.DEBUG, logger='medusa.session.core'):
        response = ProviderSession().request('GET', URL)

    assert response is None
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert any('connect timed out' in record.getMessage() for record in caplog.records)
