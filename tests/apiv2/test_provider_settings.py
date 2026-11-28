"""Exercise provider form persistence through the real API using isolated providers."""
from copy import deepcopy
from unittest.mock import Mock

from medusa import app
from medusa.providers.torrent.torrent_provider import TorrentProvider
from medusa.server.api.v2 import providers as provider_api

import pytest


@pytest.mark.anyio
async def test_provider_form_preserves_other_settings(http_client, create_url, auth_headers, monkeypatch):
    """Saving backlog enablement retains credentials and every other provider setting."""
    provider = TorrentProvider('Fixture provider')
    original = {
        'username': 'fixture-user', 'password': 'fixture-password',
        'api_key': 'fixture-api', 'search_mode': 'sponly', 'search_fallback': True,
        'enable_daily': True, 'enable_backlog': False, 'enable_manualsearch': True,
        'enable_search_delay': True, 'search_delay': 120, 'cat_ids': ['5040'],
        'custom_url': 'https://fixture.invalid/', 'minseed': 4, 'minleech': 2,
        'ratio': 2.5, 'digest': 'fixture-digest', 'hash': 'fixture-hash',
        'passkey': 'fixture-passkey', 'pin': 'fixture-pin', 'pid': 'fixture-pid',
        'confirmed': True, 'ranked': True, 'sorting': 'last', 'title_tag': 'name',
    }
    for name, value in original.items():
        setattr(provider, name, value)
    monkeypatch.setattr(provider_api, 'get_provider_class', lambda identifier: provider)
    save = Mock()
    monkeypatch.setattr(app, 'instance', Mock(save_config=save))
    # This is the full fetched config + edit contract used by ProviderEditor.
    payload = deepcopy(provider.to_json()['config'])
    payload['search']['backlog']['enabled'] = True
    response = await http_client.patch(create_url('/providers/fixture'), json=payload, **auth_headers)
    assert response.status_code == 200
    assert provider.enable_backlog is True
    for name, value in original.items():
        if name != 'enable_backlog':
            assert getattr(provider, name) == value, name
    save.assert_called_once_with()
