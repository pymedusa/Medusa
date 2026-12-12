# coding=utf-8
"""Regression tests for the language used by legacy API searches and imports."""

from types import SimpleNamespace

from medusa import app
from medusa.indexers.api import indexerApi
from medusa.indexers.config import INDEXER_TVDBV2, indexerConfig, init_config
from medusa.indexers.exceptions import IndexerShowNotFoundInLanguage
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

    def make_client(**options):
        data = {'id': 123, 'seriesname': 'Example ' + options['language'], 'firstaired': '2020-01-01'}
        return {123: SimpleNamespace(data=data), 'Example': [data]}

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
    id_param = 'tvdbid' if command is core.CMD_SearchTVDB else 'indexerid'
    params = {id_param: 123} if lookup == 'id' else {'name': 'Example'}
    if requested is not None:
        params['lang'] = requested

    response = command([], params).run()

    assert response['result'] == 'success'
    expected_indexers = list(indexerApi().indexers) if command is core.CMD_SearchIndexers and lookup == 'name' else [INDEXER_TVDBV2]
    assert response['data']['results'] == [
        {core.INDEXER_IDS[indexer]: 123, 'indexer': indexer, 'name': 'Example ' + expected, 'first_aired': '2020-01-01'}
        for indexer in expected_indexers
    ]
    assert response['data']['langid'] == init_config['langabbv_to_id'][expected]
    assert [call.kwargs['language'] for call in indexer_lookup.call_args_list] == [expected] * len(expected_indexers)
    # A per-request choice must not overwrite shared indexer defaults.
    assert all(config['api_params']['language'] == 'en' for config in indexerConfig.values())


def test_name_search_decodes_utf8_bytes(indexer_lookup):
    title = 'Löwenzahn'
    indexer_lookup.side_effect = [{title: []}]

    response = core.CMD_SearchTVDB([], {'name': title.encode('utf-8')}).run()

    assert response['result'] == 'success'


def test_missing_translation_returns_no_id_match(indexer_lookup):
    client = MagicMock()
    client.__getitem__.side_effect = IndexerShowNotFoundInLanguage('No German title', 'de')
    indexer_lookup.side_effect = None
    indexer_lookup.return_value = client

    response = core.CMD_SearchTVDB([], {'tvdbid': 123}).run()

    assert response['result'] == 'success'
    assert response['data'] == {'results': [], 'langid': init_config['langabbv_to_id']['de']}
    client.__getitem__.assert_called_once_with(123)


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
    queue = show_queue.ShowQueue()
    monkeypatch.setattr(app, 'show_queue_scheduler', SimpleNamespace(action=queue))
    params = {'tvdbid': 123, 'location': str(tmp_path)}
    if requested is not None:
        params['lang'] = requested

    # A settings change during the indexer request applies to the next import.
    make_client = indexer_lookup.side_effect

    def lookup(**options):
        monkeypatch.setattr(app, 'INDEXER_DEFAULT_LANGUAGE', 'es')
        return make_client(**options)

    indexer_lookup.side_effect = lookup
    response = command([], params).run()

    assert response['result'] == 'success'
    assert response['data']['name'] == 'Example ' + expected
    assert indexer_lookup.call_args.kwargs['language'] == expected
    item, = queue.queue
    path = tmp_path if command is core.CMD_ShowAddExisting else tmp_path / ('Example ' + expected)
    assert (item.indexer, item.indexer_id, item.show_dir, item.lang) == (INDEXER_TVDBV2, 123, str(path), expected)
