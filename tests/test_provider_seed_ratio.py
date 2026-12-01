# coding=utf-8
"""Regression tests for disabled provider ratios overriding torrent client defaults."""

import json
from types import SimpleNamespace

from configobj import ConfigObj

from medusa import app
from medusa.clients.torrent import generic
from medusa.clients.torrent.deluge import DelugeAPI
from medusa.clients.torrent.utorrent import UTorrentAPI
from medusa.config import load_provider_setting, save_provider_setting
from medusa.init.logconfig import standard_logger
from medusa.providers.torrent.torrent_provider import TorrentProvider
from medusa.server.api.v2.providers import ProvidersHandler

from mock import Mock

import pytest


@pytest.fixture
def deluge_client(monkeypatch, requests_mock):
    """Exercise submission and ratio requests without contacting a torrent client."""
    monkeypatch.setattr(DelugeAPI, '_get_auth', Mock(return_value=True))
    client = DelugeAPI(host='http://deluge.test:8112/', username='', password='')
    for method in ('_add_torrent_uri', '_set_torrent_state', '_set_torrent_label',
                   '_set_torrent_seed_time', '_set_torrent_path'):
        monkeypatch.setattr(client, method, Mock(return_value=True))
    requests_mock.post(client.url, json={'result': None, 'error': None})
    monkeypatch.setattr(generic, 'log', standard_logger('medusa.clients.torrent.generic'))
    return client


@pytest.mark.parametrize('handler_enabled', [False, True], ids=['handler-off', 'handler-on'])
@pytest.mark.parametrize('version', [(1, 3), (2, 0)], ids=['deluge1', 'deluge2'])
@pytest.mark.parametrize('reload_config', [False, True], ids=['before-restart', 'after-restart'])
@pytest.mark.parametrize('setting, ratio', [
    ('legacy', ''),
    ('missing', None),
    ('api', ''),
    ('api', -1),
    ('api', 0),
    ('api', 1.5),
], ids=['legacy-blank', 'missing', 'api-blank', 'disabled', 'zero', 'positive'])
def test_provider_ratio_submission(setting, ratio, reload_config, version, handler_enabled, deluge_client,
                                   requests_mock, monkeypatch, tmp_path, caplog):
    """Saving or reloading an unset ratio must not disable the client's seeding limit."""
    monkeypatch.setattr(app, '_USE_DOWNLOAD_HANDLER', handler_enabled)
    monkeypatch.setattr(app, 'TORRENT_SEED_RATIO', 2.0)
    provider = TorrentProvider('Ratio Test')
    if setting == 'api':
        ProvidersHandler._set_torrent_settings(provider, {'ratio': ratio})
    elif setting == 'legacy':
        provider.ratio = ratio

    if reload_config:
        config = ConfigObj()
        config.filename = str(tmp_path / 'config.ini')
        config['RATIO_TEST'] = {}
        if setting != 'missing':
            save_provider_setting(config, provider, 'ratio')
        config.write()
        provider = TorrentProvider('Ratio Test')
        load_provider_setting(ConfigObj(config.filename), provider, 'float', 'ratio', -1)

    deluge_client.version = version
    result = SimpleNamespace(
        provider=provider, hash='a' * 40, priority=0,
        url='magnet:?xt=urn:btih:' + 'a' * 40,
    )
    stored_ratio = provider.ratio

    assert deluge_client.send_torrent(result) is True
    deluge_client._add_torrent_uri.assert_called_once_with(result)
    assert provider.ratio == stored_ratio
    requests = [json.loads(request.text) for request in requests_mock.request_history]
    if ratio == 1.5:
        assert len(requests) == 2
        if version >= (2, 0):
            assert requests[0]['params'] == [result.hash, {'stop_at_ratio': True}]
            assert requests[1]['params'] == [result.hash, {'stop_ratio': 1.5}]
        else:
            assert requests[1]['method'] == 'core.set_torrent_stop_ratio'
            assert requests[1]['params'] == [result.hash, 1.5]
    else:
        assert requests == []
    assert 'Unable to set the ratio' not in caplog.text


@pytest.mark.parametrize('ratio', [None, '', -1, 0, 1.5])
def test_utorrent_ratio_submission(ratio, monkeypatch, requests_mock):
    """Skip unset ratios while preserving uTorrent's explicit zero and positive overrides."""
    monkeypatch.setattr(UTorrentAPI, '_get_auth', Mock(return_value=True))
    client = UTorrentAPI(host='http://utorrent.test:8080/', username='', password='')
    for method in ('_add_torrent_uri', '_set_torrent_state', '_set_torrent_label',
                   '_set_torrent_seed_time', '_set_torrent_path'):
        monkeypatch.setattr(client, method, Mock(return_value=True))
    requests_mock.get(client.url, json={})
    provider = TorrentProvider('Ratio Test')
    provider.ratio = ratio
    result = SimpleNamespace(
        provider=provider, hash='a' * 40, priority=0,
        url='magnet:?xt=urn:btih:' + 'a' * 40,
    )

    assert client.send_torrent(result) is True
    client._add_torrent_uri.assert_called_once_with(result)
    requests = requests_mock.request_history
    if ratio in (0, 1.5):
        assert len(requests) == 2
        assert requests[0].qs['s'] == ['seed_override']
        assert requests[0].qs['v'] == ['1']
        assert requests[1].qs['s'] == ['seed_ratio']
        assert float(requests[1].qs['v'][0]) == ratio * 10
    else:
        assert requests == []
