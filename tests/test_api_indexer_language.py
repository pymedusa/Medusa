# coding=utf-8
"""Regression tests for the language used by legacy API searches and imports."""

import os
from types import SimpleNamespace

from medusa import app
from medusa.indexers.api import indexerApi
from medusa.indexers.config import INDEXER_TVDBV2, indexerConfig, init_config
from medusa.queues import show_queue
from medusa.server.api.v1 import core

from mock.mock import MagicMock, Mock

import pytest


@pytest.fixture
def indexer_lookup(monkeypatch):
    """Keep real API parameter selection and replace only external indexer requests."""
    monkeypatch.setattr(app, 'INDEXER_DEFAULT_LANGUAGE', 'de')
    monkeypatch.setattr(app, 'CACHE_DIR', '')
    monkeypatch.setattr(app, 'PROXY_SETTING', '')
    monkeypatch.setitem(init_config, 'valid_languages', list(init_config['valid_languages']))

    def make_client(**options):
        data = {'id': 123, 'seriesname': 'Example ' + options['language'], 'firstaired': '2020-01-01'}
        client = MagicMock()
        client.__getitem__.side_effect = lambda key: SimpleNamespace(data=data) if isinstance(key, int) else [data]
        return client

    factory = Mock(side_effect=make_client)
    monkeypatch.setattr(indexerApi, 'indexer', factory)
    return factory


@pytest.mark.parametrize('default,requested,expected', [
    ('de', None, 'de'), ('de', 'de', 'de'), ('de', 'fr', 'fr'),
    ('de', 'en', 'en'), ('en', None, 'en'),
])
@pytest.mark.parametrize('lookup', ['id', 'name'])
@pytest.mark.parametrize('command', [core.CMD_SearchIndexers, core.CMD_SearchTVDB])
def test_search_uses_selected_language(indexer_lookup, monkeypatch, default, requested, expected, lookup, command):
    """Use configured defaults and explicit overrides for both ID and name searches."""
    monkeypatch.setattr(app, 'INDEXER_DEFAULT_LANGUAGE', default)
    params = {'tvdbid': 123 if lookup == 'id' else 0}
    if lookup == 'name':
        params['name'] = 'Example'
    if requested is not None:
        params['lang'] = requested

    response = command([], params).run()

    assert response['result'] == 'success'
    assert response['data']['results'][0]['name'] == 'Example ' + expected
    assert response['data']['langid'] == init_config['langabbv_to_id'][expected]
    indexer_lookup.assert_called_once()
    assert indexer_lookup.call_args.kwargs['language'] == expected
    # A per-request choice must not overwrite shared indexer defaults.
    assert all(config['api_params']['language'] == 'en' for config in indexerConfig.values())


@pytest.mark.parametrize('command,requested,expected', [
    (core.CMD_ShowAddExisting, None, 'de'),
    (core.CMD_ShowAddNew, None, 'de'),
    (core.CMD_ShowAddNew, 'de', 'de'),
    (core.CMD_ShowAddNew, 'fr', 'fr'),
    (core.CMD_ShowAddNew, 'en', 'en'),
])
def test_import_uses_same_language_for_lookup_and_queue(
        indexer_lookup, monkeypatch, tmp_path, command, requested, expected):
    """Localized show names and queued metadata language must agree when adding shows."""
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'ADD_SHOWS_WO_DIR', True)
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 0)
    queue = show_queue.ShowQueue.__new__(show_queue.ShowQueue)
    queue.add_item = Mock()
    queued_item = Mock()
    monkeypatch.setattr(show_queue, 'QueueItemAdd', queued_item)
    monkeypatch.setattr(app, 'show_queue_scheduler', SimpleNamespace(action=queue))
    params = {'tvdbid': 123, 'location': str(tmp_path)}
    if requested is not None:
        params['lang'] = requested

    response = command([], params).run()

    assert response['result'] == 'success'
    assert response['data']['name'] == 'Example ' + expected
    assert indexer_lookup.call_args.kwargs['language'] == expected
    queued_item.assert_called_once()
    assert queued_item.call_args.kwargs['lang'] == expected
    path = str(tmp_path) if command is core.CMD_ShowAddExisting else os.path.join(str(tmp_path), 'Example ' + expected)
    assert queued_item.call_args.args == (INDEXER_TVDBV2, 123, path)
    queue.add_item.assert_called_once_with(queued_item.return_value)
