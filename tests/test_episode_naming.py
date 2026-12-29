# coding=utf-8
"""Regression tests for episode filename naming sanitization."""

from __future__ import unicode_literals

from datetime import date

from medusa.common import Quality

import pytest


def _make_episode(create_tvshow, create_tvepisode, show_name='Example', ep_name='Pilot', release_name='Example.S01E01-GRP'):
    show = create_tvshow(
        indexerid=123,
        name=show_name,
        air_by_date=False,
        sports=False,
        anime=False,
        is_anime=False,
        season_folders=True,
    )
    return create_tvepisode(
        show,
        1,
        1,
        name=ep_name,
        airdate=date(2025, 1, 15),
        quality=Quality.HDTV,
        release_name=release_name,
        release_group='GRP',
        is_proper=False,
    )


@pytest.mark.parametrize('show_name,ep_name,pattern,expected', [
    ("L'exemple", "C'est un titre", '%S.N.S%0SE%0E.%E.N', 'L.exemple.S01E01.C.est.un.titre'),
    ('L\u2019exemple', 'title\xa0?', '%S.N.S%0SE%0E.%E.N', 'L.exemple.S01E01.title'),
    ("Bob's Burgers", 'Pilot', '%S.N.S%0SE%0E.%E.N', 'Bob.s.Burgers.S01E01.Pilot'),
    ('Example Show : Subtitle', 'What ?', '%S_N.S%0SE%0E.%E_N', 'Example_Show_Subtitle.S01E01.What'),
    ('Example', 'Hello\xa0?', '%S_N.S%0SE%0E.%E_N', 'Example.S01E01.Hello'),
    ('Show - Title', 'Ep', '%S_N.S%0SE%0E.%E_N', 'Show___Title.S01E01.Ep'),
    ('Example', '', '%S.N.S%0SE%0E.%E.N.(%A.D)', 'Example.S01E01.(2025.01.15)'),
    ('Example', '', '%S.N.S%0SE%0E.%E.N', 'Example.S01E01'),
    ('Example', '', '%SN - S%0SE%0E - %EN - %QN', 'Example - S01E01 - 720p HDTV'),
    ('Example', '', '%E.N.%S.N.S%0SE%0E', 'Example.S01E01'),
    ('Example', '', '%EN - %SN', 'Example'),
    ('Example', '?', '%S.N.S%0SE%0E.%E.N.(%A.D)', 'Example.S01E01.(2025.01.15)'),
    ('Example', '!', '%S.N.S%0SE%0E.%E.N.(%A.D)', 'Example.S01E01.(2025.01.15)'),
    ('Example', 'Pilot', '%S.N.S%0SE%0E.%E.N.(%A.D)', 'Example.S01E01.Pilot.(2025.01.15)'),
])
def test_formatted_filename_sanitization(create_tvshow, create_tvepisode, show_name, ep_name, pattern, expected):
    """Format episode filenames without glued apostrophes, NBSP, bad separators, or empty-title dots."""
    episode = _make_episode(create_tvshow, create_tvepisode, show_name=show_name, ep_name=ep_name)
    assert episode.formatted_filename(pattern=pattern) == expected


def test_formatted_filename_empty_title_in_fallback_release_name(create_tvshow, create_tvepisode):
    """Collapse the separator before an empty episode title in fallback release names."""
    episode = _make_episode(create_tvshow, create_tvepisode, show_name='Example', ep_name='', release_name='')
    assert episode.formatted_filename(pattern='%RN') == 'Example.S01E01-GRP'


@pytest.mark.parametrize('show_name,title,expected', [
    ("Bob's Burgers", None, 'Bobs.Burgers.S01E01'),
    ('Example', 'L\u2019exemple', 'Lexemple.S01E01'),
])
def test_formatted_search_string_keeps_scene_apostrophes(create_tvshow, create_tvepisode, show_name, title, expected):
    """Search for releases with the scene style, which drops the apostrophes."""
    episode = _make_episode(create_tvshow, create_tvepisode, show_name=show_name)
    assert episode.formatted_search_string('%S.N.S%0SE%0E', title=title) == expected
