# coding=utf-8
"""Tests for contextual release matching."""

from __future__ import unicode_literals

import unicodedata

from mock.mock import Mock, patch

import pytest

from medusa.name_parser.parser import InvalidNameException
from medusa.providers.generic_provider import GenericProvider
from medusa.search.release_matcher import (
    ReleaseMatch,
    ReleaseMatcher,
    extract_explicit_season,
    extract_strong_numbering,
    guessit_episode_numbers,
    has_explicit_non_video_extension,
    is_explicit_season_pack,
    normalize_release_text,
    normalize_to_tokens,
    tokens_contain_sequence,
)


SHOW_NAME = 'Alpha Chronicle'
OTHER_SHOW = 'Beta Chronicle'
EPISODE_TITLE = 'First Contact'
OTHER_EPISODE_TITLE = 'Second Wave'


def _episode(season, episode, name):
    ep = Mock()
    ep.season = season
    ep.episode = episode
    ep.name = name
    return ep


def _series(name, episodes, **kwargs):
    series = Mock()
    series.name = name
    series.is_anime = kwargs.get('is_anime', False)
    series.is_scene = kwargs.get('is_scene', False)
    series.air_by_date = kwargs.get('air_by_date', False)
    series.indexer = kwargs.get('indexer', 1)
    series.series_id = kwargs.get('series_id', 100)
    series.get_all_episodes.return_value = episodes
    return series


def _scene_episode(season, episode, scene_season, scene_episode, name):
    ep = _episode(season, episode, name)
    ep.scene_season = scene_season
    ep.scene_episode = scene_episode
    return ep


@pytest.fixture(autouse=True)
def mock_scene_exceptions():
    with patch('medusa.search.release_matcher.scene_exceptions.get_season_scene_exceptions', return_value=[]):
        yield


def _matcher(series, episodes):
    return ReleaseMatcher(series, episodes)


@pytest.fixture
def alpha_series():
    return _series(SHOW_NAME, [
        _episode(1, 1, EPISODE_TITLE),
        _episode(1, 2, OTHER_EPISODE_TITLE),
    ])


@pytest.fixture
def alpha_matcher(alpha_series):
    return _matcher(alpha_series, [_episode(1, 1, EPISODE_TITLE)])


def test_normalize_and_token_sequence():
    assert normalize_release_text("Alpha Chronicle") == 'alpha chronicle'
    assert normalize_to_tokens('[Uploader] Alpha.Chronicle') == ['uploader', 'alpha', 'chronicle']
    assert tokens_contain_sequence(['alpha', 'chronicle', 'first', 'contact'], ['alpha', 'chronicle']) is True
    assert tokens_contain_sequence(['beta', 'chronicle'], ['alpha', 'chronicle']) is False


def test_normalize_optional_plural_marker():
    """``(s)`` is an optional plural marker, not a separate token ``s``."""
    assert normalize_release_text('Example Place(s)') == 'example place'
    assert normalize_release_text('Example Place(S)') == 'example place'
    assert normalize_release_text('Example Places') == 'example places'
    assert normalize_release_text('Nature Series') == 'nature series'
    assert normalize_to_tokens('Example Place(s)') == ['example', 'place']
    assert normalize_to_tokens('Example Places') == ['example', 'places']


def test_normalize_optional_plural_with_punctuation():
    assert normalize_release_text('Example.Place(s), Nature') == 'example place nature'
    assert normalize_release_text('Example Place(s): Nature') == 'example place nature'
    assert normalize_to_tokens('Example Place(s), Nature') == ['example', 'place', 'nature']


def test_normalize_optional_plural_accents_and_apostrophes():
    assert normalize_release_text("Example Place(s) - L'Eau") == 'example place l eau'
    assert normalize_release_text('Example Place(s) - Côté') == 'example place cote'


def test_matcher_accepts_library_optional_plural_omitted_in_release():
    series = _series('Example Place(s)', [
        _episode(1, 1, 'Nature Episode Name'),
    ])
    matcher = _matcher(series, [_episode(1, 1, 'Nature Episode Name')])

    match = matcher.match('Example.Place.Nature.Episode.Name.mkv')
    assert match.matched is True


def test_matcher_accepts_release_optional_plural_when_library_omits_it():
    series = _series('Example Place', [
        _episode(1, 1, 'Nature Episode Name'),
    ])
    matcher = _matcher(series, [_episode(1, 1, 'Nature Episode Name')])

    match = matcher.match('Example.Place(s).Nature.Episode.Name.mkv')
    assert match.matched is True


def test_normalize_punctuation_variants():
    assert normalize_release_text('Alpha, Chronicle') == 'alpha chronicle'
    assert normalize_release_text('Alpha.Series') == 'alpha series'
    assert normalize_release_text('First Contact: Part One') == 'first contact part one'
    assert normalize_release_text('Alpha & Chronicle') == 'alpha chronicle'
    assert normalize_to_tokens('Alpha, Chronicle') == normalize_to_tokens('Alpha.Chronicle')


def test_extract_strong_numbering():
    assert extract_strong_numbering('Alpha.Chronicle.S01E02.Title') == (1, [2])
    assert extract_strong_numbering('Alpha.Chronicle.1x02.Title') == (1, [2])
    assert extract_strong_numbering('Alpha.Chronicle.site-1--group') is None


@pytest.mark.parametrize('release_name,expected', [
    ('Alpha.Chronicle.S01E02E03.Title', (1, [2, 3])),
    ('Alpha.Chronicle.S01E02-E03.Title', (1, [2, 3])),
    ('Alpha.Chronicle.S01E02.S01E03.Title', (1, [2, 3])),
    ('Alpha.Chronicle.S01E02-03.Title', (1, [2, 3])),
    ('Alpha.Chronicle.S01E02-1080p.Title', (1, [2])),
    ('Alpha.Chronicle.S01E02.S02E03.Title', (1, [2])),
])
def test_extract_strong_numbering_multi_episode(release_name, expected):
    assert extract_strong_numbering(release_name) == expected


def test_explicit_numbering_match(alpha_matcher):
    release = 'Alpha.Chronicle.S01E01.mkv'
    match = alpha_matcher.match(release)
    assert match.matched is True
    assert match.method == 'explicit_numbering'
    assert match.episodes == [1]


def test_explicit_numbering_without_title(alpha_matcher):
    release = 'Alpha.Chronicle.S01E01.1080p.WEB.mkv'
    match = alpha_matcher.match(release)
    assert match.matched is True
    assert match.method == 'explicit_numbering'


def test_explicit_numbering_conflict(alpha_matcher):
    release = 'Alpha.Chronicle.S01E02.First.Contact.mkv'
    match = alpha_matcher.match(release)
    assert match.matched is False
    assert match.reason == 'explicit_number_conflict'


def test_title_match_without_numbering(alpha_matcher):
    release = 'Alpha.Chronicle.-.Segment.-.First.Contact.-.suffix.mkv'
    match = alpha_matcher.match(release)
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.season == 1
    assert match.episodes == [1]


def test_prefix_before_series_title(alpha_matcher):
    release = '[Uploader] Alpha.Chronicle.-.First.Contact.mkv'
    match = alpha_matcher.match(release)
    assert match.matched is True
    assert match.method == 'episode_title'


def test_suffix_after_episode_title(alpha_matcher):
    release = 'Alpha.Chronicle.-.First.Contact.-.website-1--group.mkv'
    parsed = Mock()
    parsed.episode_numbers = [1]
    parsed.guess = {'episode': [1]}
    match = alpha_matcher.match(release, parsed_result=parsed)
    assert match.matched is True
    assert match.method == 'weak_number_ignored'


def test_weak_number_without_title_rejected(alpha_matcher):
    release = 'Alpha.Chronicle.-.website-1--group.mkv'
    parsed = Mock()
    parsed.episode_numbers = [1]
    parsed.guess = {'episode': [1]}
    match = alpha_matcher.match(release, parsed_result=parsed)
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_other_series_rejected():
    series = _series(OTHER_SHOW, [_episode(1, 1, EPISODE_TITLE)])
    matcher = _matcher(series, [_episode(1, 1, EPISODE_TITLE)])
    release = 'Beta.Chronicle.-.First.Contact.mkv'
    assert matcher.matches_series(release) is True
    matcher = _matcher(_series(SHOW_NAME, [_episode(1, 1, EPISODE_TITLE)]), [_episode(1, 1, EPISODE_TITLE)])
    match = matcher.match(release)
    assert match.matched is False
    assert match.reason == 'series_not_found'


def test_duplicate_episode_titles_rejected():
    episodes = [
        _episode(1, 1, 'Shared Title'),
        _episode(2, 1, 'Shared Title'),
    ]
    series = _series(SHOW_NAME, episodes)
    matcher = _matcher(series, [episodes[0]])
    release = 'Alpha.Chronicle.-.Shared.Title.mkv'
    match = matcher.match(release)
    assert match.matched is False
    assert match.reason == 'ambiguous_episode_title'


def test_short_series_title_not_matched_inside_unrelated_word():
    series = _series('Go', [_episode(1, 1, EPISODE_TITLE)])
    matcher = _matcher(series, [_episode(1, 1, EPISODE_TITLE)])
    release = 'Dragon.-.First.Contact.mkv'
    assert matcher.matches_series(release) is False


def test_unresolved_release_not_season_pack(alpha_matcher):
    release = 'Alpha.Chronicle.-.Unrelated.Segment.mkv'
    match = alpha_matcher.match(release)
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_explicit_season_pack_marker_rejected_for_single_episode(alpha_matcher):
    release = 'Alpha.Chronicle.Season.1.Complete.mkv'
    assert is_explicit_season_pack(release) is True
    match = alpha_matcher.match(release)
    assert match.matched is False
    assert match.reason == 'explicit_season_pack'


def test_matcher_without_single_target_uses_unsupported_reason(create_tvshow, create_tvepisode):
    series = create_tvshow(indexerid=1, name='Alpha Chronicle')
    episodes = [
        create_tvepisode(series, 1, 1, name='First Contact'),
        create_tvepisode(series, 1, 2, name='Second Contact'),
    ]
    matcher = ReleaseMatcher(series, episodes)
    match = matcher.match('Alpha Chronicle - First Contact.mkv')
    assert match.matched is False
    assert match.reason == 'unsupported_target'


@pytest.mark.parametrize('parsed, expected', [
    (None, []),
    ({'episode': 4}, [4]),
    ({'episode': [4, 5]}, [4, 5]),
    ({'episode': None}, []),
    ({}, []),
])
def test_guessit_episode_numbers_normalizes_dict_episode(parsed, expected):
    assert guessit_episode_numbers(parsed) == expected


def test_guessit_episode_numbers_uses_episode_numbers_attr():
    parsed = Mock(episode_numbers=[2], guess={})
    assert guessit_episode_numbers(parsed) == [2]


def test_guessit_episode_numbers_scalar_episode_numbers_attr():
    parsed = Mock(episode_numbers=3, guess={})
    assert guessit_episode_numbers(parsed) == [3]


def test_guessit_episode_numbers_from_guess_scalar():
    parsed = Mock(spec=[])  # no episode_numbers attribute
    parsed.guess = {'episode': 7}
    assert guessit_episode_numbers(parsed) == [7]


def test_non_video_extension_has_dedicated_rejection_reason(alpha_matcher):
    match = alpha_matcher.match('Alpha Chronicle - First Contact.nfo')
    assert match.matched is False
    assert match.reason == 'non_video_extension'


def test_rar_extension_is_not_rejected_as_non_video():
    assert not has_explicit_non_video_extension('Alpha Chronicle - First Contact.rar')


def test_multipart_rar_extension_is_not_rejected_as_non_video():
    assert not has_explicit_non_video_extension(
        'Alpha Chronicle - First Contact.part01.rar'
    )


def test_contextual_match_accepts_processable_rar_release(alpha_matcher):
    result = alpha_matcher.match('Alpha Chronicle - First Contact.part01.rar')
    assert result.matched is True
    assert result.reason != 'non_video_extension'


def test_contextual_matching_gate():
    assert GenericProvider._use_contextual_matching(True, [Mock()], 'eponly', 'episode') is True
    assert GenericProvider._use_contextual_matching(True, [Mock(), Mock()], 'eponly', 'episode') is False
    assert GenericProvider._use_contextual_matching(True, [Mock()], 'sponly', 'episode') is False
    assert GenericProvider._use_contextual_matching(True, [Mock()], 'eponly', 'season') is False
    assert GenericProvider._use_contextual_matching(False, [Mock()], 'eponly', 'episode') is False


def test_non_manual_path_uses_strict_parser_only():
    provider = GenericProvider('TestProvider')
    episode = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [episode])
    series.air_by_date = False
    series.sports = False

    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.S01E01.mkv'
    search_result.add_cache_entry = False
    search_result.result_wanted = True
    search_result.quality = 0
    search_result.episode_number = 1
    search_result.update_search_result = Mock()
    search_result.add_result_to_cache = Mock(return_value=None)

    parsed = Mock()
    parsed.series = series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [1]

    with patch.object(provider, '_check_auth'), \
         patch.object(provider, '_get_episode_search_strings', return_value=['Alpha Chronicle S01E01']), \
         patch.object(provider, 'search', return_value=[Mock()]), \
         patch.object(provider, 'get_result', return_value=search_result), \
         patch.object(provider, '_apply_contextual_manual_parse') as contextual_parse, \
         patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value.parse.return_value = parsed
        provider.find_search_results(
            series,
            [episode],
            'eponly',
            manual_search=False,
            manual_search_type='episode',
        )

    contextual_parse.assert_not_called()
    parser_cls.return_value.parse.assert_called_once_with(search_result.name)
    assert search_result.actual_season == 1
    assert search_result.actual_episodes == [1]


def test_scene_numbering_explicit_match():
    target = _scene_episode(2, 5, 1, 5, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target], is_scene=True)
    matcher = _matcher(series, [target])
    match = matcher.match('Alpha.Chronicle.S01E05.mkv')
    assert match.matched is True
    assert match.method == 'explicit_numbering'
    assert match.season == 2
    assert match.episodes == [5]


def test_season_exceptions_limited_to_target_season():
    season_five_alias = Mock(title='Season Five Alias')
    target = _episode(1, 1, EPISODE_TITLE)

    def season_exceptions(series, season):
        if season == 5:
            return [season_five_alias]
        return []

    with patch(
        'medusa.search.release_matcher.scene_exceptions.get_season_scene_exceptions',
        side_effect=season_exceptions,
    ):
        matcher = _matcher(_series(SHOW_NAME, [target]), [target])
        assert matcher.matches_series('Season.Five.Alias.-.First.Contact.mkv') is False


def test_contextual_strict_parse_disables_name_parser_cache():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.S01E01.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])

    parsed = Mock()
    parsed.series = series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [1]

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    strict_parser.parse.assert_called_once_with(
        search_result.name,
        cache_result=False,
        use_cache=False,
    )


def test_contextual_manual_parse_title_fallback():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha Chronicle - First Contact - suffix.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])

    strict_parser = Mock()
    strict_parser.parse.side_effect = InvalidNameException('strict parse failed')
    advisory_parser = Mock()
    advisory_parsed = Mock()
    advisory_parsed.episode_numbers = []
    advisory_parsed.guess = {}
    advisory_parser.parse.return_value = advisory_parsed

    matcher = _matcher(series, [target])
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.side_effect = [strict_parser, advisory_parser]
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_season == 1
    assert search_result.actual_episodes == [1]
    assert search_result.result_wanted is True
    # A title-only match is context-specific: it must not be persisted in the
    # provider cache, where other searches would reuse it as a provider result.
    assert search_result.add_cache_entry is False


def test_contextual_manual_parse_weak_number_match_not_cached():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.First.Contact.720p-1.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])

    strict_parser = Mock()
    strict_parser.parse.side_effect = InvalidNameException('strict parse failed')
    advisory_parser = Mock()
    advisory_parsed = Mock()
    advisory_parsed.episode_numbers = []
    advisory_parsed.guess = {'episode': 1}
    advisory_parser.parse.return_value = advisory_parsed

    matcher = _matcher(series, [target])
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.side_effect = [strict_parser, advisory_parser]
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_season == 1
    assert search_result.actual_episodes == [1]
    assert search_result.result_wanted is True
    assert search_result.add_cache_entry is False


def test_contextual_manual_parse_explicit_numbering_stays_cached():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.S01E01.First.Contact.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])

    strict_parser = Mock()
    strict_parser.parse.side_effect = InvalidNameException('strict parse failed')
    advisory_parser = Mock()
    advisory_parsed = Mock()
    advisory_parsed.episode_numbers = []
    advisory_parsed.guess = {}
    advisory_parser.parse.return_value = advisory_parsed

    matcher = _matcher(series, [target])
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.side_effect = [strict_parser, advisory_parser]
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_season == 1
    assert search_result.actual_episodes == [1]
    assert search_result.result_wanted is True
    # Explicit SxxExx numbering identifies the release on its own, so it may
    # still be persisted in the provider cache.
    assert search_result.add_cache_entry is True


def test_contextual_manual_parse_explicit_conflict():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.S01E02.First.Contact.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target, _episode(1, 2, OTHER_EPISODE_TITLE)])

    parsed = Mock()
    parsed.series = series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [2]

    matcher = _matcher(series, [target])
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value.parse.return_value = parsed
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is False

    assert search_result.result_wanted is False
    assert search_result.add_cache_entry is False


def test_contextual_manual_parse_wrong_series_strict_path():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Beta.Chronicle.S01E01.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target], series_id=100)

    other_series = Mock()
    other_series.indexer = 1
    other_series.series_id = 200

    parsed = Mock()
    parsed.series = other_series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [1]

    matcher = _matcher(series, [target])
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value.parse.return_value = parsed
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is False

    assert search_result.result_wanted is False
    assert search_result.add_cache_entry is False


def test_contextual_manual_parse_rejects_non_video_extension():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.-.First.Contact.nfo'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])
    matcher = _matcher(series, [target])

    assert provider._apply_contextual_manual_parse(
        search_result, series, target, matcher) is False
    assert search_result.result_wanted is False
    assert search_result.add_cache_entry is False


def test_build_minimal_parse_result_uses_parse_method():
    series = _series(SHOW_NAME, [_episode(1, 1, EPISODE_TITLE)], is_anime=True)
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls, \
         patch('medusa.providers.generic_provider.guessit.guessit', return_value={}) as guessit_mock:
        parser_instance = parser_cls.return_value
        parser_instance.to_parse_result.return_value = Mock()
        GenericProvider._build_minimal_parse_result('release.mkv', series, 'anime')

    guessit_mock.assert_called_once_with('release.mkv', dict(show_type='anime', contextual_manual=True))
    parser_cls.assert_called_once_with(series=series, parse_method='anime', contextual_manual=True)


def test_find_search_results_reuses_single_contextual_matcher():
    provider = GenericProvider('TestProvider')
    episode = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [episode])
    series.air_by_date = False
    series.sports = False

    search_result_one = Mock()
    search_result_one.name = 'Alpha.Chronicle.-.First.Contact.one.mkv'
    search_result_one.add_cache_entry = False
    search_result_one.result_wanted = True
    search_result_one.quality = 0
    search_result_one.episode_number = 1
    search_result_one.update_search_result = Mock()
    search_result_one.add_result_to_cache = Mock(return_value=None)

    search_result_two = Mock()
    search_result_two.name = 'Alpha.Chronicle.-.First.Contact.two.mkv'
    search_result_two.add_cache_entry = False
    search_result_two.result_wanted = True
    search_result_two.quality = 0
    search_result_two.episode_number = 1
    search_result_two.update_search_result = Mock()
    search_result_two.add_result_to_cache = Mock(return_value=None)

    match = ReleaseMatch(matched=True, season=1, episodes=[1], method='episode_title')
    matcher_instance = Mock()
    matcher_instance.match.return_value = match

    with patch.object(provider, '_check_auth'), \
         patch.object(provider, '_get_episode_search_strings', return_value=['Alpha Chronicle']), \
         patch.object(provider, 'search', return_value=[Mock(), Mock()]), \
         patch.object(provider, 'get_result', side_effect=[search_result_one, search_result_two]), \
         patch('medusa.providers.generic_provider.ReleaseMatcher', return_value=matcher_instance) as matcher_cls, \
         patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        strict_parser = Mock()
        strict_parser.parse.side_effect = InvalidNameException('strict parse failed')
        advisory_parser = Mock()
        advisory_parsed = Mock()
        advisory_parsed.episode_numbers = []
        advisory_parsed.guess = {}
        advisory_parser.parse.return_value = advisory_parsed
        parser_cls.side_effect = [strict_parser, advisory_parser, strict_parser, advisory_parser]

        provider.find_search_results(
            series,
            [episode],
            'eponly',
            manual_search=True,
            manual_search_type='episode',
        )

    matcher_cls.assert_called_once_with(series, [episode])
    assert matcher_instance.match.call_count == 2


def test_find_search_results_title_only_match_not_cached():
    provider = GenericProvider('TestProvider')
    episode = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [episode])
    series.air_by_date = False
    series.sports = False

    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.-.First.Contact.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True
    search_result.quality = 0
    search_result.episode_number = 1
    search_result.update_search_result = Mock()
    search_result.add_result_to_cache = Mock(return_value=None)

    with patch.object(provider, '_check_auth'), \
         patch.object(provider, '_get_episode_search_strings', return_value=['Alpha Chronicle']), \
         patch.object(provider, 'search', return_value=[Mock()]), \
         patch.object(provider, 'get_result', return_value=search_result), \
         patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        strict_parser = Mock()
        strict_parser.parse.side_effect = InvalidNameException('strict parse failed')
        advisory_parser = Mock()
        advisory_parsed = Mock()
        advisory_parsed.episode_numbers = []
        advisory_parsed.guess = {}
        advisory_parser.parse.return_value = advisory_parsed
        parser_cls.side_effect = [strict_parser, advisory_parser]

        final_results = provider.find_search_results(
            series,
            [episode],
            'eponly',
            manual_search=True,
            manual_search_type='episode',
        )

    assert final_results[1] == [search_result]
    assert search_result.result_wanted is True
    # The title-only match is only valid for this manual search and must not
    # create a provider cache entry.
    assert search_result.add_cache_entry is False
    search_result.add_result_to_cache.assert_called_once_with(provider.cache)


EXAMPLE_SHOW = 'Example Show'
EXAMPLE_EPISODE = 'Episode Name'
EXAMPLE_OTHER_EPISODE = 'Another Episode'


@pytest.fixture
def example_show_matcher():
    target = _episode(1, 5, EXAMPLE_EPISODE)
    series = _series(EXAMPLE_SHOW, [
        target,
        _episode(1, 4, EXAMPLE_OTHER_EPISODE),
    ])
    return _matcher(series, [target])


def test_unnumbered_release_with_correct_titles_accepts_requested_episode(example_show_matcher):
    match = example_show_matcher.match('Example.Show.Episode.Name.FR.mp4')
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.season == 1
    assert match.episodes == [5]


def test_unnumbered_wrong_episode_title_is_rejected(example_show_matcher):
    match = example_show_matcher.match('Example.Show.Another.Episode.FR.mp4')
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_accented_series_name_matches_ascii_fold():
    target = _episode(1, 5, EXAMPLE_EPISODE)
    series = _series('Série Exemple', [target])
    matcher = _matcher(series, [target])
    match = matcher.match('Serie.Exemple.Episode.Name.mkv')
    assert match.matched is True
    assert match.method == 'episode_title'


def test_accented_episode_title_nfc_and_nfd():
    target = _episode(1, 5, 'À la découverte')
    series = _series(EXAMPLE_SHOW, [target])
    matcher = _matcher(series, [target])

    composed = matcher.match('Example.Show.A.la.decouverte.mp4')
    assert composed.matched is True
    assert composed.method == 'episode_title'

    decomposed_title = unicodedata.normalize('NFD', 'À la découverte')
    nfd_target = _episode(1, 5, decomposed_title)
    nfd_series = _series(EXAMPLE_SHOW, [nfd_target])
    nfd_matcher = _matcher(nfd_series, [nfd_target])
    nfd_match = nfd_matcher.match('Example.Show.A.la.decouverte.mp4')
    assert nfd_match.matched is True


def test_typographic_and_ascii_apostrophes_match():
    target = _episode(1, 5, 'L\u2019histoire secrète')
    series = _series(EXAMPLE_SHOW, [target])
    matcher = _matcher(series, [target])
    match = matcher.match("Example.Show.L'histoire.secrete.mp4")
    assert match.matched is True
    assert match.method == 'episode_title'


def test_colon_in_series_title_is_ignored_as_punctuation():
    target = _episode(1, 5, EXAMPLE_EPISODE)
    series = _series('Example : Documentary Series', [target])
    matcher = _matcher(series, [target])
    match = matcher.match('Example.Documentary.Series.Episode.Name.mkv')
    assert match.matched is True
    assert match.method == 'episode_title'


def test_explicit_matching_numbering_is_accepted(example_show_matcher):
    match = example_show_matcher.match('Example.Show.S01E05.Episode.Name.mkv')
    assert match.matched is True
    assert match.method == 'explicit_numbering'
    assert match.episodes == [5]


def test_explicit_conflicting_numbering_is_rejected_even_with_title(example_show_matcher):
    match = example_show_matcher.match('Example.Show.S01E04.Episode.Name.mp4')
    assert match.matched is False
    assert match.reason == 'explicit_number_conflict'


def test_weak_unrelated_numbers_do_not_match_without_title(example_show_matcher):
    parsed = Mock()
    parsed.episode_numbers = [1]
    parsed.guess = {'episode': [1], 'year': 2020, 'screen_size': '1080p'}
    match = example_show_matcher.match(
        'Example.Show.website-1.channel-2.2020.1080p.mkv',
        parsed_result=parsed,
    )
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_no_numbering_and_no_title_is_never_a_season_pack(example_show_matcher):
    match = example_show_matcher.match('Example.Show.FR.mp4')
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'
    assert match.reason not in ('implicit_season_pack', 'explicit_season_pack', 'unsupported_target')


DOCUMENTARY_SHOW = 'Example Documentary'
HIDDEN_STORY = 'The Hidden Story'
FIRST_CASE = 'The First Case'


@pytest.fixture
def documentary_matcher():
    target = _episode(1, 5, HIDDEN_STORY)
    series = _series(DOCUMENTARY_SHOW, [
        target,
        _episode(1, 4, FIRST_CASE),
    ])
    return _matcher(series, [target])


def test_unnumbered_series_then_episode_title_accepts(documentary_matcher):
    match = documentary_matcher.match('Example.Documentary.The.Hidden.Story.FR.mp4')
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.season == 1
    assert match.episodes == [5]


def test_unnumbered_episode_title_then_series_accepts(documentary_matcher):
    match = documentary_matcher.match('The.Hidden.Story.Example.Documentary.mp4')
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.episodes == [5]


def test_wrong_series_with_requested_episode_title_is_rejected(documentary_matcher):
    match = documentary_matcher.match('Another.Documentary.The.Hidden.Story.mp4')
    assert match.matched is False
    assert match.reason == 'series_not_found'


def test_wrong_episode_title_on_requested_series_is_rejected(documentary_matcher):
    match = documentary_matcher.match('Example.Documentary.The.First.Case.mp4')
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_accented_series_and_episode_match_ascii_folded_release():
    target = _episode(1, 5, 'À la découverte')
    series = _series('Série Exemple', [target])
    matcher = _matcher(series, [target])
    match = matcher.match('Serie.Exemple.A.la.decouverte.mp4')
    assert match.matched is True
    assert match.method == 'episode_title'


def test_combining_marks_in_release_match_composed_library_titles():
    target = _episode(1, 5, 'À la découverte')
    series = _series('Série Exemple', [target])
    matcher = _matcher(series, [target])
    combining_grave = '\u0300'
    combining_acute = '\u0301'
    nfd_release = (
        'Se' + combining_acute + 'rie.Exemple.A' + combining_grave + '.la.decouverte.mp4'
    )
    assert nfd_release != unicodedata.normalize('NFC', nfd_release)
    match = matcher.match(nfd_release)
    assert match.matched is True
    assert match.method == 'episode_title'


def test_apostrophe_variants_match_requested_episode_title():
    target = _episode(1, 5, 'L\u2019histoire secrète')
    series = _series(DOCUMENTARY_SHOW, [target])
    matcher = _matcher(series, [target])
    match = matcher.match("Example.Documentary.L'histoire.secrete.mp4")
    assert match.matched is True
    assert match.method == 'episode_title'


def test_colon_punctuation_in_series_title_is_ignored():
    target = _episode(1, 5, HIDDEN_STORY)
    series = _series('Example : Documentary', [target])
    matcher = _matcher(series, [target])
    match = matcher.match('Example.Documentary.The.Hidden.Story.mp4')
    assert match.matched is True
    assert match.method == 'episode_title'


def test_prefix_and_suffix_around_contiguous_titles_accepts(documentary_matcher):
    match = documentary_matcher.match(
        'Archive.Example.Documentary.The.Hidden.Story.FR.1080p.mp4'
    )
    assert match.matched is True
    assert match.method == 'episode_title'


def test_interleaved_series_tokens_are_rejected(documentary_matcher):
    match = documentary_matcher.match('Example.The.Documentary.Hidden.Story.mp4')
    assert match.matched is False
    assert match.reason == 'series_not_found'


def test_series_only_unnumbered_release_is_not_the_requested_episode(documentary_matcher):
    match = documentary_matcher.match('Example.Documentary.FR.mp4')
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_episode_title_only_release_is_rejected(documentary_matcher):
    match = documentary_matcher.match('The.Hidden.Story.FR.mp4')
    assert match.matched is False
    assert match.reason == 'series_not_found'


def test_explicit_numbering_with_matching_title_is_accepted(documentary_matcher):
    match = documentary_matcher.match(
        'Example.Documentary.S01E05.The.Hidden.Story.mp4'
    )
    assert match.matched is True
    assert match.method == 'explicit_numbering'
    assert match.episodes == [5]


def test_explicit_conflicting_numbering_is_not_overridden_by_title(documentary_matcher):
    match = documentary_matcher.match(
        'Example.Documentary.S01E04.The.Hidden.Story.mp4'
    )
    assert match.matched is False
    assert match.reason == 'explicit_number_conflict'


def test_duplicate_episode_title_in_library_is_ambiguous():
    episodes = [
        _episode(1, 5, HIDDEN_STORY),
        _episode(2, 1, HIDDEN_STORY),
    ]
    series = _series(DOCUMENTARY_SHOW, episodes)
    matcher = _matcher(series, [episodes[0]])
    match = matcher.match('Example.Documentary.The.Hidden.Story.mp4')
    assert match.matched is False
    assert match.reason == 'ambiguous_episode_title'


def test_tokens_between_contiguous_series_and_episode_sequences_currently_match(documentary_matcher):
    # Extra tokens between the two contiguous sequences are currently accepted.
    # Tightening that leftover belongs in a follow-up, not this PR.
    match = documentary_matcher.match(
        'Example.Documentary.Channel.Name.The.Hidden.Story.mp4'
    )
    assert match.matched is True
    assert match.method == 'episode_title'


BROADCAST_SHOW = 'Example Show'
BROADCAST_EPISODE = 'Requested Episode Title'
BROADCAST_OTHER_EPISODE = 'Other Episode Title'


@pytest.fixture
def broadcast_matcher():
    target = _episode(19, 1, BROADCAST_EPISODE)
    series = _series(BROADCAST_SHOW, [
        target,
        _episode(17, 1, BROADCAST_OTHER_EPISODE),
    ])
    return _matcher(series, [target])


def test_extract_explicit_season():
    assert extract_explicit_season('Example.Show.-.Saison.19.-.Title.mp4') == 19
    assert extract_explicit_season('Example.Show.-.Season.17.-.Title.mp4') == 17
    assert extract_explicit_season('Example.Show.S19E01.Title.mp4') is None
    assert extract_explicit_season('Example.Show.Requested.Episode.Title.mp4') is None


def test_broadcast_saison_and_title_accepts_requested_episode(broadcast_matcher):
    match = broadcast_matcher.match(
        'Example Show - Saison 19 - Requested Episode Title_Channel 5_2025_07_18_21_00.mp4'
    )
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.season == 19
    assert match.episodes == [1]


def test_broadcast_same_date_wrong_season_and_title_rejected(broadcast_matcher):
    match = broadcast_matcher.match(
        'Example Show - Saison 17 - Other Episode Title_Channel 5_2025_07_18_21_50.mp4'
    )
    assert match.matched is False
    assert match.reason == 'explicit_season_conflict'


def test_explicit_saison_conflict_not_overridden_by_episode_title(broadcast_matcher):
    match = broadcast_matcher.match(
        'Example Show - Saison 17 - Requested Episode Title_Channel 5_2025_07_18_21_00.mp4'
    )
    assert match.matched is False
    assert match.reason == 'explicit_season_conflict'


def test_matching_saison_with_requested_title_accepts(broadcast_matcher):
    match = broadcast_matcher.match(
        'Example.Show.-.Saison.19.-.Requested.Episode.Title.mp4'
    )
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.season == 19
    assert match.episodes == [1]


def test_explicit_sxxeyy_conflict_still_rejected_with_title(broadcast_matcher):
    match = broadcast_matcher.match(
        'Example.Show.S19E02.Requested.Episode.Title.mp4'
    )
    assert match.matched is False
    assert match.reason == 'explicit_number_conflict'


def test_broadcast_prefix_suffix_around_saison_and_title_accepts(broadcast_matcher):
    match = broadcast_matcher.match(
        '[Uploader] Example Show - Saison 19 - Requested Episode Title_Channel 5_2025_07_18_21_00.mp4'
    )
    assert match.matched is True
    assert match.method == 'episode_title'
    assert match.season == 19
    assert match.episodes == [1]


def test_contextual_fallback_parse_failure_rejects_only_this_release():
    """A failing minimal parse (multi-season name) must not abort result processing."""
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha Chronicle - First Contact - S01-S02.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])

    failing_parser = Mock()
    failing_parser.parse.side_effect = InvalidNameException('strict parse failed')

    matcher = _matcher(series, [target])
    with patch('medusa.providers.generic_provider.NameParser') as parser_cls, \
            patch.object(GenericProvider, '_build_minimal_parse_result',
                         side_effect=InvalidNameException('multi-season')):
        parser_cls.side_effect = [failing_parser, failing_parser]
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is False

    assert search_result.result_wanted is False
    assert search_result.add_cache_entry is False


def test_reliable_match_restores_requested_numbering():
    """An explicit SxxExx match keeps the requested episode even if parsing drifted."""
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.S01E01.Second.Wave.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    target.scene_episode = None
    series = _series(SHOW_NAME, [target, _episode(1, 2, OTHER_EPISODE_TITLE)])

    parsed = Mock()
    parsed.series = series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [2]

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_season == 1
    assert search_result.actual_episodes == [1]


def test_reliable_match_keeps_multi_episode_numbering():
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.S01E01E02.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 1, EPISODE_TITLE)
    target.scene_episode = None
    series = _series(SHOW_NAME, [target])

    parsed = Mock()
    parsed.series = series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [1, 2]

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_episodes == [1, 2]


@pytest.mark.parametrize('release_name', [
    'Alpha.Chronicle.S01E02.S01E03.mkv',
    'Alpha.Chronicle.S01E02-03.mkv',
])
def test_reliable_match_accepts_second_episode_of_multi_episode_release(release_name):
    provider = GenericProvider('TestProvider')
    search_result = Mock()
    search_result.name = release_name
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    target = _episode(1, 3, EPISODE_TITLE)
    target.scene_episode = None
    series = _series(SHOW_NAME, [target])

    parsed = Mock()
    parsed.series = series
    parsed.quality = 1
    parsed.release_group = 'GROUP'
    parsed.version = -1
    parsed.season_number = 1
    parsed.episode_numbers = [2, 3]

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_episodes == [2, 3]


def test_explicit_multi_episode_scene_numbers_map_to_library_numbers():
    """Scene numbered releases keep every episode, converted to library numbering."""
    target = _scene_episode(1, 5, 1, 2, EPISODE_TITLE)
    following = _scene_episode(1, 6, 1, 3, 'Second Wave')
    series = _series(SHOW_NAME, [target, following], is_scene=True)
    matcher = _matcher(series, [target])

    match = matcher.match('Alpha.Chronicle.S01E02E03.mkv')

    assert match.matched
    assert match.method == 'explicit_numbering'
    assert match.season == 1
    assert match.episodes == [5, 6]


def test_explicit_multi_episode_unmapped_scene_number_keeps_requested_episode():
    target = _scene_episode(1, 5, 1, 2, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target], is_scene=True)
    matcher = _matcher(series, [target])

    match = matcher.match('Alpha.Chronicle.S01E02E03.mkv')

    assert match.matched
    assert match.episodes == [5]


def test_scene_season_exceptions_are_candidates():
    """Season scene exceptions are keyed by scene season for scene numbered shows."""
    scene_alias = Mock(title='Alpha Saga')
    target = _scene_episode(2, 1, 3, 1, EPISODE_TITLE)

    def season_exceptions(series, season):
        return [scene_alias] if season == 3 else []

    with patch(
        'medusa.search.release_matcher.scene_exceptions.get_season_scene_exceptions',
        side_effect=season_exceptions,
    ):
        matcher = _matcher(_series(SHOW_NAME, [target], is_scene=True), [target])
        assert matcher.matches_series('Alpha.Saga.-.First.Contact.mkv') is True


def test_all_possible_series_names_are_candidates():
    """Country-code variants used by provider search strings are accepted too."""
    target = _episode(1, 1, EPISODE_TITLE)
    target.scene_season = None
    series = _series(SHOW_NAME, [target])
    series.get_all_possible_names.return_value = {SHOW_NAME, 'Alpha Chronicle (US)'}

    matcher = _matcher(series, [target])
    assert matcher.matches_series('Alpha.Chronicle.US.-.First.Contact.mkv') is True
    series.get_all_possible_names.assert_any_call(season=-1)
    series.get_all_possible_names.assert_any_call(season=1)


def test_valid_sxxexx_is_not_replaced_by_comma_marker():
    import medusa.name_parser.guessit_parser as guessit_parser

    result = guessit_parser.guessit('Show Name - S03E04 - Chapitre 1, 2 (720p).mkv', cached=False)
    assert result.get('season') == 3
    assert result.get('episode') == 4


def test_extract_strong_numbering_four_digit_season():
    """Year-numbered seasons (S2022E04) are explicit numbering too."""
    assert extract_strong_numbering('Alpha.Chronicle.S2022E04.720p.HDTV') == (2022, [4])
    assert extract_strong_numbering('Alpha.Chronicle.S2022E04E05.720p') == (2022, [4, 5])
    # Resolutions and ``NxM`` tokens must not become numbering.
    assert extract_strong_numbering('Alpha.Chronicle.1920x1080.First.Contact') is None
    assert extract_strong_numbering('Alpha.Chronicle.2048x858.First.Contact') is None


def test_four_digit_season_explicit_numbering_match():
    """An explicit S2022E04 marker accepts the requested year-numbered episode."""
    target = _episode(2022, 4, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target, _episode(2022, 5, OTHER_EPISODE_TITLE)])
    matcher = _matcher(series, [target])

    match = matcher.match('Alpha.Chronicle.S2022E04.720p.HDTV.x264-GRP')
    assert match.matched is True
    assert match.method == 'explicit_numbering'
    assert (match.season, match.episodes) == (2022, [4])


def test_four_digit_season_explicit_conflict_not_overridden_by_title():
    """A conflicting S2022E05 marker is not overridden by the requested episode title."""
    target = _episode(2022, 4, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target, _episode(2022, 5, OTHER_EPISODE_TITLE)])
    matcher = _matcher(series, [target])

    match = matcher.match('Alpha.Chronicle.S2022E05.First.Contact.720p')
    assert match.matched is False
    assert match.reason == 'explicit_number_conflict'


def test_underscore_separated_explicit_numbering_is_recognized():
    """SxxExx after underscores must still veto a conflicting title match."""
    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target, _episode(1, 2, OTHER_EPISODE_TITLE)])
    matcher = _matcher(series, [target])

    assert extract_strong_numbering('Alpha_Chronicle_S01E02_First_Contact.mkv') == (1, [2])
    match = matcher.match('Alpha_Chronicle_S01E02_First_Contact.mkv')
    assert match.matched is False
    assert match.reason == 'explicit_number_conflict'


def test_episode_title_must_not_reuse_series_name_tokens():
    """Series-only releases cannot satisfy an episode title carved from the series name."""
    target = _episode(1, 1, 'Chronicle')
    series = _series(SHOW_NAME, [target])
    matcher = _matcher(series, [target])

    match = matcher.match('Alpha.Chronicle.FR.mp4')
    assert match.matched is False
    assert match.reason == 'episode_title_not_found'


def test_competing_longer_episode_title_rejects_prefix_match():
    """A longer library title present in the release vetoes the shorter prefix."""
    target = _episode(1, 1, EPISODE_TITLE)
    longer = _episode(1, 2, 'First Contact Part Two')
    series = _series(SHOW_NAME, [target, longer])
    matcher = _matcher(series, [target])

    match = matcher.match('Alpha.Chronicle.First.Contact.Part.Two.mkv')
    assert match.matched is False
    assert match.reason == 'competing_episode_title'


def test_different_series_from_strict_parse_is_rejected():
    """A confirmed spin-off/different series must not fall through to title matching."""
    provider = GenericProvider('TestProvider')
    target = _episode(1, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target])
    other = _series('Alpha Chronicle North', [target], series_id=200)
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.North.First.Contact.mkv'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    parsed = Mock()
    parsed.series = other
    parsed.season_number = 1
    parsed.episode_numbers = [1]
    parsed.quality = None
    parsed.release_group = None
    parsed.version = -1

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls:
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is False

    assert search_result.result_wanted is False


def test_air_date_strict_match_is_retained():
    """Manual search keeps a strict air-date identity without SxxExx in the filename."""
    provider = GenericProvider('TestProvider')
    target = _episode(2010, 1, EPISODE_TITLE)
    series = _series(SHOW_NAME, [target], air_by_date=True)
    search_result = Mock()
    search_result.name = 'Alpha.Chronicle.2010.11.23.HDTV.720p.x264-Group'
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    parsed = Mock()
    parsed.series = series
    parsed.season_number = 2010
    parsed.episode_numbers = [1]
    parsed.is_air_by_date = True
    parsed.ab_episode_numbers = []
    parsed.quality = None
    parsed.release_group = None
    parsed.version = -1

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls, \
            patch('medusa.providers.generic_provider.extract_strong_numbering', return_value=None):
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is True

    assert search_result.actual_season == 2010
    assert search_result.actual_episodes == [1]


@pytest.mark.parametrize('release_name,expected', [
    # The date is a rebroadcast date: the requested episode title still wins.
    ('Alpha.Chronicle.First.Contact.2010.11.30.HDTV.720p.x264-Group', True),
    # Only a date that maps to another episode: rejected.
    ('Alpha.Chronicle.2010.11.30.HDTV.720p.x264-Group', False),
])
def test_air_date_of_another_episode_needs_the_requested_title(release_name, expected):
    """A conflicting air date never matches alone; the exact episode title is required."""
    provider = GenericProvider('TestProvider')
    target = _episode(2010, 1, EPISODE_TITLE)
    other = _episode(2010, 2, 'Second Wave')
    series = _series(SHOW_NAME, [target, other], air_by_date=True)
    search_result = Mock()
    search_result.name = release_name
    search_result.add_cache_entry = True
    search_result.result_wanted = True

    parsed = Mock()
    parsed.series = series
    parsed.season_number = 2010
    parsed.episode_numbers = [2]
    parsed.is_air_by_date = True
    parsed.ab_episode_numbers = []
    parsed.quality = None
    parsed.release_group = None
    parsed.version = -1
    parsed.guess = {}

    strict_parser = Mock()
    strict_parser.parse.return_value = parsed
    matcher = _matcher(series, [target])

    with patch('medusa.providers.generic_provider.NameParser') as parser_cls, \
            patch('medusa.providers.generic_provider.extract_strong_numbering', return_value=None):
        parser_cls.return_value = strict_parser
        assert provider._apply_contextual_manual_parse(
            search_result, series, target, matcher) is expected

    if expected:
        assert search_result.actual_season == 2010
        assert search_result.actual_episodes == [1]
        # A title-only match is never cached as a provider-confirmed episode.
        assert search_result.add_cache_entry is False
    else:
        assert search_result.result_wanted is False


def test_year_numbered_sxxexx_not_replaced_by_broadcast_comma():
    import medusa.name_parser.guessit_parser as guessit_parser

    result = guessit_parser.guessit(
        'Show Name S2022E04 - 11, 10 - Episode Title.mkv',
        dict(contextual_manual=True),
        cached=False,
    )
    assert result.get('season') == 2022
    assert result.get('episode') == 4
