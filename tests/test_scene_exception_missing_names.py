# coding=utf-8
"""Regression coverage for missing scene names during show refresh (#9161)."""

from collections import defaultdict
from types import SimpleNamespace

from medusa import scene_exceptions
from medusa.name_parser.parser import NameParser

from mock import Mock

import pytest


@pytest.fixture
def series():
    """Use the show identity from the original report."""
    return SimpleNamespace(indexer=1, series_id=81831, name='To Love-Ru', is_scene=False)


@pytest.fixture
def load_aliases(monkeypatch, series):
    """Load database-shaped rows through the real cache refresh."""
    monkeypatch.setattr(scene_exceptions, 'exceptions_cache', defaultdict(lambda: defaultdict(set)))

    def load(rows):
        connection = Mock()
        connection.select.return_value = [
            dict(indexer=series.indexer, series_id=series.series_id, title=title, season=season, custom=False)
            for title, season in rows
        ]
        monkeypatch.setattr(scene_exceptions.db, 'DBConnection', Mock(return_value=connection))
        scene_exceptions.refresh_exceptions_cache()

    return load


@pytest.mark.parametrize('name', [None, ''])
def test_missing_name_does_not_match_empty_alias(series, load_aliases, name):
    """Missing parsed names must not crash or select an empty season alias."""
    load_aliases([('', 1), ('To Love-Ru', 2)])

    assert scene_exceptions.get_season_from_name(series, name) is None


@pytest.mark.parametrize('invalid_title', [None, ''])
def test_invalid_alias_does_not_hide_valid_match(series, load_aliases, invalid_title):
    """Skip a bad cached title and continue looking in later seasons."""
    load_aliases([(invalid_title, 1), ('To Love-Ru', 2)])

    assert scene_exceptions.get_season_from_name(series, 'to LOVE-ru') == 2
    assert scene_exceptions.get_season_from_name(series, 'Unknown show') is None


@pytest.mark.parametrize('season, expected', [(-1, None), (0, 0), (1, 1), (2, 2)])
def test_valid_season_aliases(series, load_aliases, season, expected):
    """Keep case-insensitive season matches, including specials, but skip series aliases."""
    load_aliases([('To Love-Ru', season)])

    assert scene_exceptions.get_season_from_name(series, 'TO LOVE-RU') == expected


@pytest.mark.parametrize('indexer, series_id', [(2, 81831), (1, 12345)])
def test_aliases_remain_scoped_to_show(series, load_aliases, indexer, series_id):
    """Never borrow an alias from another show or indexer."""
    load_aliases([('To Love-Ru', 2)])
    other = SimpleNamespace(indexer=indexer, series_id=series_id)

    assert scene_exceptions.get_season_from_name(other, 'To Love-Ru') is None


@pytest.mark.parametrize('anime', [False, True])
@pytest.mark.parametrize('title, name', [(None, 'To Love-Ru'), ('To Love-Ru', None)])
def test_episode_parsing_continues_with_missing_names(series, load_aliases, monkeypatch, anime, title, name):
    """Exercise both parser paths from the report with the real alias lookup."""
    load_aliases([(title, 2)])
    result = SimpleNamespace(series=series, series_name=name, season_number=None,
                             episode_numbers=[] if anime else [3], ab_episode_numbers=[3] if anime else [])
    monkeypatch.setattr('medusa.scene_numbering.get_custom_numbering', Mock(return_value=None))
    monkeypatch.setattr('medusa.scene_numbering.get_numbering', Mock(return_value=(None, None)))
    monkeypatch.setattr('medusa.helpers.get_all_episodes_from_absolute_number', Mock(return_value=(1, [3])))

    if anime:
        assert NameParser._parse_anime(result) == ([3], [1], [3])
    else:
        assert NameParser._parse_series(result) == ([3], [1], [])
