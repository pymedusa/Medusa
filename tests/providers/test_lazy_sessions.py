"""Verify provider session allocation preserves settings and HTTP state."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from medusa.common import USER_AGENT
from medusa.providers import generic_provider
from medusa.providers.generic_provider import GenericProvider
from medusa.providers.torrent.html.thepiratebay import ThePirateBayProvider
from medusa.providers.torrent.json.danishbits import DanishbitsProvider

import pytest


@pytest.mark.parametrize('provider_class', [ThePirateBayProvider, DanishbitsProvider])
def test_provider_settings_do_not_create_session(provider_class):
    """Read the settings catalogue without allocating HTTP clients."""
    provider = provider_class()
    assert provider._session is None
    settings = provider.to_json()
    assert settings['headers']['User-Agent'] == USER_AGENT
    assert provider._session is None
    session = provider.session
    assert session.headers['User-Agent'] == provider._session_headers['User-Agent']
    session.cookies.set('token', 'test-value')
    assert provider.session is session
    assert provider.session.cookies.get('token') == 'test-value'
    session.close()


def test_concurrent_first_use_creates_one_session(monkeypatch):
    """Use one connection pool even when workers first access it concurrently."""
    factory = Mock(return_value=Mock(headers={}))
    monkeypatch.setattr(generic_provider, 'ProviderSession', factory)
    provider = GenericProvider('Test')
    with ThreadPoolExecutor(max_workers=8) as pool:
        sessions = list(pool.map(lambda _: provider.session, range(32)))
    assert all(session is sessions[0] for session in sessions)
    factory.assert_called_once_with(cloudflare=True)
    assert sessions[0].headers['User-Agent'] == USER_AGENT


def test_session_replacement_remains_supported():
    """Keep compatibility with providers constructed without the base initializer."""
    provider = object.__new__(GenericProvider)
    replacement = object()
    provider.session = replacement
    assert provider.session is replacement
