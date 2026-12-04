# coding=utf-8
"""Anime providers have distinct title and episode-number search contracts."""
from types import SimpleNamespace

from medusa.providers.torrent.html.animetorrents import AnimeTorrentsProvider
from medusa.providers.torrent.html.shanaproject import ShanaProjectProvider
from medusa.providers.torrent.json.animebytes import AnimeBytes
from medusa.scene_exceptions import TitleException

import pytest


@pytest.fixture
def episode():
    series = SimpleNamespace(get_all_possible_names=lambda **kwargs: {'Example', 'Season Two'})
    return SimpleNamespace(series=series, season=2, scene_season=2, scene_episode=3, absolute_number=27)


@pytest.mark.parametrize('suffix', ['', 'PROPER'])
def test_animetorrents_season_alias_uses_scene_episode_and_other_names_use_absolute(episode, monkeypatch, suffix):
    alias = TitleException('Season Two', 2, 1, 42, False)
    monkeypatch.setattr('medusa.providers.torrent.html.animetorrents.scene_exceptions.get_season_scene_exceptions', lambda *args: {alias})
    provider = AnimeTorrentsProvider()
    extra = '%' + suffix if suffix else ''
    actual = provider._get_episode_search_strings(episode, add_string=suffix)
    assert set(actual[0]['Episode']) == {'Example%27' + extra, 'Season Two%3' + extra}
    assert provider._get_episode_search_strings(None) == []
    assert set(provider._get_season_search_strings(episode)[0]['Season']) == {'Example', 'Season Two'}


@pytest.mark.parametrize('factory', [AnimeBytes, ShanaProjectProvider])
def test_title_only_apis_do_not_append_unsupported_episode_or_season_terms(factory, episode):
    provider = factory()
    assert set(provider._get_episode_search_strings(episode)[0]['Episode']) == {'Example', 'Season Two'}
    assert set(provider._get_season_search_strings(episode)[0]['Season']) == {'Example', 'Season Two'}
    assert provider._get_episode_search_strings(None) == []
