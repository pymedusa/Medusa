# coding=utf-8
"""Regression tests for ambiguous episode lookups."""
from __future__ import unicode_literals

import datetime
import logging
import sqlite3
from types import SimpleNamespace

from medusa.logger.adapters.style import BraceAdapter
from medusa.tv import series

from mock.mock import Mock

import pytest


AIR_DATE = datetime.date(2026, 4, 1)


@pytest.fixture
def episode_lookup(monkeypatch, caplog):
    """Run the real lookup SQL against an isolated episode table."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE tv_episodes (indexer, showid, season, episode, absolute_number, airdate)')
    database = Mock()
    database.select.side_effect = lambda sql, args: connection.execute(sql, args).fetchall()
    monkeypatch.setattr(series.db, 'DBConnection', Mock(return_value=database))
    episode_factory = Mock()
    monkeypatch.setattr(series, 'Episode', episode_factory)
    monkeypatch.setattr(series, 'log', BraceAdapter(logging.getLogger('test.episode_lookup')))
    caplog.set_level(logging.ERROR, logger='test.episode_lookup')
    show = SimpleNamespace(indexer=1, series_id=355774, name='Dr. STONE', is_anime=True, episodes={})
    yield show, connection, episode_factory
    connection.close()


@pytest.fixture(params=['absolute_number', 'air_date'])
def lookup_options(request):
    """Cover both supported ways to look up an episode without season numbering."""
    return {request.param: 7 if request.param == 'absolute_number' else AIR_DATE}


def test_ambiguous_lookup_names_value_and_candidates(episode_lookup, lookup_options, caplog):
    """Different episodes sharing a lookup value must remain unselected."""
    show, connection, episode_factory = episode_lookup
    connection.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?, ?)', [
        (1, 355774, 2, 1, 7, AIR_DATE.toordinal()),
        (1, 355774, 1, 7, 7, AIR_DATE.toordinal()),
    ])
    changes = connection.total_changes

    assert series.Series.get_episode(show, **lookup_options) is None

    message = caplog.records[-1].getMessage()
    assert '355774' in message
    assert 'Dr. STONE' in message
    expected_lookup = 'absolute number 7' if 'absolute_number' in lookup_options else 'air date 2026-04-01'
    assert expected_lookup in message
    assert 'matches S01E07, S02E01' in message
    assert 'No episode selected' in message
    assert caplog.records[-1].levelno == logging.ERROR
    episode_factory.assert_not_called()
    assert show.episodes == {}
    assert connection.total_changes == changes


def test_unique_lookup_still_resolves_within_series_and_indexer(episode_lookup, lookup_options, caplog):
    """Identical numbers on another provider or show must not introduce ambiguity."""
    show, connection, episode_factory = episode_lookup
    connection.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?, ?)', [
        (1, 355774, 1, 7, 7, AIR_DATE.toordinal()),
        (2, 355774, 2, 1, 7, AIR_DATE.toordinal()),
        (1, 999999, 3, 1, 7, AIR_DATE.toordinal()),
    ])

    assert series.Series.get_episode(show, **lookup_options) is episode_factory.return_value

    episode_factory.assert_called_once_with(show, 1, 7, '')
    assert show.episodes[1][7] is episode_factory.return_value
    assert not caplog.records


def test_unmatched_lookup_still_returns_none(episode_lookup, lookup_options, caplog):
    """Missing episodes must not be reported as ambiguous or created."""
    show, connection, episode_factory = episode_lookup

    assert series.Series.get_episode(show, **lookup_options) is None

    episode_factory.assert_not_called()
    assert show.episodes == {}
    assert not caplog.records


def test_absolute_number_takes_precedence_over_air_date(episode_lookup, caplog):
    """When both filters are supplied, report the filter actually used by the query."""
    show, connection, episode_factory = episode_lookup
    connection.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?, ?)', [
        (1, 355774, 1, 7, 7, 1),
        (1, 355774, 2, 1, 7, 2),
    ])

    assert series.Series.get_episode(show, absolute_number=7, air_date=AIR_DATE) is None

    assert 'absolute number 7' in caplog.text
    assert 'air date' not in caplog.text
    episode_factory.assert_not_called()
