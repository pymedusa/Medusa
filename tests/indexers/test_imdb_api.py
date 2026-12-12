# coding=utf-8
"""Tests for medusa/indexers/imdb/api.py."""
from __future__ import unicode_literals

from datetime import date
from types import SimpleNamespace

from imdbpie.exceptions import ImdbAPIError

from medusa.indexers.exceptions import IndexerUnavailable
from medusa.indexers.imdb.api import Imdb

from mock.mock import MagicMock, patch

import pytest


@pytest.fixture
def imdb_api():
    """Return an Imdb indexer whose session and imdbpie client are mocked out."""
    session = MagicMock()
    with patch('medusa.indexers.imdb.api.imdbpie.Imdb'):
        indexer = Imdb(session=session)
    indexer.imdb_api = MagicMock()
    return indexer


def test_get_episodes_does_not_scrape_imdb_html(imdb_api):
    """Get episode details from the imdb api only, never by scraping imdb.com.

    IMDb answers scripted requests to /title/{imdb_id}/episodes with a 403, and an
    empty WAF challenge when a browser user agent is used, so scraping it can only
    log a warning and waste a request per season on every show update.
    """
    # Given
    imdb_api.imdb_api.get_title_episodes.return_value = {
        'seasons': [{
            'season': 1,
            'episodes': [{
                'season': 1,
                'episode': 1,
                'id': '/title/tt0000002/',
                'title': 'Pilot',
                'year': 2023,
            }],
        }],
    }
    imdb_api.imdb_api.get_title_episodes_detailed.return_value = {'episodes': []}

    # When
    imdb_api._get_episodes(1, detailed=True)

    # Then
    assert not imdb_api.config['session'].get.called


@pytest.fixture
def season_update_api(imdb_api, monkeypatch):
    """Provide an IMDb library show with no locally stored episodes."""
    imdb_api.indexer = 10
    show = MagicMock()
    show.get_all_episodes.return_value = []
    monkeypatch.setattr('medusa.indexers.imdb.api.Show.find_by_id', MagicMock(return_value=show))
    return imdb_api


def test_empty_seasons_returns_requested_show_entry(season_update_api):
    """A valid empty response must include the requested ID with no season updates."""
    season_update_api.imdb_api.get_title_episodes.return_value = {'seasons': []}
    cache = MagicMock()

    assert season_update_api.get_last_updated_seasons([29713007], cache=cache) == {29713007: []}
    season_update_api.imdb_api.get_title_episodes.assert_called_once_with('tt29713007')
    cache.set_last_update_season.assert_not_called()


@pytest.mark.parametrize('response', [None, {}, [], 'invalid', {'seasons': None}, {'seasons': {}}, {'seasons': ''}])
def test_incomplete_season_response_raises_indexer_error(season_update_api, response):
    """Incomplete responses must not be reported as successfully checked shows."""
    season_update_api.imdb_api.get_title_episodes.return_value = response
    cache = MagicMock()

    with pytest.raises(IndexerUnavailable, match='invalid season data'):
        season_update_api.get_last_updated_seasons([29713007], cache=cache)
    cache.set_last_update_season.assert_not_called()


def test_empty_show_does_not_omit_other_requested_shows(season_update_api):
    """Return one result per requested show, including the show with no seasons."""
    season_update_api.imdb_api.get_title_episodes.side_effect = [
        {'seasons': []},
        {'seasons': [{'season': 1, 'episodes': [{'season': 1, 'episode': 1}]}]},
    ]

    assert season_update_api.get_last_updated_seasons([29713007, 123], cache=MagicMock()) == {29713007: [], 123: [1]}


def test_imdb_checks_importable_episode_numbers(imdb_api, show_update_cache, monkeypatch):
    """Unnumbered and duplicate listings cannot be imported as additional episodes."""
    episode = SimpleNamespace(season=1, episode=1, airdate=date(2026, 12, 1))
    show = MagicMock()
    show.get_all_episodes.return_value = [episode]
    monkeypatch.setattr('medusa.indexers.imdb.api.Show.find_by_id', MagicMock(return_value=show))
    monkeypatch.setattr('medusa.schedulers.show_updater.time.time', lambda: 1800000000)
    show_update_cache.set_last_update_season(10, 123, 1)
    episodes = [{'season': 1, 'episode': 1}, {'season': 1, 'episode': 1}, {'season': 1}]
    imdb_api.imdb_api.get_title_episodes.return_value = {'seasons': [{'season': 1, 'episodes': episodes}]}

    assert imdb_api.get_last_updated_seasons([123], cache=show_update_cache) == {123: []}
    episodes.append({'season': 1, 'episode': 2})
    assert imdb_api.get_last_updated_seasons([123], cache=show_update_cache) == {123: [1]}


def test_imdb_api_failure_has_show_context_without_response_body(season_update_api):
    season_update_api.imdb_api.get_title_episodes.side_effect = ImdbAPIError('403 private response')
    with pytest.raises(IndexerUnavailable, match='tt0472954') as error:
        season_update_api.get_last_updated_seasons([472954], cache=MagicMock())
    assert 'private response' not in str(error.value)
