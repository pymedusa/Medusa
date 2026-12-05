# coding=utf-8
"""Exercise Medusa's OpenSubtitles.com integration without a live account."""
from types import SimpleNamespace

from medusa import app, subtitles

import pytest

import requests_mock

from subliminal.cache import region
from subliminal.exceptions import AuthenticationError


@pytest.fixture
def rest_settings(monkeypatch):
    """Keep fake REST credentials separate from a legacy account."""
    settings = {
        'OPENSUBTITLES_USER': 'legacy-user',
        'OPENSUBTITLES_PASS': 'legacy-password',
        'OPENSUBTITLESCOM_USER': 'rest-user',
        'OPENSUBTITLESCOM_PASS': 'rest-password',
        'OPENSUBTITLESCOM_APIKEY': 'test-api-key',
        'SUBTITLES_SERVICES_LIST': ['opensubtitlescom', 'opensubtitlescomvip'],
        'SUBTITLES_SERVICES_ENABLED': [1, 1],
    }
    for key, value in settings.items():
        monkeypatch.setattr(app, key, value, raising=False)
    subtitles.get_provider_pool.invalidate()
    region.delete('oscom_token')
    yield
    subtitles.get_provider_pool.invalidate()
    region.delete('oscom_token')


@pytest.mark.parametrize('name', ['opensubtitlescom', 'opensubtitlescomvip'])
@pytest.mark.parametrize('api_key', ['', 'custom-test-key'])
def test_rest_provider_receives_separate_credentials(rest_settings, monkeypatch, name, api_key):
    """The real provider pool must forward REST settings to both REST providers."""
    monkeypatch.setattr(app, 'OPENSUBTITLESCOM_APIKEY', api_key)
    pool = subtitles.get_provider_pool()
    provider = pool[name]
    try:
        assert provider.username == 'rest-user'
        assert provider.password == 'rest-password'
        assert provider.session.headers['Api-Key']
        if api_key:
            assert provider.session.headers['Api-Key'] == api_key
        assert pool.provider_configs['opensubtitles'] == {
            'username': 'legacy-user', 'password': 'legacy-password',
        }
    finally:
        pool.terminate()


@pytest.mark.parametrize('name', ['opensubtitlescom', 'opensubtitlescomvip'])
def test_rest_download_authenticates_with_configured_account(rest_settings, name):
    """Exercise the real REST login and download through Medusa's provider pool."""
    pool = subtitles.get_provider_pool()
    provider = pool[name]
    subtitle = SimpleNamespace(file_id=123, file_name='episode.srt', content=None)
    content = b'1\r\n00:00:01,000 --> 00:00:02,000\r\nExample\r\n'
    try:
        with requests_mock.Mocker() as http:
            login = http.post(provider.server_url + 'login', json={'token': 'test-bearer-token'})
            download = http.post(provider.server_url + 'download', json={
                'link': 'https://download.example/subtitle.srt', 'remaining': 5,
            })
            http.get('https://download.example/subtitle.srt', content=content)
            provider.download_subtitle(subtitle)
            assert login.last_request.json() == {'username': 'rest-user', 'password': 'rest-password'}
            assert login.last_request.headers['Api-Key'] == 'test-api-key'
            assert download.last_request.headers['Authorization'] == 'Bearer test-bearer-token'
            assert download.last_request.json()['file_id'] == 123
            assert subtitle.content == content.replace(b'\r\n', b'\n')
            assert login.call_count == 1
    finally:
        pool.terminate()


@pytest.mark.parametrize('name', ['opensubtitlescom', 'opensubtitlescomvip'])
def test_rejected_rest_login_does_not_download(rest_settings, name):
    """Rejected credentials must not trigger a download or a legacy API fallback."""
    pool = subtitles.get_provider_pool()
    provider = pool[name]
    try:
        with requests_mock.Mocker() as http:
            login = http.post(provider.server_url + 'login', status_code=401, reason='Unauthorized')
            with pytest.raises(AuthenticationError):
                provider.download_subtitle(SimpleNamespace(file_id=123, file_name='episode.srt', content=None))
            assert login.call_count == 1
            assert len(http.request_history) == 1
    finally:
        pool.terminate()


@pytest.mark.parametrize('name', ['opensubtitlescom', 'opensubtitlescomvip'])
def test_missing_rest_credentials_do_not_use_legacy_account(rest_settings, monkeypatch, name):
    """Selecting REST must never send saved .org credentials to .com."""
    monkeypatch.setattr(app, 'OPENSUBTITLESCOM_USER', '')
    monkeypatch.setattr(app, 'OPENSUBTITLESCOM_PASS', '')
    pool = subtitles.get_provider_pool()
    provider = pool[name]
    try:
        with requests_mock.Mocker() as http:
            with pytest.raises(AuthenticationError):
                provider.download_subtitle(None)
            assert not http.called
            assert not provider.username
            assert not provider.password
    finally:
        pool.terminate()


@pytest.mark.parametrize('name', ['opensubtitlescom', 'opensubtitlescomvip'])
def test_rest_provider_has_website_and_bundled_icon(rest_settings, name):
    """Provider discovery must link to the service and an existing theme icon."""
    from pathlib import Path

    service = next(item for item in subtitles.sorted_service_list() if item['name'] == name)
    assert service['url'] == 'https://www.opensubtitles.com'
    root = Path(__file__).resolve().parents[1]
    for theme in ('light', 'dark'):
        assert (root / 'themes' / theme / 'assets' / 'img' / 'subtitles' / service['image']).is_file()
