# coding=utf-8
"""Pushbullet destination selection and response handling."""
from medusa import app
from medusa.notifiers.pushbullet import Notifier

import pytest


@pytest.fixture
def notifier(monkeypatch):
    monkeypatch.setattr(app, 'USE_PUSHBULLET', True)
    monkeypatch.setattr(app, 'PUSHBULLET_API', 'test-token')
    monkeypatch.setattr(app, 'PUSHBULLET_DEVICE', 'saved-device')
    monkeypatch.setattr(app, 'PUSHBULLET_CHANNEL', 'medusa-news', raising=False)
    return Notifier()


@pytest.mark.parametrize('channel,device,target', [
    ('medusa-news', 'saved-device', {'channel_tag': 'medusa-news'}),
    ('', 'saved-device', {'device_iden': 'saved-device'}),
    ('', '', {}),
])
@pytest.mark.parametrize('link', [None, 'https://example.org/update'])
def test_destination(notifier, monkeypatch, requests_mock, channel, device, target, link):
    monkeypatch.setattr(app, 'PUSHBULLET_CHANNEL', channel)
    monkeypatch.setattr(app, 'PUSHBULLET_DEVICE', device)
    request = requests_mock.post(notifier.url + 'pushes', json={'iden': 'push-id'})
    result = notifier._sendPushbullet(event='Event', message='Message', link=link)
    expected = dict(target, title='Event', body='Message', type='link' if link else 'note')
    if link:
        expected['url'] = link
    assert request.last_request.json() == expected
    assert request.last_request.headers['Access-Token'] == 'test-token'
    assert result == {'success': True, 'error': ''}


@pytest.mark.parametrize('channel,device,target', [
    ('preview-channel', 'preview-device', {'channel_tag': 'preview-channel'}),
    ('', 'preview-device', {'device_iden': 'preview-device'}),
    ('', '', {}),
    (None, None, {'channel_tag': 'medusa-news'}),
])
def test_web_test_uses_selected_destination(notifier, monkeypatch, requests_mock, channel, device, target):
    from medusa import notifiers
    from medusa.server.web.home.handler import Home

    monkeypatch.setattr(notifiers, 'pushbullet_notifier', notifier)
    monkeypatch.setattr(app, 'USE_PUSHBULLET', False)
    request = requests_mock.post(notifier.url + 'pushes', json={'iden': 'push-id'})
    result = Home.testPushbullet('preview-token', device, channel)
    assert 'succeeded' in result
    assert request.last_request.json() == dict(
        target, title='Test', body='Testing Pushbullet settings from Medusa', type='note')
    assert request.last_request.headers['Access-Token'] == 'preview-token'
    assert app.PUSHBULLET_CHANNEL == 'medusa-news'


def test_disabled_notifier(notifier, monkeypatch, requests_mock):
    monkeypatch.setattr(app, 'USE_PUSHBULLET', False)
    assert notifier._sendPushbullet(event='Event', message='Message') is False
    assert not requests_mock.called


def test_channel_error_then_retry(notifier, requests_mock):
    request = requests_mock.post(notifier.url + 'pushes', [
        {'json': {'error': {'type': 'invalid_request', 'message': 'Channel not found.'}}, 'status_code': 400},
        {'json': {'iden': 'push-id'}},
    ])
    assert notifier._sendPushbullet(event='Event', message='Message') == {
        'success': False, 'error': 'Pushbullet notification failed: Channel not found.'}
    assert notifier._sendPushbullet(event='Event', message='Message') == {'success': True, 'error': ''}
    assert [r.json() for r in request.request_history] == [
        {'channel_tag': 'medusa-news', 'title': 'Event', 'body': 'Message', 'type': 'note'}
    ] * 2


def test_invalid_response(notifier, requests_mock):
    requests_mock.post(notifier.url + 'pushes', text='not JSON')
    assert notifier._sendPushbullet(event='Event', message='Message') == {
        'success': False, 'error': 'Pushbullet notification failed. Could not parse pushbullet response.'}
