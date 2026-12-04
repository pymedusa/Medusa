# coding=utf-8
"""Regression tests for shows removed while Trakt watchlist syncing is pending."""

from types import SimpleNamespace

from medusa.indexers.config import INDEXER_TVDBV2
from medusa.schedulers import trakt_checker

from mock.mock import Mock

import pytest


@pytest.fixture(params=['add_episode_watchlist', 'remove_episode_watchlist'])
def watchlist(request, monkeypatch, app_config):
    """Use real show lookup and payload construction without accessing Trakt or a database."""
    app_config('USE_TRAKT', True)
    app_config('TRAKT_SYNC_WATCHLIST', True)
    app_config('TRAKT_REMOVE_WATCHLIST', True)
    episode = SimpleNamespace(season=1, episode=2)
    show = SimpleNamespace(
        indexer=INDEXER_TVDBV2, indexerid=123, series_id=123,
        name='Example Show', start_year=2020, externals={'tvdb_id': 123},
        get_episode=Mock(return_value=episode),
    )
    app_config('showList', [show])
    database = Mock(select=Mock(return_value=[]))
    monkeypatch.setattr(trakt_checker.db, 'DBConnection', Mock(return_value=database))
    send = Mock()
    # Watchlist changes must not mutate the Trakt collection.
    api_method = 'add_to_watchlist' if request.param == 'add_episode_watchlist' else 'remove_from_watchlist'
    monkeypatch.setattr(trakt_checker.sync, api_method, send)
    checker = trakt_checker.TraktChecker()
    checker._check_list = Mock(return_value=request.param == 'remove_episode_watchlist')
    checker._get_episode_watchlist = Mock()
    return SimpleNamespace(
        run=getattr(checker, request.param), checker=checker, database=database, send=send, show=show,
    )


@pytest.mark.parametrize('show_ids', [[999], [999, 123], [123, 999], [123]])
def test_missing_show_does_not_abort_sync(watchlist, show_ids):
    """Skip stale rows, continue with loaded shows, and avoid sending an empty request."""
    watchlist.database.select.return_value = [
        {'indexer': INDEXER_TVDBV2, 'indexer_id': show_id, 'season': 1, 'episode': 2}
        for show_id in show_ids
    ]

    watchlist.run()

    if 123 in show_ids:
        watchlist.send.assert_called_once_with({'shows': [{
            'title': 'Example Show', 'year': 2020, 'ids': {'tvdb': 123},
            'seasons': [{'number': 1, 'episodes': [{'number': 2}]}],
        }]})
        watchlist.checker._check_list.assert_called_once_with(
            indexer=INDEXER_TVDBV2, indexer_id=123, season=1, episode=2, list_type='Episode')
        watchlist.show.get_episode.assert_called_once_with(1, 2)
        watchlist.checker._get_episode_watchlist.assert_called_once_with()
    else:
        watchlist.send.assert_not_called()
        watchlist.checker._check_list.assert_not_called()
        watchlist.show.get_episode.assert_not_called()
        watchlist.checker._get_episode_watchlist.assert_not_called()


def test_empty_database_does_not_send_request(watchlist):
    """No matching episodes require no Trakt request."""
    watchlist.run()
    watchlist.send.assert_not_called()
    watchlist.checker._get_episode_watchlist.assert_not_called()


@pytest.mark.parametrize('setting', ['USE_TRAKT', 'TRAKT_SYNC_WATCHLIST'])
def test_disabled_sync_does_not_read_database(watchlist, app_config, setting):
    """Both enablement settings continue to gate watchlist syncing."""
    app_config(setting, False)
    watchlist.run()
    watchlist.database.select.assert_not_called()
    watchlist.send.assert_not_called()
