# coding=utf-8
"""Regression tests for SABnzbd download submissions."""
from __future__ import unicode_literals

import datetime
import logging
import threading

from medusa import app, common
from medusa.clients.nzb import sab
from medusa.logger.adapters.style import BraceAdapter
from medusa.search import queue

from mock.mock import Mock

import pytest

from requests.exceptions import ConnectTimeout, ReadTimeout


@pytest.fixture(params=['nzb', 'nzbdata'])
def submission(request, monkeypatch):
    """Exercise URL submissions and multipart uploads using an isolated session."""
    monkeypatch.setattr(app, 'SAB_HOST', 'https://sab.example/')
    monkeypatch.setattr(app, 'SAB_APIKEY', 'test-secret')
    monkeypatch.setattr(app, 'SAB_USERNAME', '')
    monkeypatch.setattr(app, 'SAB_PASSWORD', '')
    monkeypatch.setattr(app, 'NZB_METHOD', 'sabnzbd')
    monkeypatch.setattr(app, 'ALLOW_HIGH_PRIORITY', False)
    monkeypatch.setattr(sab, 'session', sab.MedusaSession())
    result = Mock()
    result.name = 'Example.Show.S01E01'
    result.url = 'https://indexer.example/download/1'
    result.result_type = request.param
    result.extra_info = [b'<nzb/>'] if request.param == 'nzbdata' else []
    result.priority = 0
    result.proper_tags = []
    result.seeders = result.leechers = -1
    result.size = 1024
    result.series.is_anime = False
    result.series.indexerid = 123
    result.nzb_id = None
    episode = Mock(airdate=datetime.date.today(), status=common.WANTED)
    result.episodes = [episode]
    method = 'POST' if request.param == 'nzbdata' else 'GET'
    yield result, method
    sab.session.close()


@pytest.mark.parametrize('timeout', [ReadTimeout, ConnectTimeout])
def test_submission_timeout_finishes_unsuccessfully_without_retry(
        submission, timeout, requests_mock, monkeypatch, caplog):
    """An uncertain submission must not mark episodes snatched or submit again."""
    result, method = submission
    endpoint = requests_mock.register_uri(method, 'https://sab.example/api', exc=timeout('test-secret'))
    notification = Mock()
    history = Mock()
    monkeypatch.setattr(queue.ui.notifications, 'message', notification)
    monkeypatch.setattr(queue.history, 'log_snatch', history)
    monkeypatch.setattr(queue.ws, 'Message', Mock())
    # Other tests configure Medusa's logging tree without root propagation.
    monkeypatch.setattr(queue, 'log', BraceAdapter(logging.getLogger('test.sab_submission')))
    # QueueItem.finish renames the current thread when called outside its own thread.
    monkeypatch.setattr(threading.current_thread(), 'name', threading.current_thread().name)
    item = queue.SnatchQueueItem(result.series, result.episodes, result)

    with caplog.at_level(logging.WARNING):
        item.run()

    assert item.success is False
    assert item.inProgress is False
    assert item.to_json['success'] is False
    assert result.episodes[0].status == common.WANTED
    assert result.nzb_id is None
    history.assert_not_called()
    assert endpoint.call_count == 1
    notification.assert_called_once()
    title, message = notification.call_args[0]
    assert title == 'Download submission timed out'
    assert 'could not confirm whether the download was accepted' in message
    assert "Check SABnzbd's queue/history before retrying" in message
    assert message in caplog.text
    assert 'test-secret' not in message + caplog.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.parametrize('accepted', [True, False])
def test_submission_response_is_preserved(submission, accepted, requests_mock):
    """Successful IDs and explicit rejections retain their existing behavior."""
    result, method = submission
    response = {'status': True, 'nzo_ids': ['SABnzbd_nzo_123']} if accepted else {
        'status': False, 'error': 'API Key Incorrect'
    }
    endpoint = requests_mock.register_uri(method, 'https://sab.example/api', json=response)

    assert sab.send_nzb(result) == ('SABnzbd_nzo_123' if accepted else False)
    assert endpoint.call_count == 1


def test_unexpected_submission_error_is_not_reported_as_timeout(submission, requests_mock):
    """Other failures must retain their normal error handling."""
    result, method = submission
    endpoint = requests_mock.register_uri(method, 'https://sab.example/api', exc=ValueError('unexpected'))

    with pytest.raises(ValueError, match='unexpected'):
        sab.send_nzb(result)

    assert endpoint.call_count == 1
