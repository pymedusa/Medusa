# coding=utf-8
"""BTN search construction and JSON-RPC failure handling."""
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

from medusa.providers.torrent.json import btn

import pytest


@pytest.mark.parametrize('mode,dated,expected', [
    ('Episode', False, ['S01E02']), ('Season', False, ['Season 1']),
    ('Episode', True, ['2026.12.02', 'S01E02']), ('Season', True, ['2026', 'Season 1']),
])
def test_btn_identifier_search_and_date_numbering_fallback(monkeypatch, mode, dated, expected):
    provider = btn.BTNProvider()
    monkeypatch.setattr(provider, '_get_tvdb_id', lambda: 42)
    series = SimpleNamespace(air_by_date=dated, sports=False)
    episode = SimpleNamespace(series=series, season=1, episode=2, airdate=date(2026, 12, 2))
    queries = provider._search_params(episode, mode)
    assert queries == [{'category': mode, 'name': name, 'tvdb': 42} for name in expected]


def test_btn_name_fallback_copies_aliases(monkeypatch):
    provider = btn.BTNProvider()
    monkeypatch.setattr(provider, '_get_tvdb_id', lambda: None)
    monkeypatch.setattr(btn.scene_exceptions, 'get_scene_exceptions', lambda series: [SimpleNamespace(title='Alternative')])
    series = SimpleNamespace(air_by_date=False, sports=False, name='Example')
    episode = SimpleNamespace(series=series, season=1, episode=2)
    assert provider._search_params(episode, 'Episode') == [
        {'category': 'Episode', 'name': 'S01E02', 'series': 'Example'},
        {'category': 'Episode', 'name': 'S01E02', 'series': 'Alternative'},
    ]
    assert provider._search_params(None, 'Episode') == []


@pytest.mark.parametrize('fields,expected', [
    ({'ReleaseName': 'Exact.Name', 'DownloadURL': r'https:\/\/example.test\/42'}, ('Exact.Name', 'https://example.test/42')),
    ({'Series': 'Example Show', 'GroupName': 'S01E02', 'Resolution': '720p', 'Source': 'HDTV',
     'Codec': 'x264', 'DownloadURL': 'url'}, ('Example.Show.S01E02.720p.HDTV.x264', 'url')),
    ({}, ('', None)),
])
def test_btn_title_fallback_and_escaped_url(fields, expected):
    assert btn.BTNProvider._process_title_and_url(fields) == expected


@pytest.mark.parametrize('error', [
    btn.jsonrpclib.jsonrpc.ProtocolError((-32001, 'Invalid API Key')),
    btn.jsonrpclib.jsonrpc.ProtocolError((-32002, 'Call Limit Exceeded')),
    btn.jsonrpclib.jsonrpc.ProtocolError('host', 502, 'Bad Gateway'),
    btn.jsonrpclib.jsonrpc.ProtocolError('reason'),
    OSError('Disconnected'), ValueError('Invalid JSON'),
])
def test_btn_rpc_errors_return_no_results(monkeypatch, error):
    provider = btn.BTNProvider()
    server = Mock()
    server.getTorrents.side_effect = error
    monkeypatch.setattr(btn.jsonrpclib, 'Server', lambda url: server)
    assert provider._api_call() == {}


def test_btn_rpc_arguments_and_rss_results(monkeypatch, app_config):
    app_config('CPU_PRESET', 'DISABLED')
    provider = btn.BTNProvider()
    provider.api_key = 'test-key'
    server = Mock()
    server.getTorrents.return_value = {'results': '1', 'torrents': {'42': {
        'ReleaseName': 'Example.S01E02', 'DownloadURL': 'https://example.test/42',
        'Seeders': 5, 'Leechers': 2, 'Size': 1024, 'Time': 1796212800,
    }}}
    monkeypatch.setattr(btn.jsonrpclib, 'Server', lambda url: server)
    monkeypatch.setattr(btn.time, 'sleep', lambda _: None)
    results = provider.search({'RSS': ['']})
    server.getTorrents.assert_called_once_with('test-key', {'age': '<=10800'}, 300, 0)
    assert results[0]['title'] == 'Example.S01E02'
    assert results[0]['size'] == 1024


def test_btn_missing_key_does_not_call_rpc(monkeypatch):
    server = Mock()
    monkeypatch.setattr(btn.jsonrpclib, 'Server', server)
    assert btn.BTNProvider().search({'RSS': ['']}) == []
    server.assert_not_called()


def test_btn_episode_then_rss_keeps_independent_rpc_search_parameters(monkeypatch, app_config):
    app_config('CPU_PRESET', 'DISABLED')
    provider = btn.BTNProvider()
    provider.api_key = 'test-key'
    series = SimpleNamespace(indexer=1, indexerid=42, air_by_date=False, sports=False)
    provider.series = series
    episode = SimpleNamespace(series=series, season=1, episode=2)
    server = Mock()
    server.getTorrents.return_value = {'results': '1', 'torrents': {'42': {
        'ReleaseName': 'Example.S01E02', 'DownloadURL': 'https://example.test/42',
        'Seeders': 5, 'Leechers': 2, 'Size': 1024, 'Time': 1796212800,
    }}}
    monkeypatch.setattr(btn.jsonrpclib, 'Server', lambda url: server)
    monkeypatch.setattr(btn.time, 'sleep', lambda _: None)
    results = provider.search({'Episode': ['Example'], 'RSS': ['']}, ep_obj=episode)
    assert len(results) == 2
    assert [call.args[1] for call in server.getTorrents.call_args_list] == [
        {'category': 'Episode', 'name': 'S01E02', 'tvdb': 42}, {'age': '<=10800'},
    ]


@pytest.mark.parametrize('response', [{}, {'results': '0', 'torrents': {}}])
def test_btn_empty_rpc_response_does_not_produce_a_release(response, monkeypatch, app_config):
    app_config('CPU_PRESET', 'DISABLED')
    provider = btn.BTNProvider()
    provider.api_key = 'test-key'
    server = Mock()
    server.getTorrents.return_value = response
    monkeypatch.setattr(btn.jsonrpclib, 'Server', lambda url: server)
    assert provider.search({'RSS': ['']}) == []
    server.getTorrents.assert_called_once()
