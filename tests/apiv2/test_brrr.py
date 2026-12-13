# coding=utf-8
"""Exercise brrr settings and test delivery via authenticated API routes."""
import json

from medusa import app, notifiers
from medusa.server.api.v2 import config as config_api

from mock import Mock

import pytest


@pytest.mark.gen_test
async def test_brrr_settings_round_trip(http_client, create_url, auth_headers, monkeypatch, app_config):
    """Persist a config patch and return its values through the settings API."""
    settings = {'enabled': True, 'key': 'br_usr_test', 'notifyOnSnatch': True,
                'notifyOnDownload': True, 'notifyOnSubtitleDownload': False}
    for name in ('USE_BRRR', 'BRRR_KEY', 'BRRR_NOTIFY_ONSNATCH', 'BRRR_NOTIFY_ONDOWNLOAD', 'BRRR_NOTIFY_ONSUBTITLEDOWNLOAD'):
        app_config(name, getattr(app, name))
    app_config('WEB_PORT', 8081)
    instance = app_config('instance', Mock())
    monkeypatch.setattr(config_api.ws, 'Message', Mock())
    monkeypatch.setattr(config_api.DataGenerator, 'get_data', lambda section: {})
    response = await http_client.fetch(create_url('/config/main'), method='PATCH',
                                       body=json.dumps({'notifiers': {'brrr': settings}}), **auth_headers)
    assert response.code == 200
    instance.save_config.assert_called_once()
    assert config_api.DataGenerator.data_notifiers()['brrr'] == settings


@pytest.mark.gen_test
async def test_brrr_test_uses_post_body(http_client, create_url, auth_headers, monkeypatch):
    """Test unsaved settings without putting the secret into the URL."""
    send = Mock(return_value=True)
    monkeypatch.setattr(notifiers.brrr_notifier, 'test_notify', send)
    response = await http_client.fetch(create_url('/internal/testBrrr'), method='POST',
                                       body=json.dumps({'key': 'br_dev_test'}), **auth_headers)
    assert json.loads(response.body) == {'success': True}
    send.assert_called_once_with('br_dev_test')


@pytest.mark.parametrize('body', ['null', '{}', '{"key": 123}', 'invalid json'])
@pytest.mark.gen_test
async def test_brrr_test_rejects_invalid_settings(http_client, create_url, auth_headers, monkeypatch, body):
    """Invalid input must not send a notification or echo supplied credentials."""
    send = Mock()
    monkeypatch.setattr(notifiers.brrr_notifier, 'test_notify', send)
    response = await http_client.fetch(create_url('/internal/testBrrr'), method='POST',
                                       body=body, raise_error=False, **auth_headers)
    assert response.code == 400
    send.assert_not_called()


@pytest.mark.gen_test
async def test_brrr_test_rejects_get(http_client, create_url, auth_headers, monkeypatch):
    """Do not allow test delivery through a URL carrying credentials."""
    send = Mock()
    monkeypatch.setattr(notifiers.brrr_notifier, 'test_notify', send)
    response = await http_client.fetch(create_url('/internal/testBrrr'), raise_error=False, **auth_headers)
    assert response.code == 400
    send.assert_not_called()
