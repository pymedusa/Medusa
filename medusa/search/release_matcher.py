# coding=utf-8
"""Contextual release matching for manual episode search."""

from __future__ import unicode_literals

import logging
import os
import re
import unicodedata

from medusa import scene_exceptions
from medusa.logger.adapters.style import BraceAdapter
from medusa.name_parser.series_name import strip_optional_plural_marker

from six import text_type

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

MIN_EPISODE_TITLE_LENGTH = 3

# Separator-aware boundaries: `\b` fails between `_` and `S`/`E`, so
# `Alpha_Chronicle_S01E02_Title` would miss the conflict check.
_SEP_START = r'(?<![0-9A-Za-z])'
_SEP_END = r'(?![0-9A-Za-z])'

STRONG_EPISODE_PATTERNS = [
    # Multi-episode markers (S01E01E02, S01E01-E02) list every episode.
    # Four-digit seasons cover year-numbered shows (S2022E04).
    re.compile(
        _SEP_START + r'S(?P<season>\d{1,2}|\d{4})[ ._-]*E(?P<episode>\d{1,3})'
        r'(?P<more>(?:-?E\d{1,3})*)(?:-(?P<range_end>\d{1,3}))?' + _SEP_END,
        re.IGNORECASE,
    ),
    re.compile(
        _SEP_START + r'(?P<season>\d{1,2})x(?P<episode>\d{1,3})' + _SEP_END,
        re.IGNORECASE,
    ),
    re.compile(
        _SEP_START + r'season[ ._-]*(?P<season>\d+).*?episode[ ._-]*(?P<episode>\d+)' + _SEP_END,
        re.IGNORECASE,
    ),
    re.compile(
        _SEP_START + r'saison[ ._-]*(?P<season>\d+).*?episode[ ._-]*(?P<episode>\d+)' + _SEP_END,
        re.IGNORECASE,
    ),
]

# Season-only markers used as veto/constraint, never as sole acceptance proof.
EXPLICIT_SEASON_PATTERNS = [
    re.compile(_SEP_START + r'season[ ._-]*(?P<season>\d+)' + _SEP_END, re.IGNORECASE),
    re.compile(_SEP_START + r'saison[ ._-]*(?P<season>\d+)' + _SEP_END, re.IGNORECASE),
]

SEASON_PACK_PATTERNS = [
    re.compile(_SEP_START + r's(?P<season>\d{1,2})[ ._-]*complete' + _SEP_END, re.IGNORECASE),
    re.compile(_SEP_START + r'season[ ._-]*(?P<season>\d+)[ ._-]*complete' + _SEP_END, re.IGNORECASE),
    re.compile(_SEP_START + r'saison[ ._-]*(?P<season>\d+)[ ._-]*complete' + _SEP_END, re.IGNORECASE),
    re.compile(_SEP_START + r'season[ ._-]*pack' + _SEP_END, re.IGNORECASE),
]

NON_VIDEO_EXTENSIONS = {
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp',
    '.nfo', '.sfv', '.txt', '.url', '.exe', '.com', '.bat',
    '.srt', '.sub', '.idx', '.zip', '.7z',
}


class ReleaseMatch(object):
    """Result of contextual release matching."""

    __slots__ = ('matched', 'season', 'episodes', 'method', 'reason')

    def __init__(self, matched=False, season=None, episodes=None, method=None, reason=None):
        self.matched = matched
        self.season = season
        self.episodes = episodes or []
        self.method = method
        self.reason = reason


def normalize_release_text(text):
    """Normalize text for token-sequence comparison."""
    if not text:
        return ''

    text = unicodedata.normalize('NFKD', text_type(text))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    # Same optional plural contract as series-name comparison: strip "(s)" before
    # punctuation folding so it does not become a stray "s" token.
    text = strip_optional_plural_marker(text)
    text = text.replace("'", ' ').replace('\u2019', ' ').replace('`', ' ')
    text = text.casefold()
    text = re.sub(r'[\W_]+', ' ', text, flags=re.UNICODE)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def normalize_to_tokens(text):
    """Return normalized whitespace-delimited tokens."""
    normalized = normalize_release_text(text)
    if not normalized:
        return []
    return normalized.split(' ')


def tokens_contain_sequence(haystack_tokens, needle_tokens):
    """Return True when needle_tokens appear as a contiguous token subsequence."""
    return find_token_sequence(haystack_tokens, needle_tokens) is not None


def find_token_sequence(haystack_tokens, needle_tokens):
    """Return the start index of ``needle_tokens`` in ``haystack_tokens``, or ``None``."""
    if not needle_tokens:
        return None

    if len(needle_tokens) > len(haystack_tokens):
        return None

    width = len(needle_tokens)
    for index in range(len(haystack_tokens) - width + 1):
        if haystack_tokens[index:index + width] == needle_tokens:
            return index
    return None


def token_spans_overlap(first_start, first_width, second_start, second_width):
    """Return True when two token spans share at least one token index."""
    if first_start is None or second_start is None:
        return False
    first_end = first_start + first_width
    second_end = second_start + second_width
    return first_start < second_end and second_start < first_end


# Repeated marker for the same season right after a match (S01E02.S01E03).
_REPEATED_EPISODE_MARKER = r'[ ._-]*S0*{season}[ ._-]*E(?P<episode>\d{{1,3}})' + _SEP_END


def extract_strong_numbering(release_name):
    """Extract season and episode from reliable TV numbering patterns.

    Multi-episode releases list every episode: ``S01E01E02``, ``S01E01-E02``,
    dash ranges (``S01E02-03``) and repeated markers (``S01E02.S01E03``).
    """
    for pattern in STRONG_EPISODE_PATTERNS:
        match = pattern.search(release_name)
        if match:
            season = int(match.group('season'))
            episodes = [int(match.group('episode'))]
            groups = match.groupdict()
            if groups.get('more'):
                episodes.extend(int(number) for number in re.findall(r'\d+', groups['more']))
            range_end = groups.get('range_end')
            if range_end and int(range_end) > episodes[-1]:
                episodes.extend(range(episodes[-1] + 1, int(range_end) + 1))
            elif 'more' in groups:
                repeated = re.compile(_REPEATED_EPISODE_MARKER.format(season=season), re.IGNORECASE)
                position = match.end()
                while True:
                    follow = repeated.match(release_name, position)
                    if not follow:
                        break
                    episodes.append(int(follow.group('episode')))
                    position = follow.end()
            return season, episodes
    return None


def extract_explicit_season(release_name):
    """Extract an explicit season-only marker such as Season/Saison N.

    Full season+episode numbering is handled by extract_strong_numbering.
    A bare season marker is a constraint/veto, not enough to accept a release.
    """
    for pattern in EXPLICIT_SEASON_PATTERNS:
        match = pattern.search(release_name)
        if match:
            return int(match.group('season'))
    return None


def is_explicit_season_pack(release_name):
    """Return True when the release name explicitly indicates a season pack."""
    return any(pattern.search(release_name) for pattern in SEASON_PACK_PATTERNS)


def has_explicit_non_video_extension(release_name):
    """Return True when the release name ends with a known non-video extension."""
    _, extension = os.path.splitext(release_name.lower().strip())
    return extension in NON_VIDEO_EXTENSIONS


def guessit_episode_numbers(parsed_result):
    """Return the episode numbers of a GuessIt or NameParser result as a list."""
    if not parsed_result:
        return []

    def as_list(value):
        # GuessIt often returns a bare int for a single episode; list(int) raises TypeError.
        if value is None:
            return []
        if isinstance(value, (list, tuple)):
            return list(value)
        return [value]

    episodes = getattr(parsed_result, 'episode_numbers', None)
    if episodes:
        return as_list(episodes)

    guess = getattr(parsed_result, 'guess', None) or {}
    if isinstance(parsed_result, dict):
        return as_list(parsed_result.get('episode') or guess.get('episode'))
    return as_list(guess.get('episode'))


def expected_release_numbering(series, target_episode):
    """Return the season and episode numbers expected in release names."""
    if series.is_scene and target_episode.scene_episode:
        return target_episode.scene_season, target_episode.scene_episode
    return target_episode.season, target_episode.episode


def _candidate_seasons(target_episode):
    """Return the seasons whose scene exceptions may name the requested episode."""
    seasons = [-1, target_episode.season]
    # Season scene exceptions are keyed by the scene season for scene numbered shows.
    scene_season = getattr(target_episode, 'scene_season', None)
    if isinstance(scene_season, int) and scene_season not in seasons:
        seasons.append(scene_season)
    return seasons


def _series_candidate_names(series, target_episode):
    """Return the series names a release may use for the requested episode.

    Mirror the names used to build provider search strings: the indexer name,
    series-wide and season scene exceptions (indexer and scene season), and the
    country-code variants of ``Series.get_all_possible_names``.
    """
    names = {series.name}
    for season in _candidate_seasons(target_episode):
        try:
            possible_names = series.get_all_possible_names(season=season)
        except (AttributeError, TypeError, KeyError):
            possible_names = None
        if isinstance(possible_names, (set, frozenset, list, tuple)):
            names.update(name for name in possible_names if name)
        try:
            for title_exception in scene_exceptions.get_season_scene_exceptions(series, season):
                names.add(title_exception.title)
        except (AttributeError, TypeError, KeyError):
            pass
    return names


def _duplicate_episode_titles(series, normalized_title, target_episode):
    """Return episodes sharing the same normalized title as the target."""
    duplicates = []
    try:
        all_episodes = series.get_all_episodes()
    except (AttributeError, TypeError):
        return duplicates

    for episode in all_episodes:
        if normalize_release_text(episode.name) != normalized_title:
            continue
        if episode.season == target_episode.season and episode.episode == target_episode.episode:
            continue
        duplicates.append(episode)
    return duplicates


class ReleaseMatcher(object):
    """Match a provider release to a manually requested episode."""

    def __init__(self, series, requested_episodes):
        self.series = series
        self.requested_episodes = requested_episodes or []
        self.target_episode = self.requested_episodes[0] if len(self.requested_episodes) == 1 else None
        self._series_token_candidates = []
        self._competing_title_tokens = []
        self._target_has_ambiguous_title = False
        if self.target_episode is not None:
            for name in _series_candidate_names(series, self.target_episode):
                tokens = normalize_to_tokens(name)
                if tokens:
                    self._series_token_candidates.append(tokens)

            normalized_title = normalize_release_text(self.target_episode.name)
            if len(normalized_title) >= MIN_EPISODE_TITLE_LENGTH:
                self._target_has_ambiguous_title = bool(
                    _duplicate_episode_titles(series, normalized_title, self.target_episode)
                )
                self._competing_title_tokens = self._collect_competing_title_tokens(
                    normalized_title
                )

    def _library_episodes(self, release_season, release_episodes):
        """Map explicit release episode numbers to library episode numbers.

        Scene numbered shows name releases with scene numbers. Each number is
        mapped through the library's scene numbering for the requested season.
        When one number cannot be mapped, only the requested episode is kept.
        """
        target = self.target_episode
        expected_season, expected_episode = expected_release_numbering(self.series, target)
        if (expected_season, expected_episode) == (target.season, target.episode):
            return list(release_episodes)

        scene_to_library = {}
        try:
            all_episodes = self.series.get_all_episodes()
        except (AttributeError, TypeError):
            all_episodes = []
        for episode in all_episodes or []:
            if (
                episode.season == target.season
                and getattr(episode, 'scene_season', None) == release_season
                and isinstance(getattr(episode, 'scene_episode', None), int)
            ):
                scene_to_library[episode.scene_episode] = episode.episode
        scene_to_library[expected_episode] = target.episode

        if any(number not in scene_to_library for number in release_episodes):
            return [target.episode]
        return [scene_to_library[number] for number in release_episodes]

    def _collect_competing_title_tokens(self, normalized_title):
        """Return token lists for longer library titles that contain the target title."""
        target_tokens = normalize_to_tokens(self.target_episode.name)
        if not target_tokens:
            return []

        competing = []
        try:
            all_episodes = self.series.get_all_episodes()
        except (AttributeError, TypeError):
            return competing

        for episode in all_episodes:
            if episode.season == 0:
                continue
            if (
                episode.season == self.target_episode.season
                and episode.episode == self.target_episode.episode
            ):
                continue
            other_normalized = normalize_release_text(episode.name)
            if len(other_normalized) < MIN_EPISODE_TITLE_LENGTH:
                continue
            if other_normalized == normalized_title:
                continue
            other_tokens = normalize_to_tokens(episode.name)
            # A longer title that embeds the requested title as a prefix/subsequence
            # (First Contact vs First Contact Part Two) must veto the shorter match.
            if (
                len(other_tokens) > len(target_tokens)
                and tokens_contain_sequence(other_tokens, target_tokens)
            ):
                competing.append(other_tokens)
        return competing

    def matches_series(self, release_name):
        """Return True when a known series alias appears as a token subsequence."""
        release_tokens = normalize_to_tokens(release_name)
        if not release_tokens:
            return False

        for candidate_tokens in self._series_token_candidates:
            if tokens_contain_sequence(release_tokens, candidate_tokens):
                return True
        return False

    def match(self, release_name, parsed_result=None):
        """Decide whether the release matches the requested episode."""
        if self.target_episode is None:
            return ReleaseMatch(matched=False, reason='unsupported_target')

        if has_explicit_non_video_extension(release_name):
            log.debug(
                'Rejected release because the filename extension is not a supported video type: {release_name}',
                {'release_name': release_name}
            )
            return ReleaseMatch(matched=False, reason='non_video_extension')

        if is_explicit_season_pack(release_name):
            log.debug(
                'Rejected unnumbered release instead of treating it as a season pack: {release_name}',
                {'release_name': release_name}
            )
            return ReleaseMatch(matched=False, reason='explicit_season_pack')

        if not self.matches_series(release_name):
            log.debug(
                'Rejected release because the series name was not found: {release_name}',
                {'release_name': release_name}
            )
            return ReleaseMatch(matched=False, reason='series_not_found')

        target = self.target_episode
        strong = extract_strong_numbering(release_name)
        guess_episodes = guessit_episode_numbers(parsed_result)
        normalized_title = normalize_release_text(target.name)
        title_tokens = normalize_to_tokens(target.name)
        release_tokens = normalize_to_tokens(release_name)
        # The episode title must appear outside every series-name occurrence so a
        # series-only release cannot satisfy both checks with the same tokens
        # (series "Alpha Chronicle", episode title "Chronicle").
        title_present = False
        if len(normalized_title) >= MIN_EPISODE_TITLE_LENGTH and title_tokens:
            title_width = len(title_tokens)
            title_starts = []
            search_at = 0
            while search_at <= len(release_tokens) - title_width:
                relative = find_token_sequence(release_tokens[search_at:], title_tokens)
                if relative is None:
                    break
                absolute = search_at + relative
                title_starts.append(absolute)
                search_at = absolute + 1

            for title_start in title_starts:
                overlaps_series = False
                for candidate_tokens in self._series_token_candidates:
                    series_width = len(candidate_tokens)
                    series_at = 0
                    while series_at <= len(release_tokens) - series_width:
                        relative = find_token_sequence(
                            release_tokens[series_at:], candidate_tokens
                        )
                        if relative is None:
                            break
                        series_start = series_at + relative
                        if token_spans_overlap(
                            title_start, title_width, series_start, series_width
                        ):
                            overlaps_series = True
                            break
                        series_at = series_start + 1
                    if overlaps_series:
                        break
                if not overlaps_series:
                    title_present = True
                    break

        if strong:
            strong_season, strong_episodes = strong
            expected_season, expected_episode = expected_release_numbering(self.series, target)
            if strong_season == expected_season and expected_episode in strong_episodes:
                log.info(
                    'Matched release using explicit season and episode numbering: {release_name}',
                    {'release_name': release_name}
                )
                # Keep the full explicit multi-episode list when the advisory path
                # confirms the requested episode is among them. Release numbers
                # may be scene numbers: convert them to library numbering.
                episodes = (
                    self._library_episodes(strong_season, strong_episodes)
                    if len(strong_episodes) > 1 else [target.episode]
                )
                if target.episode not in episodes:
                    episodes = [target.episode]
                return ReleaseMatch(
                    matched=True,
                    season=target.season,
                    episodes=episodes,
                    method='explicit_numbering',
                    reason='explicit_numbering',
                )

            log.debug(
                'Rejected release because explicit numbering conflicts with the requested episode: {release_name}',
                {'release_name': release_name}
            )
            return ReleaseMatch(matched=False, reason='explicit_number_conflict')

        explicit_season = extract_explicit_season(release_name)
        if explicit_season is not None:
            expected_season, _expected_episode = expected_release_numbering(self.series, target)
            if explicit_season != expected_season:
                log.debug(
                    'Rejected release because explicit season conflicts with the requested episode: {release_name}',
                    {'release_name': release_name}
                )
                return ReleaseMatch(matched=False, reason='explicit_season_conflict')

        if not title_present:
            if guess_episodes:
                log.debug(
                    'Rejected release because weak numbering was found without a title match: {release_name}',
                    {'release_name': release_name}
                )
            else:
                log.debug(
                    'Rejected release because no unique episode-title match was found: {release_name}',
                    {'release_name': release_name}
                )
            return ReleaseMatch(matched=False, reason='episode_title_not_found')

        if self._target_has_ambiguous_title:
            log.debug(
                'Rejected release because the episode title is ambiguous: {release_name}',
                {'release_name': release_name}
            )
            return ReleaseMatch(matched=False, reason='ambiguous_episode_title')

        for competing_tokens in self._competing_title_tokens:
            if tokens_contain_sequence(release_tokens, competing_tokens):
                log.debug(
                    'Rejected release because a longer competing episode title is also present: {release_name}',
                    {'release_name': release_name}
                )
                return ReleaseMatch(matched=False, reason='competing_episode_title')

        if guess_episodes:
            log.debug(
                'Ignored weak episode number extracted from release suffix: {release_name}',
                {'release_name': release_name}
            )
            method = 'weak_number_ignored'
        else:
            method = 'episode_title'

        log.info(
            'Matched release using the requested episode title: {release_name}',
            {'release_name': release_name}
        )
        return ReleaseMatch(
            matched=True,
            season=target.season,
            episodes=[target.episode],
            method=method,
            reason=method,
        )
