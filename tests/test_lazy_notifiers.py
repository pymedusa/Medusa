"""Verify optional notification integrations are loaded only when used."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, notifiers

import pytest


@pytest.fixture
def lazy_notifier(monkeypatch):
    """Use a local notifier registry and a fake module without network access."""
    notifier = notifiers._LazyNotifier('test_notifier', 'test', 'USE_DISCORD')
    instance = Mock()
    factory = Mock(return_value=instance)
    importer = Mock(return_value=SimpleNamespace(Notifier=factory))
    monkeypatch.setattr(notifiers, 'test_notifier', notifier, raising=False)
    monkeypatch.setattr(notifiers, 'notifiers', [notifier])
    monkeypatch.setattr(notifiers.importlib, 'import_module', importer)
    monkeypatch.setattr(app, 'USE_DISCORD', False)
    return notifier, instance, importer, factory


@pytest.mark.parametrize('event,args', [
    ('notify_download', (object(),)),
    ('notify_subtitle_download', (object(), 'en')),
    ('notify_snatch', (SimpleNamespace(pretty_name_with_quality=lambda: 'Episode'),
                       SimpleNamespace(proper_tags=[], seeders=None, leechers=None,
                                       provider=SimpleNamespace(name='Provider')))),
    ('notify_git_update', ('version',)),
    ('notify_login', ('127.0.0.1',)),
])
def test_events_load_only_enabled_integrations(lazy_notifier, monkeypatch, event, args):
    """Honor settings changes on each event and retain a single loaded instance."""
    notifier, instance, importer, factory = lazy_notifier
    monkeypatch.setattr(app, 'NOTIFY_ON_LOGIN', True)
    monkeypatch.setattr(app, 'NOTIFY_ON_UPDATE', True)
    getattr(notifiers, event)(*args)
    importer.assert_not_called()
    monkeypatch.setattr(app, 'USE_DISCORD', True)
    getattr(notifiers, event)(*args)
    getattr(instance, event).assert_called_once()
    monkeypatch.setattr(app, 'USE_DISCORD', False)
    getattr(notifiers, event)(*args)
    getattr(instance, event).assert_called_once()
    monkeypatch.setattr(app, 'USE_DISCORD', True)
    getattr(notifiers, event)(*args)
    assert getattr(instance, event).call_count == 2
    factory.assert_called_once_with()
    assert notifier._instance is instance


def test_explicit_test_can_load_disabled_integration(lazy_notifier):
    """Allow the settings page to test an integration before enabling it."""
    notifier, instance, importer, factory = lazy_notifier
    notifier.test_notify('test-host')
    instance.test_notify.assert_called_once_with('test-host')
    importer.assert_called_once_with('.test', 'medusa.notifiers')
    factory.assert_called_once_with()


def test_concurrent_first_use_creates_one_notifier(lazy_notifier):
    """Share the initialized integration across worker threads."""
    notifier, instance, importer, factory = lazy_notifier
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: notifier.test_notify, range(32)))
    assert all(result is instance.test_notify for result in results)
    factory.assert_called_once_with()


def test_synology_import_preserves_public_handle(monkeypatch):
    """Do not expose a submodule instead of its notifier after first access."""
    notifier = notifiers._LazyNotifier('synology_notifier', 'synology_notifier', 'USE_SYNOLOGYNOTIFIER')
    monkeypatch.setattr(notifiers, 'synology_notifier', notifier)
    notifier.notify_login('127.0.0.1')  # This integration's login method is a no-op.
    assert notifiers.synology_notifier is notifier
    assert notifier._instance is not None


@pytest.mark.parametrize('event,setting', [
    ('notify_login', 'NOTIFY_ON_LOGIN'), ('notify_git_update', 'NOTIFY_ON_UPDATE'),
])
def test_disabled_event_does_not_load_enabled_integration(lazy_notifier, monkeypatch, event, setting):
    """Avoid loading integrations for events disabled globally."""
    monkeypatch.setattr(app, 'USE_DISCORD', True)
    monkeypatch.setattr(app, setting, False)
    getattr(notifiers, event)('value')
    lazy_notifier[2].assert_not_called()
