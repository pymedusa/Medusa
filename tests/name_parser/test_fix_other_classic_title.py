# coding=utf-8
"""Tests for FixOtherClassicInTitle."""
from __future__ import unicode_literals

from medusa.name_parser import guessit_parser as sut


def test_classic_before_season_episode_is_part_of_title():
    """Treat 'Classic' between the title and SxxExx as part of the series title."""
    result = sut.guessit('American.Classic.S01E02.1080p.HEVC.x265-MeGusta', cached=False)

    assert result.get('title') == 'American Classic'
    assert 'other' not in result
    assert result.get('season') == 1
    assert result.get('episode') == 2
    assert result.get('release_group') == 'MeGusta'


def test_classic_after_season_episode_stays_other():
    """Keep 'Classic' after SxxExx tagged as other."""
    result = sut.guessit('Show.Name.S01E02.Classic.1080p.HEVC.x265-MeGusta', cached=False)

    assert result.get('title') == 'Show Name'
    assert result.get('other') == 'Classic'
    assert result.get('season') == 1
    assert result.get('episode') == 2
