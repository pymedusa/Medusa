# coding=utf-8
"""SQLite regression tests for custom absolute and season/episode mappings."""

import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import scene_numbering
from medusa.name_parser.parser import NameParser

import pytest


@pytest.fixture
def library(monkeypatch):
    """Use real mapping SQL without touching the application's databases or XEM."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute(
        'CREATE TABLE scene_numbering (indexer INTEGER, indexer_id INTEGER, season INTEGER, '
        'episode INTEGER, scene_season INTEGER, scene_episode INTEGER, absolute_number INTEGER, '
        'scene_absolute_number INTEGER, PRIMARY KEY (indexer, indexer_id, season, episode))'
    )
    connection.execute(
        'CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER, '
        'absolute_number INTEGER, scene_season INTEGER, scene_episode INTEGER, scene_absolute_number INTEGER)'
    )
    connection.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?, ?, ?, ?)', [
        (1, 123, 2, 3, 12, 8, 8, 88),
        (1, 123, 1, 13, 13, 5, 7, 13),
        (2, 123, 4, 5, 12, None, None, None),
        (1, 456, 6, 7, 12, None, None, None),
    ])
    database = SimpleNamespace(
        action=lambda query, args: connection.execute(query, args),
        select=lambda query, args: [dict(row) for row in connection.execute(query, args)],
    )
    monkeypatch.setattr(scene_numbering.db, 'DBConnection', lambda: database)
    monkeypatch.setattr(scene_numbering, 'xem_refresh', Mock())
    monkeypatch.setattr('medusa.name_parser.parser.scene_exceptions.get_season_from_name', Mock(return_value=None))
    series = SimpleNamespace(
        indexer=1, series_id=123, name='Example Anime', is_scene=True, is_anime=True, air_by_date=False,
        flush_episodes=Mock(), erase_cached_parse=Mock(),
    )
    yield connection, series
    connection.close()


@pytest.mark.parametrize('is_scene', [False, True])
def test_absolute_mapping_resolves_season_episode(library, is_scene):
    """Resolve an absolute-only row created by the normal setter to its target."""
    connection, series = library
    series.is_scene = is_scene
    scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    stored = connection.execute('SELECT * FROM scene_numbering').fetchone()
    assert stored['season'] is None
    assert stored['episode'] is None

    assert scene_numbering.get_custom_numbering_from_scene(series, 13) == (2, 3)
    assert scene_numbering.get_numbering(series, 13) == (2, 3)
    assert scene_numbering.get_indexer_abs_numbering(series, 13) == 12


@pytest.mark.parametrize('is_scene', [False, True])
def test_season_episode_mapping_resolves_absolute(library, is_scene):
    """A manual season/episode override also resolves its target absolute number."""
    _, series = library
    series.is_scene = is_scene
    scene_numbering.set_scene_numbering(series, season=2, episode=3, scene_season=5, scene_episode=7)

    assert scene_numbering.get_custom_abs_number(series, 7, 5) == 12
    assert scene_numbering.get_indexer_abs_numbering(series, 7, 5) == 12
    assert scene_numbering.get_numbering(series, 7, 5) == (2, 3)


@pytest.mark.parametrize('absolute', [False, True])
def test_anime_parser_uses_custom_mapping(library, absolute):
    """Exercise the parser path in the report with real database lookups."""
    _, series = library
    if absolute:
        scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    else:
        scene_numbering.set_scene_numbering(series, season=2, episode=3, scene_season=5, scene_episode=7)
    result = SimpleNamespace(
        series=series, series_name=series.name, season_number=None if absolute else 5,
        episode_numbers=[13 if absolute else 7], ab_episode_numbers=[],
    )

    assert NameParser._parse_anime(result) == ([3], [2], [12])


@pytest.mark.parametrize('is_scene', [False, True])
def test_missing_absolute_target_does_not_use_unmapped_episode(library, is_scene):
    """A known manual override must not fall back to a different raw or XEM episode."""
    connection, series = library
    series.is_scene = is_scene
    scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    connection.execute('DELETE FROM tv_episodes WHERE indexer = 1 AND showid = 123 AND absolute_number = 12')

    assert scene_numbering.get_numbering(series, 13) == (None, None)
    assert scene_numbering.get_indexer_abs_numbering(series, 13) == 12


@pytest.mark.parametrize('missing', ['episode', 'absolute'])
def test_missing_absolute_number_keeps_season_mapping(library, missing):
    """Keep the known manual season/episode even when its absolute number is unavailable."""
    connection, series = library
    scene_numbering.set_scene_numbering(series, season=2, episode=3, scene_season=5, scene_episode=7)
    if missing == 'episode':
        connection.execute('DELETE FROM tv_episodes WHERE indexer = 1 AND showid = 123 AND absolute_number = 12')
    else:
        connection.execute('UPDATE tv_episodes SET absolute_number = NULL WHERE absolute_number = 12')

    assert scene_numbering.get_numbering(series, 7, 5) == (2, 3)
    assert scene_numbering.get_indexer_abs_numbering(series, 7, 5) is None


@pytest.mark.parametrize('season,episode,absolute', [(0, 3, 12), (2, 0, 12), (2, 3, 0)])
def test_zero_numbering_is_preserved(library, season, episode, absolute):
    """Zero is a valid stored number and must not be treated as missing."""
    connection, series = library
    connection.execute(
        'UPDATE tv_episodes SET season = ?, episode = ?, absolute_number = ? '
        'WHERE indexer = 1 AND showid = 123 AND absolute_number = 12', (season, episode, absolute)
    )
    scene_numbering.set_scene_numbering(
        series, season=season, episode=episode, scene_season=5, scene_episode=7
    )

    assert scene_numbering.get_numbering(series, 7, 5) == (season, episode)
    assert scene_numbering.get_indexer_abs_numbering(series, 7, 5) == absolute


@pytest.mark.parametrize('is_scene,expected,absolute', [(False, (5, 7), None), (True, (1, 13), 13)])
def test_no_custom_mapping_preserves_existing_fallbacks(library, is_scene, expected, absolute):
    """Without a custom override, preserve normal scene and indexer lookup behavior."""
    _, series = library
    series.is_scene = is_scene
    assert scene_numbering.get_numbering(series, 7, 5) == expected
    assert scene_numbering.get_indexer_abs_numbering(series, 7, 5) == absolute


def test_cleared_override_uses_fallback(library):
    """Clearing a manual mapping restores the existing XEM mapping."""
    _, series = library
    scene_numbering.set_scene_numbering(series, season=2, episode=3, scene_season=5, scene_episode=7)
    scene_numbering.set_scene_numbering(series, season=2, episode=3)

    assert scene_numbering.get_numbering(series, 7, 5) == (1, 13)
    assert scene_numbering.get_indexer_abs_numbering(series, 7, 5) == 13


@pytest.mark.parametrize('season,episode', [(None, 3), (2, None), (None, None)])
def test_incomplete_override_without_absolute_number(library, season, episode):
    """A row with neither usable numbering format must not cause int(None)."""
    connection, series = library
    connection.execute(
        'INSERT INTO scene_numbering (indexer, indexer_id, season, episode, scene_season, scene_episode) '
        'VALUES (1, 123, ?, ?, 5, 7)', (season, episode)
    )

    assert scene_numbering.get_custom_numbering_from_scene(series, 7, 5) == (None, None)
    assert scene_numbering.get_custom_abs_number(series, 7, 5) is None
    assert scene_numbering.get_numbering(series, 7, 5) == (1, 13)


def test_ambiguous_absolute_target_is_not_guessed(library):
    """Keep the manual absolute number without choosing between two local episodes."""
    connection, series = library
    scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    connection.execute('INSERT INTO tv_episodes VALUES (1, 123, 3, 4, 12, NULL, NULL, NULL)')

    assert scene_numbering.get_numbering(series, 13) == (None, None)
    assert scene_numbering.get_indexer_abs_numbering(series, 13) == 12


@pytest.mark.parametrize('missing', [False, True])
@pytest.mark.parametrize('guess_field', ['episode', 'absolute_episode'])
def test_parsed_release_uses_only_manual_target(library, monkeypatch, guess_field, missing):
    """Resolve both kinds of GuessIt input even when XEM numbering is disabled."""
    connection, series = library
    series.is_scene = False
    series.get_episode = Mock(return_value=SimpleNamespace(season=1, episode=13))
    scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    if missing:
        connection.execute('DELETE FROM tv_episodes WHERE indexer = 1 AND showid = 123 AND absolute_number = 12')
    monkeypatch.setattr('medusa.name_parser.parser.helpers.get_show', lambda *args: None)
    monkeypatch.setattr('medusa.name_parser.parser.guessit.guessit', lambda *args: {'title': series.name, guess_field: 13})
    parsed = NameParser(series=series).parse('Example Anime - 13', use_cache=False, cache_result=False)
    assert parsed.ab_episode_numbers == [12]
    assert parsed.season_number == (None if missing else 2)
    assert parsed.episode_numbers == ([] if missing else [3])


def test_conflicting_manual_targets_are_not_chosen_by_row_order(library):
    """Two distinct manual targets override XEM but cannot identify a single episode."""
    _, series = library
    scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    scene_numbering.set_scene_numbering(series, absolute_number=13, scene_absolute=13)
    assert scene_numbering.get_numbering(series, 13) == (None, None)
    assert scene_numbering.get_indexer_abs_numbering(series, 13) is None


def test_repeated_absolute_override_has_one_target(library):
    """Repeated rows with NULL season and episode keys still describe the same target."""
    _, series = library
    for _ in range(2):
        scene_numbering.set_scene_numbering(series, absolute_number=12, scene_absolute=13)
    assert scene_numbering.get_numbering(series, 13) == (2, 3)


@pytest.mark.parametrize('is_scene,season,episode', [(False, 2, 3), (True, 5, 7)])
def test_unmapped_episode_without_absolute_number(library, is_scene, season, episode):
    """A missing absolute number stays unknown on both fallback paths."""
    connection, series = library
    series.is_scene = is_scene
    connection.execute('UPDATE tv_episodes SET absolute_number = NULL WHERE showid = 123 AND indexer = 1')
    assert scene_numbering.get_indexer_abs_numbering(series, episode, season) is None
