# coding=utf-8
"""Selection tests using real release parsing and SearchResult objects."""
from medusa.classes import SearchResult
from medusa.common import MULTI_EP_RESULT, SEASON_RESULT
from medusa.name_parser.parser import NameParser
from medusa.providers.torrent.torrent_provider import TorrentProvider
from medusa.search import FORCED_SEARCH

import pytest


@pytest.fixture
def selection(monkeypatch, create_tvshow, create_tvepisode):
    series = create_tvshow(indexerid=42, name='Example')
    episodes = [create_tvepisode(series, 1, n) for n in [2, 3]]
    monkeypatch.setattr(series, 'get_episode', lambda season, episode: next((ep for ep in episodes if ep.season == season and ep.episode == episode), None))
    monkeypatch.setattr(series, 'get_all_episodes', lambda season: [ep for ep in episodes if ep.season == season])
    # Keep real regex parsing; supply the known series without an indexer/DB lookup.

    def parse(parser, name):
        result = parser._parse_string(name)
        result.series = series
        return result
    monkeypatch.setattr(NameParser, 'parse', parse)
    # Persistence and WebSocket delivery are outside result selection.
    monkeypatch.setattr(SearchResult, 'add_result_to_cache', lambda *args: None)
    provider = TorrentProvider('Test')
    monkeypatch.setattr(provider, '_get_episode_search_strings', lambda ep: [{'Episode': ['Example S01E02']}])
    monkeypatch.setattr(provider, '_get_season_search_strings', lambda ep: [{'Season': ['Example S01']}])
    return provider, series, episodes


def search(selection, monkeypatch, names, mode='eponly', **kwargs):
    provider, series, episodes = selection
    rows = [{'title': name, 'link': 'https://example.test/' + name, 'seeders': 5, 'leechers': 2, 'size': 1024} for name in names]
    calls = []

    def fetch(query, **options):
        calls.append(query)
        return rows
    monkeypatch.setattr(provider, 'search', fetch)
    return provider.find_search_results(series, episodes, mode, **kwargs), calls


def test_episode_selection_rejects_wrong_season_episode_and_season_pack(selection, monkeypatch):
    names = ['Example.S01E02.720p.HDTV-GROUP', 'Example.S02E02.720p.HDTV-GROUP',
             'Example.S01E04.720p.HDTV-GROUP', 'Example.S01.720p.HDTV-GROUP']
    results, calls = search(selection, monkeypatch, names)
    assert list(results) == [2]
    assert [r.name for r in results[2]] == names[:1]
    assert results[2][0].episodes == selection[2][:1]
    assert len(calls) == 2  # Duplicate search responses must still yield one result.


def test_season_selection_requests_once_and_rejects_episode_and_wrong_season(selection, monkeypatch):
    names = ['Example.S01.720p.HDTV-GROUP', 'Example.S02.720p.HDTV-GROUP', 'Example.S01E02.720p.HDTV-GROUP']
    results, calls = search(selection, monkeypatch, names, mode='sponly')
    assert list(results) == [SEASON_RESULT]
    assert [r.name for r in results[SEASON_RESULT]] == names[:1]
    assert results[SEASON_RESULT][0].episodes == selection[2]
    assert calls == [{'Season': ['Example S01']}]


def test_multi_episode_release_remains_one_result(selection, monkeypatch):
    results, _ = search(selection, monkeypatch, ['Example.S01E02E03.720p.HDTV-GROUP'])
    assert list(results) == [MULTI_EP_RESULT]
    assert len(results[MULTI_EP_RESULT]) == 1
    assert results[MULTI_EP_RESULT][0].actual_episodes == [2, 3]
    assert results[MULTI_EP_RESULT][0].episodes == selection[2]


def test_quality_sort_and_forced_search_flags(selection, monkeypatch):
    names = ['Example.S01E02.HDTV-GROUP', 'Example.S01E02.1080p.WEB-DL-GROUP']
    results, _ = search(selection, monkeypatch, names, forced_search=True, download_current_quality=True)
    assert [r.name for r in results[2]] == list(reversed(names))
    assert all(r.download_current_quality for r in results[2])
    assert all(r.search_type == FORCED_SEARCH for r in results[2])


def test_manual_search_keeps_other_episode_for_user_review(selection, monkeypatch):
    names = ['Example.S01E04.720p.HDTV-GROUP']
    results, _ = search(selection, monkeypatch, names, manual_search=True)
    assert list(results) == [4]
    assert results[4][0].name == names[0]


def test_empty_search_has_no_results(selection, monkeypatch):
    results, _ = search(selection, monkeypatch, [])
    assert results == {}


@pytest.mark.parametrize('rows,expected', [
    ([], False), ([{'season': 1, 'episode': 2}], True),
    ([{'season': 0, 'episode': 1}, {'season': 1, 'episode': 2}], True),
    ([{'season': 1, 'episode': 2}, {'season': 0, 'episode': 1}], True),
    ([{'season': 1, 'episode': 2}, {'season': 1, 'episode': 3}], False),
    ([{'season': 0, 'episode': 1}, {'season': 0, 'episode': 2}], False),
])
def test_date_search_rejects_ambiguous_matches_except_same_day_special(selection, monkeypatch, rows, expected):
    from types import SimpleNamespace

    provider, series, episodes = selection
    series.air_by_date = True
    queries = []

    def select(query, args):
        queries.append((query, args))
        return rows

    monkeypatch.setattr('medusa.providers.generic_provider.DBConnection', lambda: SimpleNamespace(select=select))
    results, _ = search(selection, monkeypatch, ['Example.2026.12.02.720p.HDTV-GROUP'])
    assert bool(results) is expected
    assert len(queries) == 1
    assert queries[0][1][:2] == [series.indexer, series.series_id]
    if expected:
        assert list(results) == [2]
        assert results[2][0].episodes == episodes[:1]
        assert results[2][0].same_day_special is (len(rows) == 2)


def test_proper_search_deduplicates_across_terms_and_skips_unknown_series(selection, monkeypatch, app_config):
    from medusa.providers.generic_provider import GenericProvider
    from medusa.search import PROPER_SEARCH

    provider, series, episodes = selection
    app_config('showList', [series])
    provider.proper_strings = ['PROPER', 'REPACK']
    monkeypatch.setattr(series, 'get_all_possible_names', lambda **kwargs: {'Example'})
    monkeypatch.setattr(provider, '_get_episode_search_strings', GenericProvider._get_episode_search_strings.__get__(provider))
    calls = []

    def fetch(query, ep_obj):
        calls.append((query, ep_obj))
        return [{'title': 'Example.S01E02.PROPER.720p.HDTV-GROUP', 'link': 'https://example.test/42'}]

    monkeypatch.setattr(provider, 'search', fetch)
    candidates = [{'indexer': series.indexer, 'showid': series.series_id, 'season': 1, 'episode': 2},
                  {'indexer': series.indexer, 'showid': 999, 'season': 1, 'episode': 2}]
    results = provider.find_propers(candidates)
    assert len(results) == 1
    assert results[0].search_type == PROPER_SEARCH
    assert results[0].url == 'https://example.test/42'
    assert [query['Episode'] for query, _ in calls] == [['Example S01E02 PROPER'], ['Example S01E02 REPACK']]
    assert all(episode is episodes[0] for _, episode in calls)


def test_proper_candidate_with_missing_episode_is_skipped(selection, monkeypatch, app_config):
    from medusa.providers.generic_provider import GenericProvider
    from unittest.mock import Mock

    provider, series, _ = selection
    app_config('showList', [series])
    provider.proper_strings = ['PROPER']
    monkeypatch.setattr(provider, '_get_episode_search_strings', GenericProvider._get_episode_search_strings.__get__(provider))
    fetch = Mock()
    monkeypatch.setattr(provider, 'search', fetch)
    assert provider.find_propers([{'indexer': series.indexer, 'showid': series.series_id, 'season': 99, 'episode': 1}]) == []
    fetch.assert_not_called()


@pytest.mark.parametrize('error_name', ['InvalidNameException', 'InvalidShowException'])
def test_parser_error_skips_bad_release_without_hiding_valid_release(selection, monkeypatch, error_name):
    from medusa.name_parser import parser as parser_module

    original = NameParser.parse
    cached = []

    def parse(parser, name):
        if name == 'Invalid.Release':
            raise getattr(parser_module, error_name)('Invalid test release')
        return original(parser, name)

    monkeypatch.setattr(NameParser, 'parse', parse)
    monkeypatch.setattr(SearchResult, 'add_result_to_cache', lambda result, cache: cached.append((result.name, result.add_cache_entry)))
    results, _ = search(selection, monkeypatch, ['Invalid.Release', 'Example.S01E02.720p.HDTV-GROUP'])
    assert list(results) == [2]
    assert len(results[2]) == 1
    assert ('Invalid.Release', False) in cached
    assert ('Example.S01E02.720p.HDTV-GROUP', True) in cached


def test_dated_series_rejects_numbered_result_without_querying_air_dates(selection, monkeypatch):
    from unittest.mock import Mock

    selection[1].air_by_date = True
    database = Mock()
    monkeypatch.setattr('medusa.providers.generic_provider.DBConnection', database)
    results, _ = search(selection, monkeypatch, ['Example.S01E02.720p.HDTV-GROUP'])
    assert results == {}
    database.assert_not_called()


def test_scene_numbered_release_is_selected_instead_of_indexer_number(selection, monkeypatch):
    provider, series, episodes = selection
    series.scene = True
    episodes[0].scene_season, episodes[0].scene_episode = 3, 4
    episodes[1].scene_season, episodes[1].scene_episode = 3, 5
    monkeypatch.setattr(series, 'get_episode', lambda season, episode: episodes[0] if (season, episode) == (3, 4) else None)
    names = ['Example.S01E02.720p.HDTV-GROUP', 'Example.S03E04.720p.HDTV-GROUP']
    results, _ = search(selection, monkeypatch, names)
    assert [result.name for bucket in results.values() for result in bucket] == names[1:]


def test_numberless_release_is_not_an_episode_match(selection, monkeypatch):
    results, _ = search(selection, monkeypatch, ['Example.2026.12.02.720p.HDTV-GROUP'])
    assert results == {}
