"""Opt-in tests against disposable Jellyfin and Emby servers; see docs/jellyfin.md."""
import json
import os

from medusa import app, post_processor
from medusa.notifiers.emby import Notifier as EmbyNotifier
from medusa.notifiers.jellyfin import Notifier

import pytest

from tests.test_episode_update_events import postprocessor_factory, recorded_events  # noqa: F401


@pytest.fixture
def media_servers(app_config):
    path = os.environ.get('MEDUSA_MEDIA_SERVER_TEST_CONFIG')
    if not path:
        pytest.skip('Set MEDUSA_MEDIA_SERVER_TEST_CONFIG to test disposable media servers')
    with open(path) as settings:
        servers = json.load(settings)
    app_config('SSL_VERIFY', True)
    app_config('SSL_CA_BUNDLE', servers['caBundle'])
    app_config('PROXY_OTHERS', False)
    return servers


@pytest.mark.parametrize('url_field', ['host', 'httpsHost'])
def test_live_jellyfin_connection_and_refresh(media_servers, app_config, url_field):
    server = media_servers['jellyfin']
    notifier = Notifier()
    assert notifier.test_connection(server[url_field], server['apiKey']) == (
        True, 'Connected to Jellyfin {0}. Authentication succeeded.'.format(server['version']))
    success, message = notifier.test_connection(server[url_field], 'invalid-medusa-test-key')
    assert not success and 'authentication' in message
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', server[url_field])
    app_config('JELLYFIN_APIKEY', server['apiKey'])
    assert notifier.update_library()


def test_live_emby_connection_and_updates(media_servers, app_config, create_tvshow):
    server = media_servers['emby']
    notifier = EmbyNotifier()
    app_config('USE_EMBY', True)
    app_config('EMBY_HOST', server['host'])
    app_config('EMBY_APIKEY', server['apiKey'])
    assert notifier.test_notify(server['host'], server['apiKey'])
    assert not notifier.test_notify(server['host'], 'invalid-medusa-test-key')
    assert notifier.update_library()
    assert notifier.update_library(create_tvshow(indexerid=12345, name='Medusa test series'))


def test_live_postprocessing_updates_both_servers(
        media_servers, app_config, recorded_events, postprocessor_factory, create_tvshow):
    """Real HTTP calls after file import, with parsing/database isolated by the shared fixture."""
    app_config('USE_JELLYFIN', True)
    app_config('JELLYFIN_HOST', media_servers['jellyfin']['httpsHost'])
    app_config('JELLYFIN_APIKEY', media_servers['jellyfin']['apiKey'])
    app_config('USE_EMBY', True)
    app_config('EMBY_HOST', media_servers['emby']['host'])
    app_config('EMBY_APIKEY', media_servers['emby']['apiKey'])
    post_processor.notifiers.jellyfin_notifier = Notifier()
    post_processor.notifiers.emby_notifier = EmbyNotifier()
    responses = []
    for notifier in (post_processor.notifiers.jellyfin_notifier, post_processor.notifiers.emby_notifier):
        notifier.session.hooks['response'].append(lambda response, **kwargs: responses.append(response))
    processor, episodes = postprocessor_factory(1)
    # The completion fixture isolates parsing; supply the real series identity
    # used by Emby's existing TVDB mapping without replacing its HTTP client.
    show = create_tvshow(indexerid=12345, name='Medusa test series')
    episodes[0].series.indexer = show.indexer
    episodes[0].series.indexerid = show.indexerid
    assert processor.process()
    assert episodes[0].location != processor.file_path
    with open(processor.file_path, 'rb') as source, open(episodes[0].location, 'rb') as destination:
        assert source.read() == destination.read()
    assert recorded_events[0][0][0] == 'commit'
    assert len(responses) == 2
    assert all(response.status_code == 204 for response in responses)
    assert any(response.url.endswith('/Library/Refresh') for response in responses)
    assert any('/emby/Library/Series/Updated?' in response.url for response in responses)
