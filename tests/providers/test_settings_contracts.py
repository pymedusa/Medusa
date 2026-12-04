# coding=utf-8
"""Provider settings exposed to the UI must preserve configured values."""
import json

from medusa.providers import make_provider_list
from medusa.providers.nzb.newznab import NewznabProvider
from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider
from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest


FACTORIES = [type(p) for p in make_provider_list()] + [
    lambda: NewznabProvider('Custom NZB'), lambda: TorznabProvider('Custom Torznab'),
    lambda: TorrentRssProvider('Custom RSS'),
]
OPTIONS = {
    'username': ('username', 'test-user'), 'password': ('password', 'test-password'),
    'api_key': ('apikey', 'test-key'), 'passkey': ('passkey', 'test-passkey'),
    'custom_url': ('customUrl', 'https://mirror.test/'), 'minseed': ('minseed', 0),
    'minleech': ('minleech', 0), 'ratio': ('ratio', 0), 'client_ratio': ('clientRatio', 0),
    'hash': ('hash', 'test-hash'), 'digest': ('digest', 'test-digest'), 'pin': ('pin', '1234'),
    'pid': ('pid', '5678'), 'confirmed': ('confirmed', True), 'ranked': ('ranked', True),
    'sorting': ('sorting', 'seeders'), 'cat_ids': ('catIds', ['5030']), 'params': ('params', True),
    'title_tag': ('titleTag', 'release'),
}


@pytest.mark.parametrize('factory', FACTORIES, ids=lambda factory: factory.__name__)
def test_settings_serialization_preserves_provider_specific_options(factory, tmp_path, app_config):
    app_config('THEME_DATA_ROOT', str(tmp_path))
    provider = factory()
    expected = {}
    for attribute, (key, value) in OPTIONS.items():
        if hasattr(provider, attribute):
            setattr(provider, attribute, value)
            expected[key] = value
    provider.enabled = True
    provider.enable_daily, provider.enable_backlog, provider.enable_manualsearch = False, True, True
    provider.enable_search_delay, provider.search_delay = True, 17
    data = json.loads(json.dumps(provider.to_json()))
    assert data['name'] == provider.name
    assert data['config']['enabled'] is True
    assert {key: data['config'][key] for key in expected} == expected
    assert data['config']['search']['daily']['enabled'] is False
    assert data['config']['search']['backlog']['enabled'] is True
    assert data['config']['search']['manual']['enabled'] is True
    assert data['config']['search']['delay'] == {'enabled': True, 'duration': 17}
    assert data['url'] == data['config']['url'] == (expected.get('customUrl') or provider.url)
    assert data['type'] == provider.provider_type
    if hasattr(provider, 'required_cookies'):
        assert data['config']['cookies']['required'] == list(provider.required_cookies)


def test_migration_deduplicates_custom_providers_and_keeps_builtin_credentials():
    defaults = NewznabProvider._get_default_providers()
    builtin = defaults[0]
    custom = 'Custom|https://example.test/|key|5030|1|sponly|1|0|1|1'
    existing = builtin['name'] + '|https://old.test/|saved-key|5030|1|eponly|0|1|0|0'
    providers = NewznabProvider.get_providers_list('!!!'.join([custom, custom, existing]))
    assert len([p for p in providers if p.name == 'Custom']) == 1
    restored = next(p for p in providers if p.name == builtin['name'])
    assert restored.api_key == 'saved-key'
    assert restored.enabled is True
    assert restored.url == builtin['url']
    assert restored.default is True
    assert len(providers) == len(defaults) + 1


def test_save_provider_names_excludes_builtins(app_config):
    from medusa import app

    app_config('newznabProviderList', [NewznabProvider('Builtin', default=True), NewznabProvider('Custom')])
    app_config('NEWZNAB_PROVIDERS', [])
    NewznabProvider.save_newznab_providers()
    assert app.NEWZNAB_PROVIDERS == ['Custom']
