# coding=utf-8
"""Regression tests for disabled provider ratios overriding torrent client defaults."""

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


def submission_client(client_class, monkeypatch):
    """Run the real ratio setter while stubbing unrelated submission steps."""
    monkeypatch.setattr(client_class, '_get_auth', Mock(return_value=True))
    client = client_class(host='http://torrent.test/', username='', password='')
    for method in ('_add_torrent_uri', '_set_torrent_state', '_set_torrent_label',
                   '_set_torrent_seed_time', '_set_torrent_path'):
        monkeypatch.setattr(client, method, Mock(return_value=True))
    return client


def magnet_result(provider):
    """Build a search result with a known torrent hash."""
    info_hash = 'a' * 40
    return SimpleNamespace(provider=provider, hash=info_hash, priority=0,
                           url='magnet:?xt=urn:btih:' + info_hash)


@pytest.fixture
def deluge_client(monkeypatch, requests_mock):
    """Capture ratio requests sent to Deluge Web."""
    client = submission_client(DelugeAPI, monkeypatch)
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
    result = magnet_result(provider)
    stored_ratio = provider.ratio

    assert deluge_client.send_torrent(result) is True
    deluge_client._add_torrent_uri.assert_called_once_with(result)
    assert provider.ratio == stored_ratio
    requests = requests_mock.request_history
    if ratio == 1.5:
        assert len(requests) == 1
        rpc = requests[0].json()
        assert rpc['method'] == 'core.set_torrent_options'
        assert rpc['params'] == [[result.hash], {'stop_at_ratio': True, 'stop_ratio': ratio}]
    else:
        assert requests == []
    assert 'Unable to set the ratio' not in caplog.text


@pytest.mark.parametrize('response', [
    {'status_code': 401, 'text': 'Unauthorized'},
    {'json': {'result': None, 'error': {'message': 'Unknown torrent'}}},
], ids=['http-error', 'rpc-error'])
def test_deluge_ratio_failure(deluge_client, requests_mock, response):
    """Report a failed ratio update for both HTTP and Deluge errors."""
    requests_mock.post(deluge_client.url, **response)
    assert deluge_client._set_torrent_ratio(SimpleNamespace(hash='a' * 40, ratio=1.5)) is False


@pytest.mark.parametrize('ratio', [None, '', -1, 0, 1.5])
def test_utorrent_ratio_submission(ratio, monkeypatch, requests_mock):
    """Skip unset ratios while preserving uTorrent's explicit zero and positive overrides."""
    client = submission_client(UTorrentAPI, monkeypatch)
    requests_mock.get(client.url, json={})
    provider = TorrentProvider('Ratio Test')
    provider.ratio = ratio
    result = magnet_result(provider)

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
        assert result.ratio is None
        assert requests == []
