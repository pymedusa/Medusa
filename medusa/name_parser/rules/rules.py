#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Rules: This section contains rules that enhances guessit behavior.

Coding guidelines:
For each rule:
  - Provide an explanation
  - An example of the guessit output without it
  - An example of the guessit output with it
  - Each rule should handle only one issue
  - Remember that the input might be a filepath: /Show Name/Season 1/Show Name S01E02.ext
  - Use rule.priority = POST_PROCESSOR (DO NOT change this*)
  - DO NOT use rule.dependency**
  - DO NOT change match.value. Just remove the match and append a new one with the amended value***
  - Try to avoid using `private`, `parent` and `children` matches.
    Their behaviour might change a lot in each new version

Rebulk API is really powerful. It's always good to spend some time reading about it: https://github.com/Toilal/rebulk

The main idea about the rules in this section is to navigate between the `matches` and `holes` and change the matches
according to our needs.

* Our rules should run only after all standard and default guessit rules have finished (not before that!).
** Adding several dependencies to our rules will make an implicit execution order. It could be hard to debug. Better to
have a fixed execution order, that's why the rules() method should add the rules in the correct order (explicit).
*** Rebulk API relies on the match.value, if you change them you'll get exceptions.
"""
from __future__ import unicode_literals

import copy
import logging
import re

from guessit.rules.common.comparators import marker_sorted
from guessit.rules.common.formatters import cleanup

from rebulk.processors import POST_PROCESS
from rebulk.rebulk import Rebulk
from rebulk.rules import AppendMatch, RemoveMatch, RenameMatch, Rule

from six.moves import range

log = logging.getLogger(__name__)

simple_separator = ('.', 'and', ',.', '.,', '.,.', ',', '.&.', ' & ')
range_separator = ('-', '~', '_-_', 'to', '.to.')


class BlacklistedReleaseGroup(Rule):
    """Blacklist some release groups."""

    priority = POST_PROCESS
    consequence = RemoveMatch
    blacklist = ('private', 'req', 'no.rar', 'season')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        return matches.named('release_group', predicate=lambda match: match.value.lower() in self.blacklist)


class FixAnimeReleaseGroup(Rule):
    """Choose the correct Anime release group.

    Anime release group is at the beginning and inside square brackets. If this pattern is found at the start of the
    filepart, use it as a release group.

    guessit -t episode "[AnimeRG].Show.Name.-.03.[Eng.Dubbed].[720p].[WEB-DL].[JRR]"

    without this fix:
        For: [AnimeRG].Show.Name.-.03.[Eng.Dubbed].[720p].[WEB-DL].[JRR]
        GuessIt found: {
            "title": "Show Name",
            "episode": 3,
            "language": "English",
            "screen_size": "720p",
            "source": "Web",
            "release_group": "JRR",
            "type": "episode"
        }

    with this fix:
        For: [AnimeRG].Show.Name.-.03.[Eng.Dubbed].[720p].[WEB-DL].[JRR]
        GuessIt found: {
            "title": "Show Name",
            "episode": 3,
            "language": "English",
            "screen_size": "720p",
            "source": "Web",
            "release_group": "AnimeRG",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        if context.get('show_type') != 'anime':
            return

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            # get the group (e.g.: [abc]) at the beginning of this filepart
            group = matches.markers.at_index(filepart.start, index=0, predicate=lambda marker: marker.name == 'group')
            if not group or matches.at_match(group):
                continue

            # don't use websites as release group
            websites = matches.named('website')
            if websites and any(ws for ws in websites if ws.value in group.value):
                continue

            if (not matches.tagged('anime') and not matches.named('video_profile') and
                    matches.named('season') and matches.named('episode')):
                continue

            groups = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'release_group')
            if not groups:
                continue

            to_remove = []
            to_append = []
            if group:
                to_remove.extend(groups)
                rg = copy.copy(groups[0])
                rg.start = group.start
                rg.end = group.end
                rg.value = cleanup(group.value)
                rg.tags = ['anime']
                to_append.append(rg)
            else:
                # anime should pick the first in the list and discard the rest
                to_remove.append(groups[1:])

            return to_remove, to_append


class FixInvalidAbsoluteReleaseGroups(Rule):
    """Fix invalid release groups due to absolute episode numbers range.

    Some release names have season/episode defined twice (relative and absolute), and the ending
    absolute episode becomes the release_group. This fix will remove the invalid release_group
    and add the correct absolute episode ranges.

    e.g.: "Show.Name.s16e03-05.313-315"

    guessit -t episode "Show.Name.s16e03-05.313-315"

    without this fix:
        For: Show.Name.s16e03-05.313-315
        GuessIt found: {
            "title": "Show Name",
            "season": 16,
            "episode": [
                3,
                4,
                5
            ],
            "absolute_episode": 313,
            "release_group": "315",
            "type": "episode"
        }

    with this fix:
        For: Show.Name.s16e03-05.313-315
        GuessIt found: {
            "title": "Show Name",
            "season": 16,
            "episode": [
                3,
                4,
                5
            ],
            "absolute_episode": [
                313,
                314,
                315
            ],
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    absolute_re = re.compile(r'([\W|_]*)(?P<absolute_episode_start>\d{2,4})(?:-(?P<absolute_episode_end>\d{3,4}))?\W*$')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            # retrieve all problematic groups
            problematic_groups = matches.range(filepart.start, filepart.end,
                                               predicate=lambda match: match.name == 'release_group')

            to_remove = []
            to_append = []

            for group in problematic_groups:
                filename = fileparts[-1].raw
                m = self.absolute_re.search(filename)
                if not m:
                    continue

                # Remove the problematic group
                to_remove.append(group)

                # and add the absolute episode range
                g = m.groupdict()
                if not g['absolute_episode_end']:
                    continue

                absolute_episode_start = int(g['absolute_episode_start'])
                absolute_episode_end = int(g['absolute_episode_end'] or g['absolute_episode_start'])
                for i in range(absolute_episode_start, absolute_episode_end + 1):
                    episode = copy.copy(group)
                    episode.name = 'absolute_episode'
                    episode.value = i
                    if i == absolute_episode_start:
                        episode.start = group.start + m.start('absolute_episode_start')
                        episode.end = group.start + m.end('absolute_episode_start')
                    elif i < absolute_episode_end:
                        episode.start = group.start + m.end('absolute_episode_start')
                        episode.end = group.start + m.start('absolute_episode_end')
                    else:
                        episode.start = group.start + m.start('absolute_episode_end')
                        episode.end = group.start + m.end('absolute_episode_end')

                    to_append.append(episode)

                return to_remove, to_append


class CreateAliasWithAlternativeTitles(Rule):
    """Create alias property using alternative titles.

    'alias' - post processor to create aliases using alternative titles.

    e.g.: [SuperGroup].Show.Name.-.Still+Name.-.11.[1080p]

    guessit -t episode "[SuperGroup].Show.Name.-.Still+Name.-.11.[1080p]"

    without this rule:
        For: [SuperGroup].Show.Name.-.Still+Name.-.11.[1080p]
        GuessIt found: {
            "release_group": "SuperGroup",
            "title": "Show Name",
            "alternative_title": [
                "Still",
                "Name"
            ],
            "episode": 11,
            "screen_size": "1080p",
            "type": "episode"
        }

    with this rule:
        For: [SuperGroup].Show.Name.-.Still+Name.-.11.[1080p]
        GuessIt found: {
            "release_group": "SuperGroup",
            "title": "Show Name",
            "alternative_title": [
                "Still",
                "Name"
            ],
            "alias": "Show Name - Still+Name"
            "episode": 11,
            "screen_size": "1080p",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = AppendMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        # Do not concatenate the titles if it's not an anime and there are languages
        if not matches.tagged('anime') and matches.named('language'):
            return

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            title = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'title', index=0)
            if not title:
                continue

            alternative_titles = matches.range(filepart.start, filepart.end,
                                               predicate=lambda match: match.name == 'alternative_title')
            if not alternative_titles:
                continue

            previous = title
            alias = copy.copy(title)
            alias.name = 'alias'
            alias.value = title.value

            # extended title is the concatenation between title and all alternative titles
            for alternative_title in alternative_titles:
                holes = matches.holes(start=previous.end, end=alternative_title.start)
                # if the separator is a dash, add an extra space before and after
                separators = [' ' + h.value + ' ' if h.value == '-' else h.value for h in holes]
                separator = ' '.join(separators) if separators else ' '
                alias.value += separator + alternative_title.value

                previous = alternative_title

            alias.end = previous.end
            return [alias]


class FixTitlesThatExistOfAbsoluteEpisodeNumbers(Rule):
    """Don't parse titles that exist out of numbers as the 'absolute number'.

    'title' - post processor to create titles for show with exlusively numbers in the title.

    e.g.: 4400.S01E01.1080p.HEVC.x265-Group.mkv

    guessit -t episode "4400.S01E01.1080p.HEVC.x265-Group.mkv"

    without this rule:
        For: 4400.S01E01.1080p.HEVC.x265-Group.mkv
        GuessIt found: {
            "absolute_episode": 4400
            "season": 1
            "episode": 1
            "screen_size": 1080p
            "video_codec": H.265
            "video_encoder": x265
            "release_group": Group
            "type": episode
        }

    with this rule:
        For: 4400.S01E01.1080p.HEVC.x265-Group.mkv
        GuessIt found: {
            "title": 4400
            "season": 1
            "episode": 1
            "screen_size": 1080p
            "video_codec": H.265
            "video_encoder": x265
            "release_group": Group
            "type": episode
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        absolute_episodes = matches.named('absolute_episode')
        if not absolute_episodes:
            return

        to_remove = []
        to_append = []

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            old_title = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'title', index=0)
            absolute_episode = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'absolute_episode', index=0)

            if not absolute_episode or not filepart.value.startswith(str(absolute_episode.value)):
                continue

            new_title = copy.copy(absolute_episode)
            new_title.name = 'title'
            new_title.value = str(absolute_episode.value)

            to_append.append(new_title)
            to_remove.append(absolute_episode)
            to_remove.append(old_title)

        return to_remove, to_append


class FixTitlesThatExistOfYearNumbers(Rule):
    """Don't parse titles that exist out of numbers as the 'year'.

    'title' - post processor to create titles for show with exlusively numbers in the title.

    e.g.: 1923.S01E01.720p.WEB.h264-Group.mkv

    guessit -t episode "1923.S01E01.720p.WEB.h264-Group.mkv"

    without this rule:
        For: 1923.S01E01.720p.WEB.h264-Group.mkv
        GuessIt found: {
            "year": 1923
            "season": 1
            "episode": 1
            "screen_size": 720p
            "video_codec": H.264
            "release_group": Group
            "type": episode
         }


    with this rule:
        For: 1923.S01E01.720p.WEB.h264-Group.mkv
        GuessIt found: {
            "title": 1923
            "season": 1
            "episode": 1
            "screen_size": 720p
            "video_codec": H.264
            "release_group": Group
            "type": episode
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        years = matches.named('year')
        if not years:
            return

        to_remove = []
        to_append = []
        new_title = None

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            old_title = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'title', index=0)
            year = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'year', index=0)
            episode = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'episode', index=0)

            # The parts are evaluated from the files release name to season to show title.
            # /1923/Season 01/1923.S01E01.720p.WEB.h264-Group.mkv
            # If we already "fixed" the title by getting it from the release name
            # Then we don't want to use (or correct) the "year" from the folder name.
            if not old_title and new_title and year and str(year.value) == new_title.value:
                to_remove.append(year)
                continue

            if not year or not episode:
                continue

            # Try to regex the title our selves, when guessit doesn't have any.
            fixed_year = None
            if not old_title:
                match = re.match(r'(\d{4})[. ](\(?\d{4}\)?).*', filepart.value)
                if match and len(match.groups()) == 2:
                    fixed_year = copy.copy(episode)
                    fixed_year.name = 'title'
                    fixed_year.value = match.group(1)

            if not filepart.value.startswith(str(year.value)) and not fixed_year:
                continue

            if filepart.value.startswith(str(year.value)):
                new_title = copy.copy(year)
                new_title.name = 'title'
                new_title.value = str(year.value)

                to_append.append(new_title)
                to_remove.append(year)
                if old_title:
                    to_remove.append(old_title)
                continue

            if fixed_year:
                to_append.append(fixed_year)

        return to_remove, to_append


class CreateAliasWithCountryOrYear(Rule):
    """Create alias property using country or year information.

    'alias' - post processor to create alias using country or year in addition to the existing title.

    e.g.: Show.Name.US.S03.720p.BluRay.x264-SuperGroup

    guessit -t episode "Show.Name.US.S03.720p.BluRay.x264-SuperGroup"

    without this rule:
        For: Show.Name.US.S03.720p.BluRay.x264-SuperGroup
        GuessIt found: {
            "title": "Show Name",
            "country": "UNITED STATES",
            "season": 3,
            "screen_size": "720p",
            "source": "Blu-ray",
            "video_codec": "H.264",
            "release_group": "SuperGroup",
            "type": "episode"
        }

    with this rule:
        For: Show.Name.US.S03.720p.BluRay.x264-SuperGroup
        GuessIt found: {
            "title": "Show Name",
            "alias": "Show Name US"
            "country": "UNITED STATES",
            "season": 3,
            "screen_size": "720p",
            "source": "Blu-ray",
            "video_codec": "H.264",
            "release_group": "SuperGroup",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = AppendMatch
    affected_names = ('country', 'year')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        # Don't add additional alias if we already have one from the previous rules
        if matches.named('alias'):
            return

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            title = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'title', index=0)
            if not title:
                continue

            after_title = matches.next(title, index=0,
                                       predicate=lambda match: (
                                           match.end <= filepart.end and match.name in self.affected_names))

            # only if there's a country or year
            if not after_title:
                continue

            # skip if season == year. E.g.: Show.Name.S2016E01
            if matches.conflicting(after_title, predicate=lambda match: match.name == 'season', index=0):
                continue

            # Only add country or year if the next match is season, episode or date
            next_match = matches.next(after_title, index=0,
                                      predicate=lambda match: match.name in ('season', 'episode', 'date'))
            if next_match:
                alias = copy.copy(title)
                alias.name = 'alias'
                alias.value = alias.value + ' ' + re.sub(r'\W*', '', after_title.raw)
                alias.end = after_title.end
                alias.raw_end = after_title.raw_end
                return [alias]


class FixTvChaosUkWorkaround(Rule):
    """Fix TV Chaos UK workaround.

    Medusa adds .hdtv.x264 to tv chaos uk releases. The video_codec might conflict with existing video_codec in the
    original release name.

    e.g.: Show.Name.Season.1.XviD.hdtv.x264

    guessit -t episode "Show.Name.Season.1.XviD.hdtv.x264"

    without this fix:
        For: Show.Name.Season.1.XviD.hdtv.x264
        GuessIt found: {
            "title": "Show Name",
            "season": 1,
            "video_codec": [
                "Xvid",
                "H.264"
            ],
            "source": "HDTV",
            "type": "episode"
        }

    with this fix:
        For: Show.Name.Season.1.XviD.hdtv.x264
        GuessIt found: {
            "title": "Show Name",
            "season": 1,
            "video_codec": "Xvid",
            "source": "HDTV",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = RemoveMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            m_x264 = matches.ending(filepart.end, predicate=lambda match: match.name == 'video_codec' and match.value == 'H.264', index=0)
            if not m_x264:
                continue

            m_hdtv = matches.previous(m_x264, predicate=lambda match: match.name == 'source' and match.value == 'HDTV', index=0)
            if not m_hdtv:
                continue

            video_codecs = matches.range(filepart.start, filepart.end, lambda match: match.name == 'video_codec')
            sources = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'source')
            if len(video_codecs) > 1:
                to_remove.append(m_x264)
                if len(sources) <= 1:
                    m_hdtv.tags.append('tvchaosuk')
            if len(sources) > 1:
                to_remove.append(m_hdtv)
                if len(video_codecs) <= 1:
                    m_x264.tags.append('tvchaosuk')

        return to_remove


class AnimeWithSeasonAbsoluteEpisodeNumbers(Rule):
    """Add season to title for specific anime patterns.

    There are animes where the title contains the season number.

    Medusa rule:
    - The season should be part of the series name
    - The episode should still use absolute numbering

    e.g.: [Group].Show.Name.S2.-.19.[1080p]

    guessit -t episode "[Group].Show.Name.S2.-.19.[1080p]"

    without this rule:
        For: [Group].Show.Name.S2.-.19.[1080p]
        GuessIt found: {
            "release_group": "Group",
            "title": "Show Name",
            "season": 2,
            "episode_title": "19",
            "screen_size": "1080p",
            "type": "episode"
        }

    with this rule:
        For: [Group].Show.Name.S2.-.19.[1080p]
        GuessIt found: {
            "release_group": "Group",
            "title": "Show Name S2",
            "absolute_episode": "19",
            "screen_size": "1080p",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        is_anime = context.get('show_type') == 'anime' or matches.tagged('anime')
        if not is_anime:
            return

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            seasons = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'season')
            for season in seasons:
                if not season.parent or not season.parent.private:
                    continue

                title = matches.previous(season, index=-1,
                                         predicate=lambda match: match.name == 'title' and match.end <= filepart.end)
                # GuessIt 3 often left the absolute number as episode_title; GuessIt 4
                # may already classify it as episode. Accept either when it is numeric.
                absolute_candidate = matches.next(
                    season,
                    index=0,
                    predicate=lambda match: (
                        match.end <= filepart.end
                        # Keep regular SxxExx pairs intact; only absorb a separate
                        # numeric token after a title-season marker like ``S2.-.19``.
                        and match.parent is not season.parent
                        and (
                            (match.name == 'episode_title' and str(match.value).isdigit())
                            or (match.name == 'episode' and isinstance(match.value, int))
                        )
                    ),
                )

                # the previous match before the season is the series name and
                # the match after season is a numeric absolute episode
                if not title or not absolute_candidate:
                    continue

                to_remove = []
                to_append = []

                # adjust title to append the series name.
                # Only the season.parent contains the S prefix in its value
                new_title = copy.copy(title)
                new_title.value = ' '.join([title.value, season.parent.value])
                new_title.end = season.end

                # other fileparts might have the same season to be removed from the matches
                # e.g.: /Show.Name.S2/[Group].Show.Name.S2.-.19.[1080p]
                to_remove.extend(matches.named('season', predicate=lambda match: match.value == season.value))
                to_remove.append(title)
                to_append.append(new_title)

                # move absolute candidate to absolute_episode
                absolute_episode = copy.copy(absolute_candidate)
                absolute_episode.name = 'absolute_episode'
                absolute_episode.value = int(absolute_candidate.value)

                # always keep episode (subliminal needs it)
                episode = copy.copy(absolute_episode)
                episode.name = 'episode'

                to_remove.append(absolute_candidate)
                # Drop duplicate episode matches for the same absolute number in this filepart
                to_remove.extend(
                    matches.range(
                        filepart.start,
                        filepart.end,
                        predicate=lambda match: (
                            match.name == 'episode'
                            and match is not absolute_candidate
                            and match.value == absolute_episode.value
                        ),
                    )
                )
                to_append.append(absolute_episode)
                to_append.append(episode)
                return to_remove, to_append


class AnimeWithSeasonMultipleEpisodeNumbers(Rule):
    """Add season to title and remove episode for specific anime patterns.

    There are animes where the title contains the season number and they
    are mistakenly treated as multiple episodes instead.

    Medusa rule:
    - The season should be part of the series name
    - The first episode should be removed

    e.g.: [Mad le Zisell] High Score Girl 2 - 01 [720p]

    guessit -t episode "[Mad le Zisell] High Score Girl 2 - 01 [720p]"

    without this rule:
        For: [Mad le Zisell] High Score Girl 2 - 01 [720p]
        GuessIt found: {
            "release_group": "Mad le Zisell",
            "title": "High Score Girl",
            "episode": [
                2,
                1
            ],
            "screen_size": "720p",
            "type": "episode"
        }

    with this rule:
        For: [Mad le Zisell] High Score Girl 2 - 01 [720p]
        GuessIt found: {
            "release_group": "Mad le Zisell",
            "title": "High Score Girl 2",
            "episode": "1",
            "absolute_episode": "1",
            "screen_size": "720p",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    ends_with_digit = re.compile(r'(_|\W)\d+$')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        is_anime = context.get('show_type') == 'anime' or matches.tagged('anime')
        if not is_anime:
            return

        titles = matches.named('title')
        if not titles:
            return

        episodes = matches.named('episode')
        if not (2 <= len(episodes) <= 4):
            return

        unique_eps = set([str(ep.initiator.value).lower() for ep in episodes])
        if len(unique_eps) != 2:
            return

        to_remove = []
        to_append = []

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            episodes = sorted(matches.range(filepart.start, filepart.end,
                                            predicate=lambda match: match.name == 'episode'))

            if not episodes:
                if len(titles) > 1:
                    bad_title = sorted(titles)[0]
                    to_remove.append(bad_title)
                continue

            title = matches.previous(episodes[0], index=-1,
                                     predicate=lambda match: match.name == 'title' and match.end <= filepart.end)
            if not title:
                continue

            # GuessIt 4 may already fold the season digit into the title
            # (e.g. path "High Score Girl 2" + filename "... Girl 2 - 01").
            # In that case drop the weak episode that duplicates the title suffix.
            if self.ends_with_digit.search(str(title.value)):
                title_suffix = str(title.value).rstrip()
                suffix_digits = re.search(r'(\d+)$', title_suffix)
                if not suffix_digits:
                    continue
                absorbed = int(suffix_digits.group(1))
                other_episodes = [episode for episode in episodes if episode.value != absorbed]
                if not other_episodes:
                    continue
                # Drop weak episodes that duplicate the season digit already in the title.
                to_remove.extend(
                    episode for episode in episodes
                    if episode.value == absorbed
                )
                to_remove.extend(
                    matches.range(
                        filepart.start,
                        filepart.end,
                        predicate=lambda match: (
                            match.name == 'absolute_episode' and match.value == absorbed
                        ),
                    )
                )
                # Path titles like "High Score Girl 2" can leave a truncated episode_title.
                to_remove.extend(
                    matches.range(
                        filepart.start,
                        filepart.end,
                        predicate=lambda match: (
                            match.name == 'episode_title'
                            and str(title.value).startswith(str(match.value))
                        ),
                    )
                )
                continue

            for i, episode in enumerate(episodes):
                if i == 0:
                    new_title = copy.copy(title)
                    new_title.value = ' '.join([title.value, str(episode.value)])
                    new_title.end = episode.end

                    to_remove.append(title)
                    to_append.append(new_title)
                    to_remove.append(episode)

                if i == 1 and len(episodes) in (3, 4):
                    to_remove.append(episode)

        # Global cleanup when the retained title already contains the season digit.
        for title in matches.named('title'):
            suffix_digits = re.search(r'(\d+)$', str(title.value).rstrip())
            if not suffix_digits:
                continue
            absorbed = int(suffix_digits.group(1))
            episodes = matches.named('episode')
            if not episodes:
                continue
            if any(episode.value != absorbed for episode in episodes):
                to_remove.extend(
                    episode for episode in episodes if episode.value == absorbed
                )
                to_remove.extend(
                    match for match in matches.named('absolute_episode')
                    if match.value == absorbed
                )
                to_remove.extend(
                    match for match in matches.named('episode_title')
                    if str(title.value).startswith(str(match.value))
                )

        return to_remove, to_append


class AnimeWithMultipleSeasons(Rule):
    """Add season to title and remove episode for specific anime patterns.

    There are animes where the title contains the format of `Title Season 2 - 01`
    If the title can be found in expected titles, we can asume that the value after the dash (-)
    is an episode.

    Medusa rule:
    - The title is found in expected titles.
    - The value after the dash, is the episode.

    e.g.: [Tsundere-Raws] Tate no Yuusha no Nariagari Season 2 - 03 VOSTFR (CR) [WEB 720p x264 AAC].mkv

    guessit -t episode "[Tsundere-Raws] Tate no Yuusha no Nariagari Season 2 - 03 VOSTFR (CR) [WEB 720p x264 AAC].mkv"

    without this rule:
        For: [Tsundere-Raws] Tate no Yuusha no Nariagari Season 2 - 03.mkv
        GuessIt found: {
            "release_group": "Tsundere-Raws",
            "title": "Tate no Yuusha no Nariagari",
            "season": [
                2,
                3
            ],
            "container": "mkv",
            "mimetype": "video/x-matroska",
            "type": "episode"
        }

    with this rule:
        For: [Tsundere-Raws] Tate no Yuusha no Nariagari Season 2 - 03.mkv
        GuessIt found: {
            "release_group": "Tsundere-Raws",
            "title": "Tate no Yuusha no Nariagari Season 2",
            "episode": 3,
            "container": "mkv",
            "mimetype": "video/x-matroska",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    ends_with_digit = re.compile(r'(_|\W)\d+$')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        is_anime = context.get('show_type') == 'anime' or matches.tagged('anime')
        if not is_anime:
            return

        titles = matches.named('title')
        if not titles:
            return

        episodes = matches.named('episode')
        if episodes:
            return

        seasons = matches.named('season')
        if not seasons:
            return

        initiator_value = seasons[0].initiator.value
        if 'season' not in initiator_value.lower() or '-' not in initiator_value:
            return

        if initiator_value.split('-')[0].replace('.', ' ').strip() not in titles[0].value:
            return

        to_remove = []
        to_append = []

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            seasons = sorted(matches.range(filepart.start, filepart.end,
                                           predicate=lambda match: match.name == 'season'))
            if not seasons:
                continue

            title = matches.previous(seasons[0], index=-1,
                                     predicate=lambda match: match.name == 'title' and match.end <= filepart.end)

            if not title or not self.ends_with_digit.search(str(title.value)):
                continue

            season = seasons[0]
            new_episode = copy.copy(season)
            new_episode.name = 'episode'
            new_episode.value = season.value

            to_remove.append(season)
            to_append.append(new_episode)

        return to_remove, to_append


class OnePreGroupAsMultiEpisode(Rule):
    """Remove last episode (one) and add the first episode as absolute.

    There are animes where the absolute episode is detected as
    multi episode because of a number (one) before the group.

    Medusa rule:
    - The first episode should be added as absolute
    - The last episode should be removed
    - Episode title should be release group

    GuessIt 4 may instead fold the numeric prefix into release_group
    (e.g. ``1-URANiME``). Strip that prefix and keep absolute numbering.

    e.g.: Kemono.Michi.Rise.Up.E03.1080p.WEB.x264.1-URANiME-Obfuscated

    guessit -t episode "Kemono.Michi.Rise.Up.E03.1080p.WEB.x264.1-URANiME-Obfuscated"

    without this rule:
        For: Kemono.Michi.Rise.Up.E03.1080p.WEB.x264.1-URANiME-Obfuscated
        GuessIt found: {
            "title": "Kemono Michi Rise Up",
            "episode": [
                3,
                1
            ],
            "screen_size": "1080p",
            "source": "Web",
            "video_codec": "H.264",
            "episode_title": "URANiME",
            "other": "Obfuscated",
            "type": "episode"
        }

    with this rule:
        For: Kemono.Michi.Rise.Up.E03.1080p.WEB.x264.1-URANiME-Obfuscated
        GuessIt found: {
            "title": "Kemono Michi Rise Up",
            "episode": 3,
            "absolute_episode": 3,
            "screen_size": "1080p",
            "source": "Web",
            "video_codec": "H.264",
            "release_group": "URANiME",
            "other": "Obfuscated",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    numeric_group_prefix = re.compile(r'^\W*\d+-')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        titles = matches.named('title')
        if not titles:
            return

        is_anime = context.get('show_type') == 'anime' or matches.tagged('anime')

        episodes = matches.named('episode')
        release_groups = matches.named('release_group')

        # GuessIt 4 path: single episode + release_group like "1-URANiME"
        if (
            episodes
            and len(episodes) == 1
            and not matches.named('season')
            and release_groups
            and not matches.named('absolute_episode')
        ):
            release_group = release_groups[0]
            raw_group = release_group.raw or release_group.value or ''
            if self.numeric_group_prefix.match(str(raw_group)) or self.numeric_group_prefix.match(
                str(release_group.value)
            ):
                to_remove = [release_group]
                to_append = []

                cleaned = copy.copy(release_group)
                cleaned.value = self.numeric_group_prefix.sub('', str(release_group.value)).strip()
                if cleaned.value:
                    to_append.append(cleaned)

                absolute_episode = copy.copy(episodes[0])
                absolute_episode.name = 'absolute_episode'
                to_append.append(absolute_episode)
                return to_remove, to_append

        if not episodes or len(episodes) != 2:
            return

        if is_anime or matches.named('season'):
            return

        sorted_episodes = sorted(episodes)
        if sorted_episodes[-1].value != 1:
            return

        episode = copy.copy(sorted_episodes[0])
        episode.name = 'absolute_episode'

        to_remove = [sorted_episodes[-1]]
        to_append = [episode]

        episode_titles = matches.named('episode_title')
        if episode_titles:
            release_group = copy.copy(episode_titles[0])
            release_group.name = 'release_group'

            to_remove.append(episode_titles[0])
            to_append.append(release_group)

        return to_remove, to_append


class AnimeAbsoluteEpisodeNumbers(Rule):
    """Move episode numbers to absolute episode numbers for animes.

    Medusa rule: If it's an anime, prefer absolute episode numbers.

    e.g.: [Group].Show.Name.-.102.[720p]

    guessit -t episode "[Group].Show.Name.-.102.[720p]"

    without this rule:
        For: [Group].Show.Name.-.102.[720p]
        GuessIt found: {
            "release_group": "Group",
            "title": "Show Name",
            "season": 1,
            "episode": 2,
            "screen_size": "720p",
            "type": "episode"
        }

    with this rule:
        For: [Group].Show.Name.-.102.[720p]
        GuessIt found: {
            "release_group": "Group",
            "title": "Show Name",
            "absolute_episode": 102,
            "episode": 102,
            "screen_size": "720p",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        season = matches.named('season')
        year = matches.named('year')
        valid_season = bool(season) and (not year or season[0].value != year[0].value)
        anime_type = context.get('show_type') == 'anime'

        # only for shows that seems to be animes
        if not anime_type and valid_season:
            return

        # if it's not detected as anime and season is valid, then skip.
        if not matches.named('video_profile') and not matches.tagged('anime') and valid_season:
            is_anime = False
            groups = matches.markers.named('group')
            for group in groups:
                screen_size = matches.range(group.start, group.end, index=0,
                                            predicate=lambda match: match.name == 'screen_size')
                if screen_size:
                    is_anime = True
                    screen_size.tags.append('anime')
                    break
            if not is_anime:
                return

        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            season = matches.range(filepart.start, filepart.end, index=0,
                                   predicate=lambda match: match.name == 'season' and match.raw.isdigit())
            if not season:
                continue

            episodes = matches.named('episode')
            if episodes:
                to_append = []
                to_remove = []
                for episode in episodes:
                    if 'anime' in episode.tags or (anime_type and not valid_season):
                        absolute_episode = copy.copy(episode)
                        absolute_episode.name = 'absolute_episode'
                        to_append.append(absolute_episode)

                episode_title = matches.next(
                    episode,
                    index=0,
                    predicate=lambda match: match.name == 'episode_title' and match.value.isdigit(),
                )
                if episode_title and to_append:
                    if matches.input_string[episode.end:episode_title.start + 1] in range_separator:
                        end_value = int(episode_title.value)
                        for i in range(absolute_episode.value + 1, end_value + 1):
                            episode = copy.copy(absolute_episode)
                            episode.value = i
                            if i < end_value:
                                episode.start = episode.end
                                episode.end = episode_title.start
                            else:
                                episode.start = episode_title.start
                                episode.end = episode_title.end

                            ep = copy.copy(episode)
                            ep.name = 'episode'
                            to_append.append(episode)
                            to_append.append(ep)

                        to_remove.append(episode_title)

                return to_remove, to_append


class AbsoluteEpisodeNumbers(Rule):
    """Move episode numbers to absolute episode numbers for animes without season.

    Medusa absolute episode numbers rule. For animes without season, prefer absolute numbers.

    e.g.: Show.Name.10.720p

    guessit -t episode "Show.Name.10.720p"

    without this rule:
        For: Show.Name.10.720p
        GuessIt found: {
            "title": "Show Name",
            "episode": 10,
            "screen_size": "720p",
            "type": "episode"
        }

    with this rule:
        For: Show.Name.10.720p
        GuessIt found: {
            "title": "Show Name",
            "absolute_episode": 10,
            "screen_size": "720p",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    non_words_re = re.compile(r'\W')
    episode_words = ('e', 'episode', 'ep')
    season_x_episode = re.compile(r'^\d+x\d+$', flags=re.IGNORECASE)

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        # if it doesn't have a season
        if not matches.named('season'):
            episodes = matches.named('episode')
            to_remove = []
            to_append = []
            for episode in episodes:
                # GuessIt 4 may keep only the episode child of an ``01x01`` pattern.
                # That is still seasonal numbering, not an absolute anime episode.
                initiator_value = str(getattr(episode.initiator, 'value', '') or '')
                initiator_raw = str(getattr(episode.initiator, 'raw', '') or '')
                if self.season_x_episode.match(initiator_value) or self.season_x_episode.match(initiator_raw):
                    continue

                # And there's no episode count
                if matches.named('episode_count'):
                    # Some.Show.1of8..Title.x264.AAC.Group
                    # not absolute episode
                    return

                previous = matches.previous(episode, index=-1)
                if previous:
                    hole = matches.holes(start=previous.end, end=episode.start, index=0)
                    # and the hole is not an 'episode' word (e.g.: e, ep, episode)
                    if previous.name != 'episode':
                        if hole and self.non_words_re.sub('', hole.value).lower() in self.episode_words:
                            # if version is present, then it's an anime
                            if (context.get('show_type') != 'anime'
                                    and not matches.named('version') and not matches.tagged('anime')):
                                # Some.Show.E07.1080p.HDTV.x265-GROUP
                                # Some.Show.Episode.10.Some.Title.720p
                                # not absolute episode
                                return
                    elif hole and hole.value == '.':
                        # [GroupName].Show.Name.-.02.5.(Special).[BD.1080p]
                        # 5 is not absolute, and not an episode BTW
                        to_remove.append(episode)
                        continue

                absolute_episode = copy.copy(episode)
                absolute_episode.name = 'absolute_episode'
                to_append.append(absolute_episode)

            return to_remove, to_append


class RestoreSeasonFromXPattern(Rule):
    """Restore season when GuessIt keeps only the episode half of an ``NNxNN`` pattern.

    e.g.: Rugrats - 01x01 - Title.avi
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    season_x_episode = re.compile(
        r'^(?P<season>\d+)x(?P<episode>\d+)$',
        flags=re.IGNORECASE,
    )

    def when(self, matches, context):
        """Evaluate the rule."""
        if matches.named('season'):
            return

        to_remove = []
        to_append = []
        for episode in matches.named('episode'):
            initiator_value = str(getattr(episode.initiator, 'value', '') or '')
            initiator_raw = str(getattr(episode.initiator, 'raw', '') or '')
            matched = (
                self.season_x_episode.match(initiator_value)
                or self.season_x_episode.match(initiator_raw)
            )
            if not matched:
                continue

            season = copy.copy(episode)
            season.name = 'season'
            season.value = int(matched.group('season'))
            to_append.append(season)

            expected_episode = int(matched.group('episode'))
            if episode.value != expected_episode:
                fixed_episode = copy.copy(episode)
                fixed_episode.value = expected_episode
                to_remove.append(episode)
                to_append.append(fixed_episode)

            to_remove.extend(
                matches.named(
                    'absolute_episode',
                    predicate=lambda match: match.initiator is episode.initiator,
                )
            )
            break

        if to_remove or to_append:
            return to_remove, to_append


class ExtractSeasonFromTitleSeasonWord(Rule):
    """Pull ``Season N`` out of a title when ``Episode M`` is already present.

    GuessIt 4 may fold ``Season.2`` into the title for patterns like
    ``Ajin.Season.2.Episode.13``, leaving only an absolute-style episode.
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    title_season = re.compile(
        r'^(?P<title>.+?)[\s._-]+Season[\s._-]*(?P<season>\d+)\.?$',
        re.IGNORECASE,
    )
    episode_word = re.compile(r'^Episode[\s._-]*\d+$', re.IGNORECASE)

    def when(self, matches, context):
        """Evaluate the rule."""
        if matches.named('season'):
            return

        titles = matches.named('title')
        episodes = matches.named('episode')
        if not titles or not episodes:
            return

        to_remove = []
        to_append = []
        for title in titles:
            matched = self.title_season.match(str(title.value).strip())
            if not matched:
                continue

            episode = episodes[0]
            initiator = str(getattr(episode.initiator, 'value', '') or '')
            initiator_raw = str(getattr(episode.initiator, 'raw', '') or '')
            has_episode_word = (
                self.episode_word.match(initiator)
                or self.episode_word.match(initiator_raw)
                or 'episode' in initiator.lower()
            )
            # Only rewrite when the release uses an explicit ``Episode`` token.
            # Titles like ``Show Season 2 - 09`` are handled by other anime rules.
            if not has_episode_word:
                continue

            new_title = copy.copy(title)
            new_title.value = matched.group('title').strip(' ._-\t')
            to_remove.append(title)
            to_append.append(new_title)

            season = copy.copy(title)
            season.name = 'season'
            season.value = int(matched.group('season'))
            to_append.append(season)

            # Explicit Season + Episode numbering is not absolute-only.
            to_remove.extend(matches.named('absolute_episode'))
            break

        if to_remove or to_append:
            return to_remove, to_append


class FixLeadingDashEpisodeTitle(Rule):
    """Fix titles that are actually episode titles after an ``NNxNN`` pattern.

    GuessIt 4 may assign ``Tommy's First Birthday`` as title when the series
    name sits before an ``01x01`` token, while the episode title raw still
    starts with a dash (`` - Tommy's First Birthday``).
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    leading_dash = re.compile(r'^\s*-+')
    season_x_episode = re.compile(r'^\d+x\d+$', flags=re.IGNORECASE)

    def when(self, matches, context):
        """Evaluate the rule."""
        titles = matches.named('title')
        if not titles:
            return

        episode_titles = matches.named('episode_title')
        x_episodes = [
            episode for episode in matches.named('episode')
            if self.season_x_episode.match(str(getattr(episode.initiator, 'value', '') or ''))
            or self.season_x_episode.match(str(getattr(episode.initiator, 'raw', '') or ''))
        ]
        if not x_episodes:
            return

        x_start = getattr(x_episodes[0].initiator, 'start', None)
        if x_start is None:
            x_start = x_episodes[0].start
        series_title = None
        series_start = None
        series_end = None
        for filepart in matches.markers.named('path'):
            prefix = matches.input_string[filepart.start:x_start]
            slash = max(prefix.rfind('/'), prefix.rfind('\\'))
            segment_offset = slash + 1 if slash >= 0 else 0
            segment = prefix[segment_offset:]
            # Keep only the series name; drop separators immediately before NNxNN.
            trimmed = re.sub(r'[\s._-]+$', '', segment).strip(' ._-\t')
            if not trimmed:
                continue

            local_start = segment.find(trimmed)
            if local_start < 0:
                local_start = segment.lower().find(trimmed.lower())
            if local_start < 0:
                continue

            candidate_start = filepart.start + segment_offset + local_start
            candidate_end = candidate_start + len(trimmed)
            if candidate_start > candidate_end or candidate_end > x_start:
                continue

            series_title = trimmed
            series_start = candidate_start
            series_end = candidate_end
            break

        if not series_title or series_start is None or series_end is None:
            return
        if series_start > series_end:
            return

        # Use GuessIt's title cleanup so "Show.Name" becomes "Show Name".
        series_value = cleanup(series_title)

        def _is_episode_like(title_match):
            raw = title_match.raw or ''
            if self.leading_dash.match(raw):
                return True
            if title_match.start >= x_episodes[0].end:
                return True
            return False

        episode_like_titles = [
            title for title in titles
            if _is_episode_like(title) and str(title.value) != series_value
        ]
        span_fix_titles = [
            title for title in titles
            if str(title.value) == series_value
            and (title.start != series_start or title.end != series_end)
        ]
        # Title hole absorbed the NNxNN token (e.g. value "Rugrats 01x01").
        overreaching_titles = [
            title for title in titles
            if title.end > series_end
            and str(title.value).lower().startswith(series_value.lower())
            and str(title.value) != series_value
        ]
        # Do not rewrite ordinary Sxx/NNxNN releases that already have a clean title.
        if not episode_like_titles and not span_fix_titles and not overreaching_titles:
            return

        to_remove = []
        to_append = []

        # Demote misdetected titles that are actually episode titles.
        for title in episode_like_titles:
            already_has_ep = any(
                str(ep.value) == self.leading_dash.sub('', str(title.value)).strip()
                for ep in episode_titles
            )
            if not already_has_ep and not episode_titles:
                episode_title = copy.copy(title)
                episode_title.name = 'episode_title'
                episode_title.value = self.leading_dash.sub('', str(title.value)).strip()
                to_append.append(episode_title)
            elif episode_titles:
                for candidate in episode_titles:
                    if self.leading_dash.match(candidate.raw or ''):
                        fixed_ep = copy.copy(candidate)
                        fixed_ep.value = self.leading_dash.sub('', str(candidate.value)).strip()
                        to_remove.append(candidate)
                        to_append.append(fixed_ep)
                        break

            to_remove.append(title)

        for title in span_fix_titles + overreaching_titles:
            to_remove.append(title)

        precise_exists = any(
            str(title.value) == series_value
            and title.start == series_start
            and title.end == series_end
            for title in titles
            if title not in to_remove
        )
        if not precise_exists:
            new_title = copy.copy(titles[0])
            new_title.name = 'title'
            new_title.value = series_value
            new_title.start = series_start
            new_title.end = series_end
            to_append.append(new_title)

        if to_remove or to_append:
            return to_remove, to_append


class DemoteOrphanReleaseGroupToEpisodeTitle(Rule):
    """Demote a trailing bare release_group to episode_title when appropriate.

    GuessIt 4 may classify an episode title after technical tags as a scene
    release group (e.g. ``... EAC3-6ch) River.mkv``).

    Only demote when the group is a single token immediately after a closing
    parenthesis that follows technical properties. Regular scene groups must
    remain untouched.
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    tech_names = {
        'screen_size',
        'source',
        'video_codec',
        'video_profile',
        'video_encoder',
        'audio_codec',
        'audio_channels',
        'other',
        'date',
    }

    def when(self, matches, context):
        """Evaluate the rule."""
        if matches.named('episode_title'):
            return

        release_groups = matches.named('release_group')
        if not release_groups or len(release_groups) != 1:
            return

        release_group = release_groups[0]
        value = str(release_group.value or '').strip()
        if not value or '-' in value or '[' in value or ' ' in value:
            return
        if not value[0].isupper():
            return

        previous = matches.previous(
            release_group,
            index=-1,
            predicate=lambda match: match.name in self.tech_names,
        )
        if not previous:
            return

        # GuessIt may absorb ``)`` into the previous tech match, leaving no hole.
        lookbehind = matches.input_string[max(0, release_group.start - 3):release_group.start]
        hole = matches.holes(start=previous.end, end=release_group.start, index=0)
        between = matches.input_string[previous.end:release_group.start]
        if ')' not in lookbehind and ')' not in between and not (hole and ')' in hole.value):
            return

        episode_title = copy.copy(release_group)
        episode_title.name = 'episode_title'
        return [release_group], [episode_title]


class RemoveTechBrandEpisodeTitle(Rule):
    """Remove all-caps tech brands misdetected as episode_title.

    GuessIt 4 may treat tokens like ``VISIONPLUS`` between a title and an
    absolute episode number as an episode title. Those brands are not titles.
    """

    priority = POST_PROCESS
    consequence = RemoveMatch
    all_caps_token = re.compile(r'^[A-Z][A-Z0-9+]{2,}$')

    def when(self, matches, context):
        """Evaluate the rule."""
        if matches.named('season'):
            return

        episode_titles = matches.named('episode_title')
        if not episode_titles or not matches.named('absolute_episode'):
            return

        to_remove = []
        for episode_title in episode_titles:
            if not self.all_caps_token.match(str(episode_title.value)):
                continue
            previous_title = matches.range(
                0,
                episode_title.start,
                predicate=lambda match: match.name == 'title',
                index=-1,
            )
            next_episode = matches.range(
                episode_title.end,
                len(matches.input_string),
                predicate=lambda match: match.name in ('episode', 'absolute_episode'),
                index=0,
            )
            if previous_title and next_episode:
                to_remove.append(episode_title)

        return to_remove


class AbsoluteEpisodeWithX26Y(Rule):
    """An absolute episode number followed by a `.x` makes guessit parse it as a season.

    Medusa absolute episode numbers rule where the episode is followed by `.x`

    e.g.: "Show.Name.-.9.x265"

    guessit -t episode ""Show.Name.-.9.x265""

    without this rule:
        For: Show.Name.-.9.x265
        GuessIt found: {
            "title": "Show Name",
            "season": 9,
            "video_codec": "H.265",
            "video_encoder": "x265",
            "type": "episode"
        }
    with this rule:
        For: Show.Name.-.9.x265
        GuessIt found: {
            "title": "Show Name",
            "episode": 9,
            "absolute_episode": 9
            "video_codec": "H.265",
            "video_encoder": "x265",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    re_episode_with_x = re.compile(r'(?P<season>[\d]+).(?P<encoder>x26\d)')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []
        to_append = []

        # if it seems to be anime and it doesn't have a season
        if context.get('show_type') != 'anime' or not matches.named('season') or matches.named('episode'):
            return

        if not matches.tagged('SxxExx'):
            return

        tag_sxx_exx = matches.tagged('SxxExx')[-1].initiator.advanced['value']
        if self.re_episode_with_x.search(tag_sxx_exx):
            seasons = matches.named('season')
            season = seasons[0]
            absolute_episode = copy.copy(season)
            absolute_episode.name = 'absolute_episode'
            episode = copy.copy(absolute_episode)
            episode.name = 'episode'
            to_append.append(absolute_episode)
            to_append.append(episode)
            to_remove.append(season)

            return to_remove, to_append


class FixEpisodeTitleAsMultiSeason(Rule):
    """Remove the last season and add it to the episode title.

    e.g.: The.X-Flies.S09E06.Trust.No.1.x265.HEVC-Qman[UTR].mkv

    guessit -t episode "The.X-Flies.S09E06.Trust.No.1.x265.HEVC-Qman[UTR].mkv"

    without this rule:
        For: The.X-Flies.S09E06.Trust.No.1.x265.HEVC-Qman[UTR].mkv
        GuessIt found: {
            "title": "The X-Flies",
            "season": [
                9,
                1
            ],
            "episode": 6,
            "episode_title": "Trust No",
            "video_codec": "H.265",
            "video_profile": "High Efficiency Video Coding",
            "release_group": "Qman[UTR]",
            "container": "mkv",
            "mimetype": "video/x-matroska",
            "type": "episode"
        }

    with this rule:
        For: The.X-Flies.S09E06.Trust.No.1.x265.HEVC-Qman[UTR].mkv
        GuessIt found: {
            "title": "The X-Flies",
            "season": 9
            "episode": 6,
            "episode_title": "Trust No 1",
            "video_codec": "H.265",
            "video_encoder": "x265",
            "video_profile": "High Efficiency Video Coding",
            "release_group": "Qman",
            "container": "mkv",
            "mimetype": "video/x-matroska",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        titles = matches.named('title')
        if not titles:
            return

        is_anime = context.get('show_type') == 'anime' or matches.tagged('anime')
        if is_anime:
            return

        seasons = matches.named('season')
        if not seasons or len(seasons) < 2:
            return

        episodes = matches.named('episode')
        # Prefer seasons that appear after an explicit episode and are not part of
        # the same SxxExx initiator (GuessIt 4 may tag "1.x265" / ".3.x265" as
        # SxxExx, which wrongly looks like a strong season marker).
        weak_seasons = []
        if episodes:
            for episode in episodes:
                weak_seasons.extend(
                    season for season in seasons
                    if season.start >= episode.end
                    and season.parent is not episode.parent
                )
        if not weak_seasons:
            weak_seasons = [
                season for season in seasons
                if 'SxxExx' not in season.tags
            ]
        if not weak_seasons:
            # Fallback for the GuessIt 3 shape: exactly 2-3 seasons, take the last
            # weak-looking one from the historical selection rules.
            if len(seasons) not in [2, 3]:
                return
            season = seasons[-1] if len(seasons) == 2 else seasons[len(seasons) - 2]
        else:
            season = weak_seasons[-1]

        next_episode = matches.next(season, predicate=lambda match: match.name == 'episode')
        if next_episode:
            return

        to_remove = []

        episode_titles = matches.named('episode_title')
        if episode_titles:
            previous = matches.previous(season, predicate=lambda match: match.name == 'episode_title')
            if not previous:
                return

            episode_title = episode_titles[0]
            if not str(episode_title.value)[0].isdigit():
                episode_title.value = episode_title.value + ' ' + str(season.value)
            to_remove.append(season)
        else:
            previous = matches.previous(season, predicate=lambda match: match.name == 'episode')
            if not previous:
                return

            episode_title = season
            episode_title.name = 'episode_title'
            episode_title.value = str(season.value)

        return to_remove


class PartsAsEpisodeNumbers(Rule):
    """Move part to episode.

    Medusa rule: Parts are treated as episodes.

    e.g.: Show.Name.Part.3.720p.HDTV.x264-Group

    guessit -t episode "Show.Name.Part.3.720p.HDTV.x264-Group"

    without the rule:
        For: Show.Name.Part.3.720p.HDTV.x264-Group
        GuessIt found: {
            "title": "Show Name",
            "part": 3,
            "screen_size": "720p",
            "source": "HDTV",
            "video_codec": "H.264",
            "release_group": "Group",
            "type": "episode"
        }

    with the rule:
        For: Show.Name.Part.3.720p.HDTV.x264-Group
        GuessIt found: {
            "title": "Show Name",
            "episode": 3,
            "screen_size": "720p",
            "source": "HDTV",
            "video_codec": "H.264",
            "release_group": "Group",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = RenameMatch('episode')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        # only if there's no season and no episode
        to_rename = []
        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            parts = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'part')
            if parts and not matches.range(filepart.start, filepart.end,
                                           predicate=lambda match: match.name in ('season', 'episode', 'date')):
                to_rename.extend(parts)

        return to_rename


class FrenchEpisodeOfTotal(Rule):
    """Convert French NnLtt / Sx-NNltt / NxNNltt markers into episode numbers.

    French releases often use a lowercase L as a stand-in for '/' / 'sur':
    ``Show - 01l12 - Title`` means episode 1 of 12.
    ``Show - S1-02l10 - Title`` and ``Show - 1x02l10 - Title`` are the same idea
    with an explicit season.

    Also strips a leading NnLtt marker from episode_title so title-priority
    matching can see the real episode name.

    Small totals without zero-padding (``1l2``, ``2l2``) are left alone: those are
    usually multipart labels, not episode numbers.
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    bare_pattern = re.compile(r'^(?P<episode>\d{1,2})l(?P<total>\d{1,2})$', re.IGNORECASE)
    prefix_pattern = re.compile(
        r'^(?:(?P<season>\d{1,2})[xX])?(?P<episode>\d{1,2})l(?P<total>\d{1,2})'
        r'(?:\s*[-–—:]\s*(?P<title>.+))?$',
        re.IGNORECASE,
    )

    @classmethod
    def _is_episode_of_total(cls, episode_num, total, episode_raw):
        if episode_num < 1 or episode_num > total:
            return False
        # Ignore multipart labels like 1l2 / 2l2.
        if total < 6 and len(episode_raw) < 2:
            return False
        return True

    def enabled(self, context):
        """Apply broadcast heuristics only during contextual manual parsing."""
        return bool(context.get('contextual_manual'))

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []
        to_append = []

        fileparts = matches.markers.named('path')
        search_spans = (
            [(part.start, part.end) for part in marker_sorted(fileparts, matches)]
            if fileparts else [(0, len(matches.input_string))]
        )

        for start, end in search_spans:
            existing_episode = matches.range(
                start, end, predicate=lambda match: match.name == 'episode', index=0
            )
            existing_season = matches.range(
                start, end, predicate=lambda match: match.name == 'season', index=0
            )

            # 1) Clean episode_title that still starts with NnLtt / NxNNltt.
            episode_titles = matches.range(
                start, end, predicate=lambda match: match.name == 'episode_title'
            )
            for episode_title in episode_titles:
                parsed = self.prefix_pattern.match(str(episode_title.value).strip())
                if not parsed:
                    continue
                episode_num = int(parsed.group('episode'))
                total = int(parsed.group('total'))
                if not self._is_episode_of_total(episode_num, total, parsed.group('episode')):
                    continue

                clean_title = (parsed.group('title') or '').strip()
                season_num = int(parsed.group('season')) if parsed.group('season') else None

                if clean_title:
                    new_title = copy.copy(episode_title)
                    new_title.name = 'episode_title'
                    new_title.value = cleanup(clean_title)
                    to_append.append(new_title)
                    to_remove.append(episode_title)
                else:
                    # Marker-only noise such as "2x02l05" with the real title elsewhere.
                    to_remove.append(episode_title)

                if existing_episode is None:
                    episode = copy.copy(episode_title)
                    episode.name = 'episode'
                    episode.value = episode_num
                    to_append.append(episode)
                    existing_episode = episode

                if existing_season is None and season_num is not None:
                    season = copy.copy(episode_title)
                    season.name = 'season'
                    season.value = season_num
                    to_append.append(season)
                    existing_season = season
                elif existing_season is None and existing_episode is not None:
                    season = copy.copy(episode_title)
                    season.name = 'season'
                    season.value = 1
                    to_append.append(season)
                    existing_season = season

            if existing_episode is not None:
                if to_remove or to_append:
                    return to_remove, to_append
                continue

            # 2) Bare alternative_title marker: 01l12 + separate title.
            markers = matches.range(
                start,
                end,
                predicate=lambda match: match.name == 'alternative_title',
            )
            marker = None
            episode_num = None
            season_num = None
            for candidate in markers:
                raw = str(candidate.value).strip()
                parsed = self.prefix_pattern.match(raw) or self.bare_pattern.match(raw)
                if not parsed:
                    continue
                episode_num = int(parsed.group('episode'))
                total = int(parsed.group('total'))
                if not self._is_episode_of_total(episode_num, total, parsed.group('episode')):
                    continue
                # bare_pattern has no season group; prefix_pattern may leave it unset.
                season_raw = parsed.groupdict().get('season')
                season_num = int(season_raw) if season_raw else None
                marker = candidate
                break

            if marker is None:
                if to_remove or to_append:
                    return to_remove, to_append
                continue

            episode = copy.copy(marker)
            episode.name = 'episode'
            episode.value = episode_num
            to_append.append(episode)
            to_remove.append(marker)

            if existing_season is None:
                season = copy.copy(marker)
                season.name = 'season'
                season.value = season_num if season_num is not None else 1
                to_append.append(season)

            remaining_titles = [
                match for match in markers
                if match is not marker and str(match.value).strip()
            ]
            if remaining_titles:
                episode_title = copy.copy(remaining_titles[0])
                episode_title.name = 'episode_title'
                episode_title.value = cleanup(remaining_titles[0].value)
                to_append.append(episode_title)
                to_remove.append(remaining_titles[0])
                to_remove.extend(matches.range(
                    start,
                    end,
                    predicate=lambda match: match.name == 'episode_title',
                ))

            return to_remove, to_append

        if to_remove or to_append:
            return to_remove, to_append


class RemoveInvalidEpisodeSeparator(Rule):
    """Remove invalid episode title between absolute episode ranges.

    e.g.: [Zero-Raws].Show.Name.493-498.&.500-507.(CX.1280x720.VFR.x264.AAC)

    guessit -t episode "[Zero-Raws].Show.Name.493-498.&.500-507.(CX.1280x720.VFR.x264.AAC)"

    without the rule:
        For: [Zero-Raws].Show.Name.493-498.&.500-507.(CX.1280x720.VFR.x264.AAC)
        GuessIt found: {
            "release_group": "Zero-Raws",
            "title": "Show Name",
            "episode": [
                493,
                ...
                507
            ],
            "episode_title": "&",
            "screen_size": "720p",
            "aspect_ratio": 1.778,
            "subtitle_language": "French",
            "video_codec": "H.264",
            "audio_codec": "AAC",
            "type": "episode"
        }

    with the rule:
        For: [Zero-Raws].Show.Name.493-498.&.500-507.(CX.1280x720.VFR.x264.AAC)
        GuessIt found: {
            "release_group": "Zero-Raws",
            "title": "Show Name",
            "episode": [
                493,
                ...
                507
            ],
            "screen_size": "720p",
            "aspect_ratio": 1.778,
            "subtitle_language": "French",
            "video_codec": "H.264",
            "audio_codec": "AAC",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = RemoveMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        episode_title = matches.named('episode_title')

        if len(episode_title) == 1:
            previous = matches.previous(episode_title[0], predicate=lambda match: match.name == 'absolute_episode')
            next_match = matches.next(episode_title[0], predicate=lambda match: match.name == 'absolute_episode')
            if previous and next_match and episode_title[0].raw in simple_separator:
                to_remove = episode_title
                return to_remove


class SeasonDashEpisodeNumbers(Rule):
    """Parse the alternative naming pattern S2-01 as season 2 episode 1.

    GuessIt does not treat ``S2-01`` / ``S11-01`` as season/episode. It keeps the
    folder (or ``S2``) as season and puts ``01`` into episode_title, so Medusa's
    scan ignores the file (no episode number).

    e.g.: Show Name - S2-01 - Episode Title.2013-06-11.mp4

    guessit -t episode "Show Name - S2-01 - Episode Title.2013-06-11.mp4"

    without this rule:
        GuessIt found: {
            "title": "Show Name",
            "season": 2,
            "date": "2013-06-11",
            "episode_title": "01 - Episode Title",
            "type": "episode"
        }

    with this rule:
        GuessIt found: {
            "title": "Show Name",
            "season": 2,
            "episode": 1,
            "date": "2013-06-11",
            "episode_title": "Episode Title",
            "type": "episode"
        }

    The rule is skipped when an episode number is already present (S02E01),
    when the show is anime, or when the pattern season disagrees with a season
    already guessed from the folder (S9-05 inside a S10 folder).
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    pattern = re.compile(r'(?i)(?<![A-Za-z0-9])S(\d{1,2})-(\d{1,2})(?!\d)')
    title_prefix = re.compile(r'^(0*)(\d+)\s*-\s*')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        # Only skip explicit anime parsing. A stray 'anime' tag on a release
        # group (e.g. parenthetical text) must not disable this rule.
        if context.get('show_type') == 'anime':
            return

        if matches.named('episode'):
            return

        fileparts = matches.markers.named('path')
        # Prefer the filename via GuessIt's marker_sorted (most valuable first).
        # Reversing an unsorted path-marker list is not position-stable.
        if fileparts:
            search_spans = [(part.start, part.end) for part in marker_sorted(fileparts, matches)]
        else:
            search_spans = [(0, len(matches.input_string))]

        found = None
        for start, end in search_spans:
            match = self.pattern.search(matches.input_string, start, end)
            if match:
                found = match
                break

        if not found:
            return

        match = found
        season_number = int(match.group(1))
        episode_number = int(match.group(2))

        existing_seasons = {int(item.value) for item in matches.named('season')}
        # GuessIt expands tokens like "S2-04" / "S01-04" into season ranges
        # [2,3,4] / [1,2,3,4]. Keep bare packs (Show.Name.S01-04.1080p); rewrite
        # titled episode files ("S2-04 - Episode Title") as season+episode.
        is_guessit_range = (
            len(existing_seasons) > 1
            and episode_number > season_number
            and existing_seasons == set(range(season_number, episode_number + 1))
        )
        # Only an actual episode title after the marker qualifies. Technical
        # tags (``S01-04 - WEB-DL``) must keep the season range intact.
        titled_after_marker = bool(
            re.match(r'\s*-\s*\S', matches.input_string[match.end():])
            and any(title.start >= match.end() for title in matches.named('episode_title'))
        )
        if len(existing_seasons) > 1:
            if not is_guessit_range or not titled_after_marker:
                return
        elif existing_seasons and season_number not in existing_seasons:
            return

        to_remove = []
        to_append = []

        template = matches.named('season') or matches.named('title') or matches.named('episode_title')
        if not template:
            return

        episode = copy.copy(template[0])
        episode.name = 'episode'
        episode.value = episode_number
        episode.start = match.start(2)
        episode.end = match.end(2)
        to_append.append(episode)

        if is_guessit_range:
            to_remove.extend(matches.named('season'))
            season = copy.copy(template[0])
            season.name = 'season'
            season.value = season_number
            season.start = match.start(1)
            season.end = match.end(1)
            to_append.append(season)
        elif not existing_seasons:
            season = copy.copy(template[0])
            season.name = 'season'
            season.value = season_number
            season.start = match.start(1)
            season.end = match.end(1)
            to_append.append(season)

        for episode_title in matches.named('episode_title'):
            prefix = self.title_prefix.match(episode_title.value)
            if not prefix or int(prefix.group(2)) != episode_number:
                continue
            remainder = episode_title.value[prefix.end():].strip()
            to_remove.append(episode_title)
            if remainder:
                new_title = copy.copy(episode_title)
                new_title.value = remainder
                to_append.append(new_title)
            break

        return to_remove, to_append


class FixParentFolderReplacingTitle(Rule):
    """Fix folder name replacing title when it ends with digits.

    Note: Keep our fix although it is fixed upstream.
    Related bug report: https://github.com/guessit-io/guessit/issues/565
    e.g.: /Comedy 23/Funny.Show.S4E19.mkv

    guessit -t episode "/Comedy 23/Funny.Show.S4E19.mkv"
    without the rule:
        For: /Comedy 23/Funny.Show.S4E19.mkv
        GuessIt found: {
            "title": "Comedy",
            "episode_title": "Funny Show",
            "season": 4,
            "episode": 19,
            "container": "mkv",
            "mimetype": "video/x-matroska",
            "type": "episode"
        }

    with the rule:
        For: /Comedy 23/Funny.Show.S4E19.mkv
        GuessIt found: {
            "title": "Funny Show",
            "season": 4,
            "episode": 19,
            "container": "mkv",
            "mimetype": "video/x-matroska",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    ends_with_digit = re.compile(r'(_|\W)\d+$')

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        fileparts = matches.markers.named('path')
        parts_len = len(fileparts)
        if parts_len < 2:
            return

        episode_title = matches.named('episode_title')
        if episode_title:
            second_part = fileparts[parts_len - 2].value
            if self.ends_with_digit.search(second_part):
                title = matches.named('title')
                if not title:
                    episode_title[0].name = 'title'
                    to_append = episode_title
                    to_remove = None
                    return to_remove, to_append

                # Parent folder like "Rugrats Season 1" already matches the title,
                # and the filename also contains that series title. Keep it.
                folder_series = re.sub(
                    r'[\s._-]*[Ss]eason[\s._-]*\d+$',
                    '',
                    second_part,
                ).strip(' ._-\t')
                if folder_series and folder_series.lower() == str(title[0].value).lower():
                    filename = fileparts[parts_len - 1].value.replace('.', ' ').lower()
                    if str(title[0].value).lower() in filename:
                        return

                if second_part.startswith(title[0].value):
                    season = matches.named('season')
                    if season and not second_part.endswith(str(season[-1].initiator.value)):
                        episode_title[0].name = 'title'
                        to_append = episode_title
                        to_remove = title
                        return to_remove, to_append


class FixMultipleSources(Rule):
    """Fix multiple sources.

    Related to guessit bug: https://github.com/guessit-io/guessit/issues/327

    e.g.: Show.Name.S02E01.eps2.0.unm4sk-pt1.tc.1080p.WEB-DL.DD5.1.H264-GROUP

    guessit -t episode "Show.Name.S02E01.eps2.0.unm4sk-pt1.tc.1080p.WEB-DL.DD5.1.H264-GROUP"

    without this rule:
        For: Show.Name.S02E01.eps2.0.unm4sk-pt1.tc.1080p.WEB-DL.DD5.1.H264-GROUP
        GuessIt found: {
            "title": "Show Name",
            "season": 2,
            "episode": 1,
            "episode_title": "eps2 0 unm4sk",
            "part": 1,
            "source": [
                "Telecine",
                "Web"
            ],
            "screen_size": "1080p",
            "audio_codec": "Dolby Digital",
            "audio_channels": "5.1",
            "video_codec": "H.264",
            "release_group": "GROUP",
            "type": "episode"
        }

    with this rule:
        For: Show.Name.S02E01.eps2.0.unm4sk-pt1.tc.1080p.WEB-DL.DD5.1.H264-GROUP
        GuessIt found: {
            "title": "Show Name",
            "season": 2,
            "episode": 1,
            "episode_title": "eps2 0 unm4sk",
            "part": 1,
            "source": "Web",
            "screen_size": "1080p",
            "audio_codec": "Dolby Digital",
            "audio_channels": "5.1",
            "video_codec": "H.264",
            "release_group": "GROUP",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = RemoveMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        fileparts = matches.markers.named('path')
        for filepart in marker_sorted(fileparts, matches):
            sources = matches.range(filepart.start, filepart.end, predicate=lambda match: match.name == 'source')
            if len(sources) < 2:
                continue

            for candidate in reversed(sources):
                previous = matches.previous(candidate, predicate=lambda match: match.name == 'screen_size')
                next_range = matches.range(candidate.end, filepart.end,
                                           lambda match: match.name in ('audio_codec', 'video_codec', 'release_group'))
                # If we have at least 3 matches near by, then discard the other sources
                if len(previous) + len(next_range) > 1:
                    invalid_sources = {f.value for f in sources[0:-1]}
                    to_remove = matches.named('source', predicate=lambda m: m.value in invalid_sources)
                    return to_remove

                if matches.conflicting(candidate):
                    to_remove = matches.named('source', predicate=lambda m: m.value in candidate.value)
                    return to_remove


class CreateProperTags(Rule):
    """Create the proper_tags property from the proper matches.

    e.g.: guessit -t episode "Show.Name.S03E08.REPACK.PROPER.HDTV.x264-GROUP"

    without this rule:
        For: Show.Name.S03E08.REPACK.PROPER.HDTV.x264-GROUP
        GuessIt found: {
            "title": "Show Name",
            "season": 3,
            "episode": 8,
            "other": "Proper",
            "proper_count": 2,
            "source": "HDTV",
            "video_codec": "H.264",
            "release_group": "GROUP",
            "type": "episode"
        }

    with this rule:
        For: Show.Name.S03E08.REPACK.PROPER.HDTV.x264-GROUP
        GuessIt found: {
            "title": "Show Name",
            "season": 3,
            "episode": 8,
            "other": "Proper",
            "proper_count": 2,
            "proper_tag": ["REPACK", "PROPER"]
            "source": "HDTV",
            "video_codec": "H.264",
            "release_group": "GROUP",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = AppendMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_append = []
        for proper in matches.named('other', predicate=lambda match: match.value == 'Proper'):
            tag = copy.copy(proper)
            tag.name = 'proper_tag'
            tag.value = cleanup(proper.raw.upper())
            to_append.append(tag)

        return to_append


class AudioCodecStandardizer(Rule):
    """Dolby Digital is AC3.

    Rename Dolby Digital to AC3
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []
        to_append = []
        for audio_codec in matches.named('audio_codec', predicate=lambda m: m.value in ('Dolby Digital', )):
            new_codec = copy.copy(audio_codec)
            new_codec.value = 'AC3'
            to_remove.append(audio_codec)
            to_append.append(new_codec)

        return to_remove, to_append


class SourceStandardizer(Rule):
    """Digital TV renamed to PDTV."""

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []
        to_append = []
        for source in matches.named('source', predicate=lambda m: m.value in ('Digital TV', )):
            new_source = copy.copy(source)
            new_source.value = 'PDTV'
            to_remove.append(source)
            to_append.append(new_source)

        return to_remove, to_append


class VideoEncoderRule(Rule):
    """Add video encoders: x264, x265."""

    priority = POST_PROCESS
    consequence = AppendMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_append = []
        for video_codec in matches.named('video_codec', lambda m: m.value in ('H.264', 'H.265') and 'x26' in m.raw.lower()):
            encoder = copy.copy(video_codec)
            encoder.name = 'video_encoder'
            encoder.value = encoder.value.replace('H.', 'x')
            to_append.append(encoder)

        return to_append


class AvoidMultipleValuesRule(Rule):
    """Avoid multiple values."""

    priority = POST_PROCESS
    consequence = RemoveMatch

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []
        for name in ('episode_title', 'source', 'release_group', 'title'):
            values = matches.named(name)
            unique_values = {v.value for v in values}
            if len(unique_values) > 1:
                if name == 'title':
                    to_remove.extend(matches.named('title', predicate=lambda match: match.value != values[0].value))
                    continue

                log.debug(u"Guessed more than one '%s' for '%s': %s",
                          name, matches.input_string, ','.join(unique_values), exc_info=False)
                to_remove.extend(values)

        return to_remove


class ReleaseGroupPostProcessor(Rule):
    """Post process release group.

    Removes invalid parts from the release group property.

    e.g.: Some.Show.S02E14.1080p.HDTV.X264-GROUP[TRASH]

    guessit -t episode "Some.Show.S02E14.1080p.HDTV.X264-GROUP[TRASH]"

    without this post processor:
        For: Some.Show.S02E14.1080p.HDTV.X264-GROUP[TRASH]
        GuessIt found: {
            "title": "Some Show",
            "season": 2,
            "episode": 14,
            "screen_size": "1080p",
            "source": "HDTV",
            "video_codec": "H.264",
            "release_group": "GROUP[TRASH]",
            "type": "episode"
        }

    with this post processor:
        For: Some.Show.S02E14.1080p.HDTV.X264-GROUP[TRASH]
        GuessIt found: {
            "title": "Some Show",
            "season": 2,
            "episode": 14,
            "screen_size": "1080p",
            "source": "HDTV",
            "video_codec": "H.264",
            "release_group": "GROUP",
            "type": "episode"
        }
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    regexes = [
        # italian release: drop everything after [CURA]
        re.compile(r'\[CURA\].*$', flags=re.IGNORECASE),

        # https://github.com/guessit-io/guessit/issues/302
        re.compile(r'\W*\b(obfuscated)\b\W*', flags=re.IGNORECASE),
        re.compile(r'\W*\b(scrambled)\b\W*', flags=re.IGNORECASE),
        re.compile(r'\W*\b(vtv|sd|rp|norar|re-?up(loads?)?)\b\W*', flags=re.IGNORECASE),
        re.compile(r'\W*\b(hebits)\b\W*', flags=re.IGNORECASE),

        # [word], (word), {word}
        re.compile(r'(?<=.)\W*[\[({].+[\})\]]?\W*$', flags=re.IGNORECASE),

        # https://github.com/guessit-io/guessit/issues/301
        # vol255+101
        re.compile(r'\.vol\d+\+\d+', flags=re.IGNORECASE),

        # word.rar, word.gz
        re.compile(r'\.((rar)|(gz)|(\d+))$', flags=re.IGNORECASE),

        # word.rartv, word.ettv
        re.compile(r'(?<=[a-z0-9]{3})\.([a-z]+)$', flags=re.IGNORECASE),

        # word__gZasDuF
        re.compile(r'(?<=[a-z0-9]{3})_{2,}([a-z]+)$', flags=re.IGNORECASE),

        # word.a00, word.b12
        re.compile(r'(?<=[a-z0-9]{3})\.([a-z]\d{2,3})$', flags=re.IGNORECASE),

        # word-1234, word-456
        re.compile(r'(?<=[a-z0-9]{3})-(\d{3,4})$', flags=re.IGNORECASE),

        # word-fansub
        re.compile(r'(?<=[a-z0-9]{3})-((fan)?sub(s)?)$', flags=re.IGNORECASE),

        # ...word
        re.compile(r'^\W+', flags=re.IGNORECASE),

        # word[.
        re.compile(r'\W+$', flags=re.IGNORECASE),

        re.compile(r'\s+', flags=re.IGNORECASE),
    ]

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        release_groups = matches.named('release_group')
        to_remove = []
        to_append = []
        for release_group in release_groups:
            value = release_group.value
            for regex in self.regexes:
                value = regex.sub(' ', value).strip()
                if not value:
                    break

            if value and matches.tagged('scene') and not matches.next(release_group):
                value = value.split('-')[0]

            if release_group.value != value:
                to_remove.append(release_group)
                if value:
                    new_release_group = copy.copy(release_group)
                    new_release_group.value = value
                    to_append.append(new_release_group)

        return to_remove, to_append


class CleanupBroadcastFilenameTags(Rule):
    """Promote broadcast channels and keep duration/channel out of other fields.

    Medusa matches channels as ``broadcast_channel`` so GuessIt does not strip
    standalone names (e.g. TF1). Rename them to ``streaming_service`` for
    consumers, and drop release_group / alternative_title values that are only
    a duration or channel token.
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    duration_value = re.compile(
        r'^(?:\()?(\d{1,2}h\d{1,2}m|\d{1,3}m\d{1,2}s)(?:\))?$',
        re.IGNORECASE,
    )

    def enabled(self, context):
        """Apply broadcast heuristics only during contextual manual parsing."""
        return bool(context.get('contextual_manual'))

    def when(self, matches, context):
        """Evaluate the rule.

        :param matches:
        :type matches: rebulk.match.Matches
        :param context:
        :type context: dict
        :return:
        """
        to_remove = []
        to_append = []

        channel_values = {
            str(item.value).strip().lower()
            for item in matches.named('broadcast_channel')
        }
        # Also accept already-promoted streaming_service values from this pass.
        channel_values.update(
            str(item.value).strip().lower()
            for item in matches.named('streaming_service')
            if 'medusa-broadcast-channel' in (item.tags or [])
        )

        for channel in matches.named('broadcast_channel'):
            to_remove.append(channel)
            promoted = copy.copy(channel)
            promoted.name = 'streaming_service'
            to_append.append(promoted)
            channel_values.add(str(channel.value).strip().lower())

        for name in ('release_group', 'alternative_title'):
            for item in matches.named(name):
                value = str(item.value or '').strip()
                if not value:
                    continue
                if self.duration_value.match(value) or value.lower() in channel_values:
                    to_remove.append(item)

        # If duration was only seen as a polluted release_group, ensure duration exists.
        if not matches.named('duration'):
            for item in list(matches.named('release_group')):
                value = str(item.value or '').strip()
                parsed = self.duration_value.match(value)
                if not parsed:
                    continue
                duration_match = copy.copy(item)
                duration_match.name = 'duration'
                duration_match.value = parsed.group(1).lower()
                to_append.append(duration_match)
                if item not in to_remove:
                    to_remove.append(item)

        return to_remove, to_append


class FrenchBroadcastEpisodeMarkers(Rule):
    """Parse French broadcast numbering common in documentary rips.

    Patterns handled (when standard SxxExx is absent or mangled):

    - ``3x03bis`` → season 3 episode 3 (``bis`` = extended cut, same slot)
    - ``11, 10`` → season 11 episode 10
    - ``901`` / ``1001`` (dash-bounded) → season 9 episode 1 / season 10 episode 1

    Also strips a duration-in-minutes false episode (e.g. ``82`` from
    ``Rallongee a 82 minutes``) when a better marker is found.
    """

    priority = POST_PROCESS
    consequence = [RemoveMatch, AppendMatch]
    bis_pattern = re.compile(
        r'(?i)(?<![A-Za-z0-9])(\d{1,2})x(\d{1,2})bis(?![A-Za-z0-9])'
    )
    comma_pattern = re.compile(
        r'(?i)(?<![A-Za-z0-9])(\d{1,2})\s*,\s*(\d{1,2})(?![A-Za-z0-9])'
    )
    # " - 901 - " / " - 1001 - " between title and episode title (not ".720.HDTV")
    compact_pattern = re.compile(
        r'(?i)(?:^|[\s._])-\s*(\d{3,4})\s*-\s*(?=[A-Za-zÀ-ÿ])'
    )
    title_after_marker = re.compile(
        r'^\s*[-–—:]\s*(?P<title>.+?)\s*(?:[-–—]\s*)?(?:\(|\[|$)'
    )
    _RESOLUTION_HEIGHTS = frozenset({480, 576, 720, 1080, 1440, 2160})

    @staticmethod
    def _decode_compact(number):
        raw = str(number)
        # Years like 2012 must not become S20E12.
        if len(raw) == 4 and raw.startswith(('19', '20')):
            return None, None
        # Resolution heights must not become SxEx (e.g. .720.HDTV → S07E20).
        if int(raw) in FrenchBroadcastEpisodeMarkers._RESOLUTION_HEIGHTS:
            return None, None
        if len(raw) == 3:
            return int(raw[0]), int(raw[1:])
        if len(raw) == 4:
            return int(raw[:2]), int(raw[2:])
        return None, None

    def _search_spans(self, matches):
        fileparts = matches.markers.named('path')
        if fileparts:
            return [(part.start, part.end) for part in marker_sorted(fileparts, matches)]
        return [(0, len(matches.input_string))]

    @staticmethod
    def _explicit_pair(matches, start, end):
        """Return the valid explicit SxxExx (season, episode) pair of a span, if any."""
        def first_value(name):
            match = matches.range(
                start, end,
                predicate=lambda m: m.name == name and 'SxxExx' in (m.tags or []),
                index=0,
            )
            value = match.value if match else None
            if isinstance(value, list):
                value = value[0] if value else None
            return value if isinstance(value, int) else None

        season_n, episode_n = first_value('season'), first_value('episode')
        if season_n is None or episode_n is None:
            return None
        # Ordinary seasons, season-zero specials (S00E04) and explicit
        # year-numbered seasons (S2022E04) are all authoritative. Only refuse
        # values outside those ranges so a broadcast comma/bis marker cannot
        # replace them.
        if 0 <= season_n <= 50 or season_n >= 1900:
            return season_n, episode_n
        return None

    @staticmethod
    def _explicit_episode_count(matches, start, end):
        """Count the explicit SxxExx episode numbers of a span."""
        numbers = set()
        for match in matches.range(
            start, end,
            predicate=lambda m: m.name == 'episode' and 'SxxExx' in (m.tags or []),
        ):
            values = match.value if isinstance(match.value, list) else [match.value]
            numbers.update(value for value in values if isinstance(value, int))
        return len(numbers)

    def enabled(self, context):
        """Apply broadcast heuristics only during contextual manual parsing."""
        return bool(context.get('contextual_manual'))

    def when(self, matches, context):
        """Evaluate the rule."""
        if context.get('show_type') == 'anime':
            return

        to_remove = []
        to_append = []
        found = None
        kind = None

        for start, end in self._search_spans(matches):
            chunk = matches.input_string[start:end]
            # A valid SxxExx pair stays authoritative: a bis / comma marker may only
            # restate it (S03E03 ... 3x03bis), never replace it (S03E04 ... 1, 2).
            explicit_pair = self._explicit_pair(matches, start, end)
            # A multi-episode SxxExx (S01E02E03) is never rewritten: the
            # marker could restate one episode only and drop the others.
            if explicit_pair is not None and self._explicit_episode_count(matches, start, end) > 1:
                continue
            # Prefer explicit markers over compact codes.
            match = self.bis_pattern.search(chunk)
            if match and explicit_pair in (None, (int(match.group(1)), int(match.group(2)))):
                found = (start + match.start(1), start + match.end(),
                         int(match.group(1)), int(match.group(2)), match.end())
                kind = 'bis'
                break
            match = self.comma_pattern.search(chunk)
            if match:
                season_n, episode_n = int(match.group(1)), int(match.group(2))
                if (1 <= season_n <= 40 and 1 <= episode_n <= 40
                        and explicit_pair in (None, (season_n, episode_n))):
                    found = (start + match.start(1), start + match.end(),
                             season_n, episode_n, match.end())
                    kind = 'comma'
                    break
            # Compact only when we do not already have a sane SxE pair.
            existing_season = matches.range(
                start, end, predicate=lambda m: m.name == 'season', index=0
            )
            existing_episode = matches.range(
                start, end, predicate=lambda m: m.name == 'episode', index=0
            )
            season_val = existing_season.value if existing_season else None
            if isinstance(season_val, list):
                season_val = season_val[0] if season_val else None
            if explicit_pair is not None or (existing_episode and season_val and 1 <= int(season_val) <= 50):
                continue
            match = self.compact_pattern.search(chunk)
            if match:
                season_n, episode_n = self._decode_compact(match.group(1))
                if season_n and episode_n and 1 <= season_n <= 40 and 1 <= episode_n <= 40:
                    found = (start + match.start(1), start + match.end(1),
                             season_n, episode_n, match.end())
                    kind = 'compact'
                    break

        if not found:
            return

        marker_start, marker_end, season_n, episode_n, _ = found
        template = (
            matches.named('season')
            or matches.named('episode')
            or matches.named('title')
            or matches.named('episode_title')
        )
        if not template:
            return

        # Drop conflicting season/episode/absolute values (years-as-season, minute
        # counts, compact codes left as absolute_episode, etc.).
        for item in (
            matches.named('season')
            + matches.named('episode')
            + matches.named('absolute_episode')
        ):
            to_remove.append(item)

        season = copy.copy(template[0])
        season.name = 'season'
        season.value = season_n
        season.start = marker_start
        season.end = marker_end
        to_append.append(season)

        episode = copy.copy(template[0])
        episode.name = 'episode'
        episode.value = episode_n
        episode.start = marker_start
        episode.end = marker_end
        to_append.append(episode)

        # Recover episode title after the marker when GuessIt missed it.
        if not matches.named('episode_title'):
            # Use the filepart that contained the marker.
            after = None
            for start, end in self._search_spans(matches):
                if start <= marker_start < end:
                    after = matches.input_string[marker_end:end]
                    break
            if after:
                title_match = self.title_after_marker.match(after)
                if not title_match and kind == 'compact':
                    # compact pattern already requires a letter after; take until next dash/tag.
                    title_match = re.match(
                        r'[\s._-]+(?P<title>.+?)(?:\s*[_\-[(].*|\s*-\s*\d{4}\b|\s*$)',
                        after,
                        re.IGNORECASE | re.DOTALL,
                    )
                if title_match:
                    raw_title = cleanup(title_match.group('title'))
                    if raw_title and len(raw_title) >= 3:
                        episode_title = copy.copy(template[0])
                        episode_title.name = 'episode_title'
                        episode_title.value = raw_title
                        to_append.append(episode_title)

        return to_remove, to_append


class EnsureDashSeparatedEpisodeTitle(Rule):
    """Capture ``Show - Episode Title - tags`` when GuessIt left no episode_title.

    Documentary rips often omit SxEx and only carry the episode title between
    dashes. Title-priority matching in NameParser needs that field.
    """

    priority = POST_PROCESS
    consequence = AppendMatch
    pattern = re.compile(
        r'(?is)^(?P<title>.+?)\s+[-–—]\s+(?P<episode_title>.+?)\s+[-–—]\s+'
        r'(?P<tags>(?:.|\n)*)$'
    )
    # Show - Episode Title_France5.2020-01-02.ext
    underscore_channel = re.compile(
        r'(?is)^(?P<title>.+?)\s+[-–—]\s+(?P<episode_title>.+?)'
        r'_(?P<channel>Fr\s?5|France\s?5|Arte|ARTE|TF1|M6)\b'
    )
    junk_title = re.compile(
        r'(?i)^(hdtv|web[\s.-]?dl|webrip|bluray|dvdrip|doc(?:umentaire)?|fr|vf|vost'
        r'|proper|repack|\d{3,4}p|x264|x265|h\.?264|h\.?265)$'
    )

    def enabled(self, context):
        """Apply broadcast heuristics only during contextual manual parsing."""
        return bool(context.get('contextual_manual'))

    def when(self, matches, context):
        """Evaluate the rule."""
        if matches.named('episode_title'):
            return
        if matches.named('episode') or matches.named('absolute_episode'):
            return

        fileparts = matches.markers.named('path')
        spans = (
            [(part.start, part.end) for part in marker_sorted(fileparts, matches)]
            if fileparts else [(0, len(matches.input_string))]
        )

        for start, end in spans:
            chunk = matches.input_string[start:end]
            chunk_no_ext = re.sub(r'\.[A-Za-z0-9]{2,4}$', '', chunk)
            parsed = self.pattern.match(chunk_no_ext) or self.underscore_channel.match(chunk_no_ext)
            if not parsed:
                continue
            episode_title = cleanup(parsed.group('episode_title'))
            if not episode_title or self.junk_title.match(episode_title):
                continue
            if len(episode_title) < 8:
                continue

            template = matches.named('title') or matches.named('release_group')
            if not template:
                continue
            new_title = copy.copy(template[0])
            new_title.name = 'episode_title'
            new_title.value = episode_title
            new_title.start = start + parsed.start('episode_title')
            new_title.end = start + parsed.end('episode_title')
            return [new_title]

        return


def rules():
    """Return all custom rules to be applied to guessit default api.

    IMPORTANT! The order is important.
    Certain rules needs to be executed first, and others should be executed at the end.
    DO NOT define priority or dependency in each rule, it can become a mess. Better to just define the correct order
    in this method.

    Builder for rebulk object.
    :return: Created Rebulk object
    :rtype: Rebulk
    """
    return Rebulk().rules(
        BlacklistedReleaseGroup,
        FixTvChaosUkWorkaround,
        FixAnimeReleaseGroup,
        FixInvalidAbsoluteReleaseGroups,
        AnimeWithSeasonAbsoluteEpisodeNumbers,
        AnimeWithSeasonMultipleEpisodeNumbers,
        AnimeWithMultipleSeasons,
        AnimeAbsoluteEpisodeNumbers,
        RestoreSeasonFromXPattern,
        ExtractSeasonFromTitleSeasonWord,
        FixLeadingDashEpisodeTitle,
        AbsoluteEpisodeNumbers,
        AbsoluteEpisodeWithX26Y,
        FixEpisodeTitleAsMultiSeason,
        OnePreGroupAsMultiEpisode,
        PartsAsEpisodeNumbers,
        RemoveInvalidEpisodeSeparator,
        SeasonDashEpisodeNumbers,
        FrenchEpisodeOfTotal,
        FrenchBroadcastEpisodeMarkers,
        EnsureDashSeparatedEpisodeTitle,
        CleanupBroadcastFilenameTags,
        CreateAliasWithAlternativeTitles,
        CreateAliasWithCountryOrYear,
        FixTitlesThatExistOfAbsoluteEpisodeNumbers,
        FixTitlesThatExistOfYearNumbers,
        ReleaseGroupPostProcessor,
        DemoteOrphanReleaseGroupToEpisodeTitle,
        RemoveTechBrandEpisodeTitle,
        FixParentFolderReplacingTitle,
        FixMultipleSources,
        AudioCodecStandardizer,
        SourceStandardizer,
        VideoEncoderRule,
        CreateProperTags,
        AvoidMultipleValuesRule,
    )
