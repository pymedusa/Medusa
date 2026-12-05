"""Jellyfin configuration and notification routes."""
import json

from configobj import ConfigObj
from medusa import app
from medusa.__main__ import Application
from medusa.config import check_setting_int, check_setting_str

from mock.mock import Mock
import pytest

from tests.notifiers.test_jellyfin import INFO


@pytest.mark.gen_test
async def test_unsaved_connection_settings(http_client, create_url, auth_headers, requests_mock, app_config):
    app_config('JELLYFIN_HOST', 'http://saved')
    app_config('JELLYFIN_APIKEY', 'saved-key')
    app_config('USE_JELLYFIN', False)
    requests_mock.get('https://unsaved/base/System/Info', json=INFO)
    response = await http_client.fetch(create_url('/notifications/jellyfin/test'), method='POST',
                                       body=json.dumps({'host': 'https://unsaved/base', 'apiKey': 'unsaved-key'}), **auth_headers)
    assert response.code == 200
    assert json.loads(response.body) == {'success': True, 'message': 'Connected to Jellyfin 12.4.0. Authentication succeeded.'}
    assert requests_mock.last_request.headers['Authorization'].endswith('Token="unsaved-key"')
    assert len(requests_mock.request_history) == 1
    assert app.JELLYFIN_HOST == 'http://saved' and app.JELLYFIN_APIKEY == 'saved-key'
    assert app.USE_JELLYFIN is False


@pytest.mark.parametrize('body', ['null', '[]', 'invalid'])
@pytest.mark.gen_test
async def test_invalid_test_payload(http_client, create_url, auth_headers, requests_mock, body):
    response = await http_client.fetch(create_url('/notifications/jellyfin/test'), method='POST',
                                       body=body, raise_error=False, **auth_headers)
    assert response.code == 400
    assert not requests_mock.called


@pytest.mark.parametrize('enabled, status, expected', [(False, 204, 400), (True, 204, 201), (True, 401, 502), (True, 404, 502)])
@pytest.mark.gen_test
async def test_manual_refresh(http_client, create_url, auth_headers, requests_mock, app_config, enabled, status, expected):
    app_config('USE_JELLYFIN', enabled)
    app_config('JELLYFIN_HOST', 'https://media/jellyfin')
    app_config('JELLYFIN_APIKEY', 'key')
    requests_mock.post('https://media/jellyfin/Library/Refresh', status_code=status)
    response = await http_client.fetch(create_url('/notifications/jellyfin/update'), method='POST',
                                       body='', raise_error=False, **auth_headers)
    assert response.code == expected
    assert requests_mock.call_count == int(enabled)


@pytest.mark.gen_test
async def test_config_patch_and_read(http_client, create_url, auth_headers, app_config):
    app_config('USE_JELLYFIN', False)
    app_config('JELLYFIN_HOST', '')
    app_config('JELLYFIN_APIKEY', '')
    app_config('instance', Mock())
    settings = {'enabled': True, 'host': 'https://media/base', 'apiKey': 'test-key'}
    app_config('WEB_PORT', 8081)
    response = await http_client.fetch(create_url('/config/main'), method='PATCH',
                                       body=json.dumps({'notifiers': {'jellyfin': settings}}), **auth_headers)
    assert response.code == 200
    assert (app.USE_JELLYFIN, app.JELLYFIN_HOST, app.JELLYFIN_APIKEY) == (True, settings['host'], settings['apiKey'])
    response = await http_client.fetch(create_url('/config/notifiers'), **auth_headers)
    assert json.loads(response.body)['jellyfin'] == settings


def test_settings_saved_to_disk(tmp_path, app_config):
    path = str(tmp_path / 'config.ini')
    app_config('CONFIG_FILE', path)
    # The full writer expects numeric options populated by application startup.
    for name in (
        'BACKLOG_FREQUENCY', 'BACKUP_CACHE_DB', 'BACKUP_CACHE_FILES', 'CACHE_TRIMMING',
        'COMING_EPS_MISSED_RANGE', 'DAILYSEARCH_FREQUENCY', 'DOWNLOAD_HANDLER_FREQUENCY',
        'EP_DEFAULT_DELETED_STATUS', 'INDEXER_DEFAULT', 'INDEXER_TIMEOUT', 'MAX_CACHE_AGE',
        'NAMING_ANIME', 'PLEX_SERVER_HTTPS', 'QUALITY_DEFAULT', 'RECOMMENDED_SHOW_UPDATE_HOUR',
        'SELECTED_ROOT', 'SHOWUPDATE_HOUR', 'SLACK_NOTIFY_DOWNLOAD', 'SLACK_NOTIFY_SNATCH',
        'SLACK_NOTIFY_SUBTITLEDOWNLOAD', 'STATUS_DEFAULT', 'STATUS_DEFAULT_AFTER',
        'TORRENT_SEED_RATIO', 'TORRENT_SEED_TIME', 'TRAKT_DEFAULT_INDEXER', 'TRAKT_METHOD_ADD',
        'TRAKT_TIMEOUT', 'UPDATE_FREQUENCY', 'USENET_RETENTION', 'WEB_IPV6', 'WEB_LOG',
    ):
        target = '_' + name if isinstance(getattr(type(app), name, None), property) else name
        app_config(target, 0)
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', 'https://media/jellyfin')
    app_config('JELLYFIN_APIKEY', 'test-key')
    Application.save_config()
    saved = ConfigObj(path, encoding='UTF-8')
    assert check_setting_int(saved, 'Jellyfin', 'use_jellyfin', 0) == 1
    assert check_setting_str(saved, 'Jellyfin', 'jellyfin_host', '') == 'https://media/jellyfin'
    assert check_setting_str(saved, 'Jellyfin', 'jellyfin_apikey', '') == 'test-key'
