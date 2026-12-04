# coding=utf-8
"""Provider setup, session reuse, and transport failures at public boundaries."""
from importlib import import_module
from types import SimpleNamespace

from medusa.providers.generic_provider import GenericProvider
from medusa.providers.nzb.newznab import NewznabProvider
from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider
from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest


@pytest.mark.parametrize('name,cookies', [
    ('abnormal', {'session': 'valid'}), ('avistaz', {'pass': 'valid'}), ('cinemaz', {'pass': 'valid'}),
    ('morethantv', {'session': 'valid'}), ('speedcd', {'session': 'valid'}), ('hdspace', {'pass': 'valid'}),
    ('hebits', {'uid': '42'}), ('animetorrents', {'XTZ_USERNAME': 'user', 'XTZ_PASSWORD': 'token', 'XTZUID': '42'}),
    ('elitetracker', {'uid': '42', 'pass': 'token', 'session': 'valid', 'other': 'valid'}),
    ('tvchaosuk', {'uid': '42', 'pass': 'token', 'session': 'valid', 'other': 'valid'}),
])
def test_existing_session_does_not_resubmit_password(name, cookies, requests_mock):
    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    provider.session.cookies.update(cookies)
    assert provider.login() is True
    assert provider.session.cookies.get_dict() == cookies
    assert not requests_mock.called


@pytest.mark.parametrize('factory', [NewznabProvider, TorznabProvider, TorrentRssProvider])
def test_custom_icon_takes_precedence_over_manager_fallback(factory, tmp_path, app_config):
    app_config('THEME_DATA_ROOT', str(tmp_path))
    provider = factory('Example')
    provider.manager = 'prowlarr'
    assert provider.image_name() == ('torrentrss.png' if factory is TorrentRssProvider else 'prowlarr.png')
    directory = tmp_path / 'assets' / 'img' / 'providers'
    directory.mkdir(parents=True)
    (directory / 'example.png').write_bytes(b'icon')
    assert provider.image_name() == 'example.png'


@pytest.mark.parametrize('factory', [TorznabProvider, TorrentRssProvider])
def test_custom_provider_factory_preserves_names_and_isolates_sessions(factory):
    providers = factory.get_providers_list(['First', 'Second'])
    assert [p.name for p in providers] == ['First', 'Second']
    providers[0].session.cookies.set('session', 'first')
    assert providers[1].session.cookies.get_dict() == {}
    assert factory.get_providers_list([]) == []


def test_newznab_factory_keeps_defaults_and_custom_instances_separate():
    providers = NewznabProvider.get_newznab_providers(['Custom'])
    defaults = NewznabProvider._get_default_providers()
    assert [p.name for p in providers] == [p['name'] for p in defaults] + ['Custom']
    assert all(p.default for p in providers[:-1])
    assert not providers[-1].default


def test_rss_configuration_roundtrip_preserves_search_and_cookie_settings():
    provider = TorrentRssProvider('Example', 'https://feed.test/', cookies='uid=42; pass=token', title_tag='release',
                                  search_mode='sponly', search_fallback=True, enable_daily=True,
                                  enable_backlog=False, enable_manualsearch=True)
    provider.enabled = True
    assert provider.config_string() == 'Example|https://feed.test|uid=42; pass=token|release|1|sponly|1|1|1|0'


def test_rss_feed_transport_error_returns_diagnostic(monkeypatch):
    provider = TorrentRssProvider('Example', 'https://feed.test')

    def unavailable():
        raise OSError('feed unavailable')

    monkeypatch.setattr(provider.cache, '_get_rss_data', unavailable)
    result = provider.validate_rss()
    assert result['result'] is False
    assert 'feed unavailable' in result['message']


def test_generic_content_wrapper_passes_query_and_returns_bytes(requests_mock):
    provider = GenericProvider('Example')
    endpoint = requests_mock.get('https://example.test/download?id=42', content=b'payload')
    assert provider.get_content('https://example.test/download', params={'id': 42}, timeout=2) == b'payload'
    assert endpoint.call_count == 1


def test_disabled_cookie_support_cannot_change_session():
    provider = GenericProvider('Example')
    provider.enable_cookies = False
    provider.cookies = 'uid=42'
    assert provider.add_cookies_from_ui()['result'] is False
    assert not provider.session.cookies


def test_missing_required_cookie_configuration_fails_closed():
    provider = GenericProvider('Example')
    provider.session.cookies.set('unrelated', 'value')
    assert provider.check_required_cookies() is False


@pytest.mark.parametrize('body,status', [('', 200), ('Unavailable', 503)])
def test_binsearch_failed_alias_request_does_not_create_results(requests_mock, body, status):
    from medusa.providers.nzb.binsearch import BinSearchProvider
    from requests_mock import ANY

    requests_mock.get(ANY, text=body, status_code=status)
    assert BinSearchProvider().search({'Episode': ['Example S01E02']}) == []


@pytest.mark.parametrize('name', ['privatehd', 'theoldschool'])
def test_json_empty_result_page_is_not_an_error(name, monkeypatch, requests_mock):
    from requests_mock import ANY

    provider = type(import_module('medusa.providers.torrent.json.' + name).provider)()
    monkeypatch.setattr(provider, 'login', lambda: True)
    requests_mock.get(ANY, json={'data': []})
    assert provider.search({'Episode': ['Example S01E02']}) == []
    assert requests_mock.call_count == 1


def test_rarbg_refresh_failure_prevents_search(monkeypatch, requests_mock):
    from medusa.providers.torrent.json.rarbg import RarbgProvider

    provider = RarbgProvider()
    attempts = iter([True, False])
    monkeypatch.setattr(provider, 'login', lambda: next(attempts))
    assert provider.search({'RSS': ['']}) == []
    assert not requests_mock.called


@pytest.mark.parametrize('url', ['', None])
def test_generic_missing_download_url_is_not_sent(url, requests_mock):
    provider = GenericProvider('Example')
    assert provider._make_url(SimpleNamespace(url=url)) == ([], '')
    assert not requests_mock.called


@pytest.mark.parametrize('name', ['avistaz', 'cinemaz', 'hdspace'])
def test_empty_pass_cookie_cannot_bypass_failed_login(name, requests_mock):
    from requests_mock import ANY

    provider = type(import_module('medusa.providers.torrent.html.' + name).provider)()
    provider.session.cookies.set('pass', '')
    requests_mock.register_uri(ANY, ANY, status_code=503)
    assert provider.login() is False
    assert requests_mock.called


@pytest.mark.parametrize('status', [200, 503])
def test_torznab_without_redirect_preserves_download_url(status, requests_mock, tmp_path, app_config):
    app_config('TORRENT_DIR', str(tmp_path))
    provider = TorznabProvider('Example')
    result = SimpleNamespace(name='Example', url='https://example.test/download/42')
    requests_mock.get(result.url, status_code=status)
    urls, filename = provider._make_url(result)
    assert urls == [result.url]
    assert filename == str(tmp_path / 'Example')
    assert all(request.url == result.url for request in requests_mock.request_history)


def test_generic_missing_metadata_remains_unknown_in_result():
    provider = GenericProvider('Example')
    result = provider.get_result(None, item={})
    assert result.name == result.url == ''
    assert result.size == result.seeders == result.leechers == -1
    assert result.pubdate is None


def test_failed_download_login_never_contacts_download_host(monkeypatch, requests_mock):
    provider = GenericProvider('Example')
    monkeypatch.setattr(provider, 'login', lambda: False)
    result = SimpleNamespace(name='Example', url='https://example.test/download/42')
    assert provider.download_result(result) is False
    assert not requests_mock.called
