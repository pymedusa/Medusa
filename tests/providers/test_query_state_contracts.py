# coding=utf-8
"""Search template selection and recent-result state isolation."""
from datetime import date
from types import SimpleNamespace

from medusa.providers import generic_provider
from medusa.providers.generic_provider import GenericProvider

import pytest


def template(label, season_search=False, enabled=True, season=-1):
    return SimpleNamespace(template=label, title='Example', season_search=season_search, enabled=enabled, season=season)


@pytest.mark.parametrize('season', [0, 2])
@pytest.mark.parametrize('season_search', [False, True])
def test_templates_filter_disabled_wrong_mode_and_wrong_season(season, season_search):
    provider = GenericProvider('Test')
    templates = [template('global', season_search), template('matching', season_search, season=season),
                 template('disabled', season_search, enabled=False), template('wrong-season', season_search, season=3),
                 template('wrong-mode', not season_search)]
    series = SimpleNamespace(use_templates=True, search_templates=SimpleNamespace(templates=templates))
    episode = SimpleNamespace(series=series, scene_season=season, formatted_search_string=lambda pattern, title: title + ':' + pattern)
    actual = provider._get_season_search_strings(episode) if season_search else provider._get_episode_search_strings(episode)
    assert actual == [{'Season' if season_search else 'Episode': ['Example:global', 'Example:matching']}]


@pytest.mark.parametrize('kind,expected', [('air_by_date', ['Example 2026']), ('sports', ['Example 2026']),
                                           ('anime', ['Example Season']), ('normal', ['Example S02', 'Example Season 2'])])
def test_season_queries_preserve_show_type(kind, expected):
    provider = GenericProvider('Test')
    provider.season_templates = ('S{season:02d}', 'Season {season}')
    series = SimpleNamespace(use_templates=False, air_by_date=kind == 'air_by_date', sports=kind == 'sports',
                             anime=kind == 'anime', get_all_possible_names=lambda season: {'Example'})
    episode = SimpleNamespace(series=series, scene_season=2, airdate=date(2026, 12, 2))
    assert provider._get_season_search_strings(episode) == [{'Season': expected}]


@pytest.mark.parametrize('scene,expected', [(False, 'Example S01E02'), (True, 'Example S03E04')])
def test_episode_queries_use_scene_numbers_when_enabled(scene, expected):
    provider = GenericProvider('Test')
    series = SimpleNamespace(use_templates=False, air_by_date=False, sports=False, anime=False,
                             is_scene=scene, get_all_possible_names=lambda **kwargs: {'Example'})
    episode = SimpleNamespace(series=series, season=1, episode=2, scene_season=3, scene_episode=4)
    assert provider._get_episode_search_strings(episode) == [{'Episode': [expected]}]
    assert provider._get_episode_search_strings(None) == []


def test_recent_results_deduplicate_within_and_across_batches_and_preserve_other_providers(monkeypatch):
    monkeypatch.setattr(generic_provider, 'recent_results', {})
    first, second = GenericProvider('First'), GenericProvider('Second')
    first.max_recent_items = 3
    first.recent_results = ['old', 'older']
    second.recent_results = ['separate']
    first.recent_results = ['new', 'new', 'old', 'newer']
    assert first.recent_results == ['new', 'newer', 'old']
    assert second.recent_results == ['separate']
    first.recent_results = []
    assert first.recent_results == ['new', 'newer', 'old']


@pytest.mark.parametrize('series,expected', [(None, None), (SimpleNamespace(indexer=1, indexerid=42), 42),
                                             (SimpleNamespace(indexer=4, externals={'tvdb_id': 43}), 43),
                                             (SimpleNamespace(indexer=4, externals={}), None)])
def test_tvdb_lookup_preserves_indexer_identity(series, expected):
    provider = GenericProvider('Test')
    provider.series = series
    assert provider._get_tvdb_id() == expected


@pytest.mark.parametrize('kind,proper_strings,expected', [
    ('air_by_date', ['PROPER|REPACK'], 'Example 2026 12 02'),
    ('sports', ['PROPER|REPACK'], 'Example 2026 12 02|Dec'),
    ('sports', ['PROPER', 'REPACK'], 'Example 2026 12 02 Dec'),
])
@pytest.mark.parametrize('suffix', ['', 'PROPER'])
def test_dated_episode_queries_include_complete_date_and_optional_proper(kind, proper_strings, expected, suffix):
    provider = GenericProvider('Test')
    provider.proper_strings = proper_strings
    series = SimpleNamespace(use_templates=False, air_by_date=kind == 'air_by_date', sports=kind == 'sports', anime=False,
                             get_all_possible_names=lambda **kwargs: {'Example'})
    episode = SimpleNamespace(series=series, scene_season=1, airdate=date(2026, 12, 2))
    assert provider._get_episode_search_strings(episode, add_string=suffix) == [{'Episode': [expected + (' ' + suffix if suffix else '')]}]


@pytest.mark.parametrize('scene,scene_absolute,number', [(False, 103, 27), (True, 103, 103), (True, None, 27)])
def test_anime_queries_use_absolute_number_except_for_season_alias(scene, scene_absolute, number, monkeypatch):
    from medusa.scene_exceptions import TitleException

    provider = GenericProvider('Test')
    series = SimpleNamespace(use_templates=False, air_by_date=False, sports=False, anime=True, is_scene=scene,
                             get_all_possible_names=lambda **kwargs: {'Example', 'Season Two'})
    episode = SimpleNamespace(series=series, scene_season=2, scene_episode=3, absolute_number=27, scene_absolute_number=scene_absolute)
    monkeypatch.setattr('medusa.providers.generic_provider.scene_exceptions.get_season_scene_exceptions',
                        lambda *args: {TitleException('Season Two', 2, 1, 42, False)})
    actual = provider._get_episode_search_strings(episode, add_string='PROPER')
    assert set(actual[0]['Episode']) == {'Example {0} PROPER'.format(number), 'Season Two 03 PROPER'}
