# coding=utf-8
"""Base-provider and discovery contracts used by custom provider integrations."""
import importlib
import sys
from types import SimpleNamespace

from medusa import providers
from medusa.providers.generic_provider import GenericProvider
from medusa.providers.nzb.newznab import NewznabProvider
from medusa.providers.torrent import import_submodules

import pytest


def test_discovery_handles_empty_subpackages_without_losing_providers(tmp_path, monkeypatch):
    root = tmp_path / 'fixture_provider_package'
    (root / 'empty').mkdir(parents=True)
    (root / '__init__.py').write_text('')
    (root / 'empty' / '__init__.py').write_text('')
    (root / 'leaf.py').write_text('provider = object()')
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.import_module('fixture_provider_package')
    torrent = importlib.import_module('medusa.providers.torrent')
    monkeypatch.setattr(torrent, 'empty', None, raising=False)
    monkeypatch.setattr(torrent, 'leaf', None, raising=False)
    try:
        assert providers.import_providers('fixture_provider_package') == ['leaf']
        discovered = import_submodules('fixture_provider_package')
        assert set(discovered) == {'fixture_provider_package.empty', 'fixture_provider_package.leaf'}
        assert discovered['fixture_provider_package.leaf'].provider is not None
    finally:
        for name in list(sys.modules):
            if name.startswith('fixture_provider_package'):
                del sys.modules[name]


def test_base_provider_is_inert_until_implemented():
    provider = GenericProvider('Example')
    assert provider.is_active() is False
    assert provider.search({'Episode': ['Example S01E02']}) == []
    assert provider.seed_ratio is None
    assert str(provider) == provider.__unicode__() == 'Example (None)'
    assert provider._make_url(SimpleNamespace(name='Example', url='https://example.test/file')) == (
        ['https://example.test/file'], 'Example')
    # The base class supplies no format validation; concrete NZB/torrent providers override it.
    assert provider._verify_download('unused') is True


@pytest.mark.parametrize('value', [None, ''])
def test_missing_provider_name_has_no_generated_identifier(value):
    assert GenericProvider.make_id(value) == ''


def test_custom_provider_auth_fields_survive_ui_serialization(tmp_path, app_config):
    app_config('THEME_DATA_ROOT', str(tmp_path))
    provider = GenericProvider('Custom')
    provider.hash, provider.digest = 'custom-hash', 'custom-digest'
    data = provider.to_json()
    assert data['config']['hash'] == 'custom-hash'
    assert data['config']['digest'] == 'custom-digest'


@pytest.mark.parametrize('url', ['', 'apikey=secret'])
def test_newznab_identifier_never_discards_entire_original_url(url):
    assert NewznabProvider._get_identifier(SimpleNamespace(url=url)) == url


def test_cookie_provider_without_required_fields_preserves_cookie_values():
    provider = GenericProvider('Custom')
    provider.enable_cookies = True
    provider.required_cookies = ()
    provider.cookies = 'session=abc=='
    assert provider.add_cookies_from_ui()['result'] is True
    assert provider.session.cookies.get_dict() == {'session': 'abc=='}


def test_invalid_magnet_file_cannot_report_success(tmp_path):
    from medusa.providers.torrent.torrent_provider import TorrentProvider

    provider = TorrentProvider('Example')
    result = SimpleNamespace(name='Example', url='magnet:?xt=urn:btih:invalid')
    assert provider.create_magnet(str(tmp_path / 'Example'), result) is False


def test_legacy_newznab_torrent_response_is_not_accepted_as_nzb(tmp_path, app_config, requests_mock):
    from medusa.providers.nzb.nzb_provider import NZBProvider

    nzb_dir, torrent_dir = tmp_path / 'nzb', tmp_path / 'torrent'
    nzb_dir.mkdir()
    torrent_dir.mkdir()
    app_config('NZB_DIR', str(nzb_dir))
    app_config('TORRENT_DIR', str(torrent_dir))
    app_config('SYS_ENCODING', 'UTF-8')
    provider = NZBProvider('Legacy')
    result = SimpleNamespace(provider=provider, name='Example', url='https://example.test/file.torrent')
    requests_mock.get(result.url, content=b'd4:infod4:name7:Exampleee')
    assert provider.download_result(result) is False
    assert not list(nzb_dir.iterdir())
    assert not list(torrent_dir.iterdir())
