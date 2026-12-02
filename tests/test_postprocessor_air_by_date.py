# coding=utf-8
"""Tests for air-by-date post-processor numbering preference."""
from __future__ import unicode_literals

from datetime import date

from medusa.name_parser.parser import NameParser, ParseResult
from medusa.post_processor import PostProcessor

from mock.mock import Mock


def test_analyze_name_prefers_sxex_over_rebroadcast_date(monkeypatch, create_tvshow):
    series = create_tvshow()
    series.air_by_date = 1
    parse_result = ParseResult(
        guess={'title': 'Show Name', 'season': 2, 'episode': 4, 'date': date(2010, 1, 24)},
        series_name='Show Name',
        season_number=2,
        episode_numbers=[4],
        air_date=date(2010, 1, 24),
    )
    parse_result.series = series

    monkeypatch.setattr(NameParser, 'parse', Mock(return_value=parse_result))

    processor = PostProcessor('/tmp/Show.Name.02x04.Title.TF1.2010-01-24.mkv')
    show, season, episodes, quality, version = processor._analyze_name(processor.file_path)

    assert show is series
    assert season == 2
    assert episodes == [4]


def test_analyze_name_uses_airdate_when_no_episode_numbers(monkeypatch, create_tvshow):
    series = create_tvshow()
    series.air_by_date = 1
    air = date(2008, 12, 27)
    parse_result = ParseResult(
        guess={'title': 'Show Name', 'date': air},
        series_name='Show Name',
        air_date=air,
    )
    parse_result.series = series

    monkeypatch.setattr(NameParser, 'parse', Mock(return_value=parse_result))

    processor = PostProcessor('/tmp/Show.Name.Title_M6.2008-12-27.mkv')
    show, season, episodes, quality, version = processor._analyze_name(processor.file_path)

    assert show is series
    assert season == -1
    assert episodes == [air]


def test_parse_info_later_explicit_numbering_clears_earlier_airdate(monkeypatch, create_tvshow):
    """A date-only result must not override explicit numbering from a later resource."""
    from collections import OrderedDict

    from medusa.common import Quality

    series = create_tvshow()
    series.air_by_date = 1
    processor = PostProcessor('/tmp/Show.Name.S02E04.720p.HDTV.mkv')
    processor.item_resources = OrderedDict([
        ('nzb_name', 'Show.Name.2010.01.24'),
        ('file_name', 'Show.Name.S02E04.720p.HDTV'),
    ])
    results = {
        'Show.Name.2010.01.24': (series, -1, [date(2010, 1, 24)], Quality.UNKNOWN, -1),
        'Show.Name.S02E04.720p.HDTV': (series, 2, [4], Quality.HDTV, -1),
    }
    monkeypatch.setattr(processor, '_analyze_name', lambda name: results[name])

    show, season, episodes, quality, version, airdate = processor._parse_info()

    assert show is series
    assert season == 2
    assert episodes == [4]
    assert airdate is None


def test_parse_info_later_numbering_without_season_drops_date_marker(monkeypatch, create_tvshow):
    from collections import OrderedDict

    from medusa.common import Quality

    series = create_tvshow()
    series.air_by_date = 1
    processor = PostProcessor('/tmp/Show.Name.E04.720p.HDTV.mkv')
    processor.item_resources = OrderedDict([
        ('nzb_name', 'Show.Name.2010.01.24'),
        ('file_name', 'Show.Name.E04.720p.HDTV'),
    ])
    results = {
        'Show.Name.2010.01.24': (series, -1, [date(2010, 1, 24)], Quality.UNKNOWN, -1),
        'Show.Name.E04.720p.HDTV': (series, None, [4], Quality.HDTV, -1),
    }
    monkeypatch.setattr(processor, '_analyze_name', lambda name: results[name])

    show, season, episodes, quality, version, airdate = processor._parse_info()

    assert season is None
    assert episodes == [4]
    assert airdate is None
