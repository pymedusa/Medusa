# coding=utf-8
"""Verify REST account changes take effect through the settings API."""
import json

from dogpile.cache.api import NO_VALUE

from medusa import app, subtitles
from medusa.server.api.v2 import config as config_api

from mock.mock import Mock

import pytest

from subliminal.cache import region


@pytest.mark.parametrize('field,setting,value', [
    ('user', 'OPENSUBTITLESCOM_USER', 'new-user'),
    ('pass', 'OPENSUBTITLESCOM_PASS', 'new-password'),
    ('apiKey', 'OPENSUBTITLESCOM_APIKEY', 'new-api-key'),
    ('apiKey', 'OPENSUBTITLESCOM_APIKEY', ''),
])
@pytest.mark.gen_test
async def test_rest_account_patch_refreshes_cached_provider(
        http_client, create_url, auth_headers, app_config, monkeypatch, field, setting, value):
    """Partial PATCH keeps other credentials, discards old tokens and is readable by GET."""
    for key, initial in (
            ('OPENSUBTITLESCOM_USER', 'old-user'), ('OPENSUBTITLESCOM_PASS', 'old-password'),
            ('OPENSUBTITLESCOM_APIKEY', 'old-api-key'), ('OPENSUBTITLES_USER', 'legacy-user'),
            ('OPENSUBTITLES_PASS', 'legacy-password')):
        monkeypatch.setattr(app, key, initial, raising=False)
    app_config('WEB_PORT', 8081)
    app_config('SUBTITLES_SERVICES_LIST', ['opensubtitlescom'])
    app_config('SUBTITLES_SERVICES_ENABLED', [1])
    instance = app_config('instance', Mock())
    monkeypatch.setattr(config_api.ws, 'Message', Mock())
    monkeypatch.setattr(config_api.DataGenerator, 'get_data', lambda section: (
        config_api.DataGenerator.data_subtitles() if section == 'subtitles' else {}))
    subtitles.get_provider_pool.invalidate()
    old_pool = subtitles.get_provider_pool()
    old_provider = old_pool['opensubtitlescom']
    old_provider.token = 'old-account-token'
    region.set('oscom_token', 'old-account-token')
    body = {'subtitles': {'providerLogins': {'opensubtitlescom': {field: value}}}}
    new_pool = None
    try:
        response = await http_client.fetch(
            create_url('/config/main'), method='PATCH', body=json.dumps(body), **auth_headers)
        assert response.code == 200
        assert json.loads(response.body) == body
        assert getattr(app, setting) == value
        assert app.OPENSUBTITLES_USER == 'legacy-user'
        assert app.OPENSUBTITLES_PASS == 'legacy-password'
        instance.save_config.assert_called_once_with()
        assert region.get('oscom_token') is NO_VALUE
        new_pool = subtitles.get_provider_pool()
        assert new_pool is not old_pool
        new_provider = new_pool['opensubtitlescom']
        assert new_provider.token is None
        response = await http_client.fetch(create_url('/config/subtitles'), **auth_headers)
        expected = {'user': 'old-user', 'pass': 'old-password', 'apiKey': 'old-api-key'}
        expected[field] = value
        assert json.loads(response.body)['providerLogins']['opensubtitlescom'] == expected
    finally:
        old_pool.terminate()
        if new_pool is not None:
            new_pool.terminate()
        subtitles.get_provider_pool.invalidate()
        region.delete('oscom_token')
