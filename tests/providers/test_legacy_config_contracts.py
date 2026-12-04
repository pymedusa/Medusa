# coding=utf-8
"""Legacy Newznab settings must survive migration without losing flags."""
from medusa.providers.nzb.newznab import NewznabProvider

import pytest


@pytest.mark.parametrize('enabled', [False, True])
def test_newznab_config_roundtrip_preserves_categories_and_search_flags(enabled):
    provider = NewznabProvider('Example', 'https://example.test/', api_key='test-key', cat_ids=['5030', '5040'],
                               search_mode='sponly', search_fallback=True, enable_daily=False,
                               enable_backlog=True, enable_manualsearch=True)
    provider.enabled = enabled
    encoded = provider.config_string()
    assert encoded == 'Example|https://example.test/|test-key|5030,5040|{}|sponly|1|0|1|1'.format(int(enabled))
    restored = NewznabProvider._make_provider(encoded)
    assert restored.config_string() == encoded
    assert restored.cat_ids == ['5030', '5040']
    assert restored.enabled is enabled


@pytest.mark.parametrize('tail', ['', '|sponly', '|sponly|1'])
def test_legacy_short_configs_use_defaults_for_missing_options(tail):
    provider = NewznabProvider._make_provider('Example|https://example.test/|test-key|5030|1' + tail)
    assert provider.name == 'Example'
    assert provider.enabled is True
    assert provider.enable_daily is True
    assert provider.enable_backlog is False
    assert provider.enable_manualsearch is False
    assert provider.search_mode == ('sponly' if tail else 'eponly')
    assert provider.search_fallback is tail.endswith('|1')


@pytest.mark.parametrize('config', ['', 'invalid', 'Example|url|key|5030|bad|eponly|0|1|0|0',
                                    'Example|url|key|5030|1|eponly|bad|1|0|0',
                                    'Example|url|key|5030|1|eponly|0|1|0|0|extra'])
def test_malformed_config_is_skipped_without_crashing_migration(config):
    assert NewznabProvider._make_provider(config) is None
