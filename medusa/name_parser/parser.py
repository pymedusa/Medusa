# coding=utf-8

"""Parser module which contains NameParser class."""
from __future__ import unicode_literals

import logging
import time
from collections import OrderedDict

import guessit

from medusa import (
    common,
    db,
    helpers,
    scene_exceptions,
    scene_numbering,
)
from medusa.helper.common import episode_num
from medusa.indexers.api import indexerApi
from medusa.indexers.exceptions import (
    IndexerEpisodeNotFound,
    IndexerError,
    IndexerException,
)
from medusa.logger.adapters.style import BraceAdapter
from medusa.name_parser.cache import BaseCache

from six import iteritems

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class NameParser(object):
    """Responsible to parse release names."""

    def __init__(self, series=None, try_indexers=False, naming_pattern=False, parse_method=None,
                 allow_multi_season=False, air_by_date=None):
        """Initialize the class.

        :param series:
        :type series: medusa.tv.Series
        :param try_indexers:
        :type try_indexers: bool
        :param naming_pattern:
        :type naming_pattern: bool
        :param parse_method: normal or anime
        :type parse_method: str or None
        :param allow_multi_season:
        :type allow_multi_season: bool
        :param air_by_date: Opt into numeric MM.YYYY month conversion without
            forcing series identity. Defaults to the series flag when series is set.
        :type air_by_date: bool or None
        """
        self.series = series
        self.try_indexers = try_indexers
        self.naming_pattern = naming_pattern
        self.allow_multi_season = allow_multi_season
        self.show_type = parse_method or ('anime' if series and series.is_anime else 'normal')
        if air_by_date is None:
            self.air_by_date = bool(series and series.air_by_date)
        else:
            self.air_by_date = bool(air_by_date)

    @staticmethod
    def _get_episodes_by_air_date(result):
        airdate = result.air_date
        main_db_con = db.DBConnection()

        # Month-only scene releases (Mai.2016, 05.2016, ...) do not include the
        # broadcast day. Day=1 on the guessed date is only a placeholder — the
        # real episode often airs later in the month.
        # Only use the month-range lookup when GuessIt marked date_precision as
        # month. A real full airdate on the 1st (e.g. 2026.05.01) must stay an
        # exact-day match, even if no row exists for that day.
        if getattr(result, 'date_precision', None) == 'month':
            from medusa.helper.month_names import month_date_range
            month_start, month_end = month_date_range(airdate.year, airdate.month)
            month_results = main_db_con.select(
                'SELECT season, episode FROM tv_episodes '
                'WHERE indexer = ? AND showid = ? AND airdate >= ? AND airdate < ? '
                'ORDER BY airdate',
                [result.series.indexer, result.series.series_id,
                 month_start.toordinal(), month_end.toordinal()])
            if len(month_results) == 1:
                log.debug(
                    'Resolved month-only release {year}-{month:02d} to episode '
                    '{season}x{episode} (broadcast day is not the placeholder day)',
                    {
                        'year': airdate.year,
                        'month': airdate.month,
                        'season': month_results[0]['season'],
                        'episode': month_results[0]['episode'],
                    }
                )
                return month_results
            # Ambiguous month (0 or 2+ episodes): do not guess.
            return []

        return main_db_con.select(
            'SELECT season, episode FROM tv_episodes WHERE indexer = ? AND showid = ? AND airdate = ?',
            [result.series.indexer, result.series.series_id, airdate.toordinal()])

    def _parse_air_by_date(self, result):
        """
        Parse anime season episode results.

        Translate scene episode and season numbering to indexer numbering,
        using an air date to indexer season/episode translation.

        :param result: Guessit parse result object.
        :return: tuple of found indexer episode numbers and indexer season numbers
        """
        log.debug('Series {name} is air by date', {'name': result.series.name})

        new_episode_numbers = []
        new_season_numbers = []

        episode_by_air_date = self._get_episodes_by_air_date(result)

        season_number = None
        episode_numbers = []

        if episode_by_air_date:
            season_number = int(episode_by_air_date[0]['season'])
            episode_numbers = [int(episode_by_air_date[0]['episode'])]

            # Use the next query item if we have multiple results
            # and the current one is a special episode (season 0)
            if season_number == 0 and len(episode_by_air_date) > 1:
                season_number = int(episode_by_air_date[1]['season'])
                episode_numbers = [int(episode_by_air_date[1]['episode'])]

            log.debug(
                'Database info for series {name}: Season: {season} Episode(s): {episodes}', {
                    'name': result.series.name,
                    'season': season_number,
                    'episodes': episode_numbers
                }
            )

        if season_number is None or not episode_numbers:
            log.debug('Series {name} has no season or episodes, using indexer',
                      {'name': result.series.name})

            # Month-only releases: the guessed day is not the air day. Prefer DB
            # month match above; indexer aired_on(exact day) would be wrong.
            if getattr(result, 'date_precision', None) == 'month':
                log.warning(
                    'Unable to find a unique episode in {year}-{month:02d} for series {name}. Skipping',
                    {
                        'year': result.air_date.year,
                        'month': result.air_date.month,
                        'name': result.series.name,
                    }
                )
                return [], []

            indexer_api_params = indexerApi(result.series.indexer).api_params.copy()
            if result.series.lang:
                indexer_api_params['language'] = result.series.lang

            indexer_api = indexerApi(result.series.indexer).indexer(**indexer_api_params)
            try:
                tv_episode = indexer_api[result.series.indexerid].aired_on(result.air_date)[0]

                season_number = int(tv_episode['seasonnumber'])
                episode_numbers = [int(tv_episode['episodenumber'])]
                log.debug(
                    'Indexer info for series {name}: {ep}', {
                        'name': result.series.name,
                        'ep': episode_num(season_number, episode_numbers[0]),
                    }
                )
            except IndexerEpisodeNotFound:
                log.warning(
                    'Unable to find episode with date {date} for series {name}. Skipping',
                    {'date': result.air_date, 'name': result.series.name}
                )
                episode_numbers = []
            except IndexerError as error:
                log.warning(
                    'Unable to contact {indexer_api.name}: {error!r}',
                    {'indexer_api': indexer_api, 'error': error}
                )
                episode_numbers = []
            except IndexerException as error:
                log.warning(
                    'Indexer exception: {indexer_api.name}: {error!r}',
                    {'indexer_api': indexer_api, 'error': error}
                )
                episode_numbers = []

        for episode_number in episode_numbers:
            season = season_number
            episode = episode_number

            (idx_season, idx_episode) = scene_numbering.get_numbering(
                result.series,
                episode_number,
                season_number
            )

            if idx_season is not None:
                season = idx_season
            if idx_episode is not None:
                episode = idx_episode

            new_season_numbers.append(season)
            new_episode_numbers.append(episode)

        return new_episode_numbers, new_season_numbers

    @staticmethod
    def _parse_anime(result):
        """Resolve each release number to its indexer episode, season and absolute number."""
        series = result.series
        scene_season = result.season_number
        season_exception = None
        if scene_season is None:
            season_exception = scene_exceptions.get_season_from_name(series, result.series_name)

        release_numbers = result.ab_episode_numbers or result.episode_numbers
        if not release_numbers:
            season = season_exception if season_exception is not None else scene_season
            return [], [season], []

        episodes, seasons, absolutes = [], [], []
        absolute_release = bool(result.ab_episode_numbers)
        used_override = False
        for number in release_numbers:
            # For absolute releases, a scene alias can identify a season within the parent show.
            lookup_season = season_exception if absolute_release else scene_season
            target = scene_numbering.get_custom_numbering(series, number, lookup_season)
            if target is not None:
                used_override = True
                season, episode, absolute = target
                log.debug('Manual mapping for {show} {scene}: {target}', {
                    'show': series.name, 'scene': episode_num(lookup_season, number), 'target': target,
                })
            elif absolute_release:
                absolute = scene_numbering.get_abs_number(series, number, lookup_season)
                if absolute is None:
                    absolute = number
                season, matches = helpers.get_all_episodes_from_absolute_number(series, [absolute])
                episode = matches[0] if matches else None
            else:
                absolute = scene_numbering.get_abs_number(series, number, scene_season)
                season, episode = scene_numbering.get_numbering(series, number, scene_season, check_custom=False)
                if episode is None:
                    season, episode = scene_season, number

            if episode is not None:
                episodes.append(episode)
            if season is not None:
                seasons.append(season)
            if absolute is not None:
                absolutes.append(absolute)

        # An unmapped release can contain both an absolute and a regular GuessIt number.
        # Only preserve the raw numbers when no manual target supersedes them.
        if not used_override and absolute_release:
            episodes = episodes or result.episode_numbers
            if not seasons and scene_season is not None:
                seasons.append(scene_season)

        return episodes, seasons, absolutes

    @staticmethod
    def _parse_series(result):
        new_episode_numbers = []
        new_season_numbers = []
        new_absolute_numbers = []

        ex_season = scene_exceptions.get_season_from_name(result.series, result.series_name) or result.season_number
        if ex_season is None:
            ex_season = 1
            log.info(
                "For the show {name} we could not parse a season number. We did match the title, so we'll asume season 1",
                {'name': result.series.name}
            )

        if result.episode_numbers:
            for episode_number in result.episode_numbers:
                season = ex_season
                episode = episode_number

                (idx_season, idx_episode) = scene_numbering.get_numbering(
                    result.series,
                    episode_number,
                    ex_season
                )

                if idx_season is not None:
                    season = idx_season
                if idx_episode is not None:
                    episode = idx_episode

                new_season_numbers.append(season)
                new_episode_numbers.append(episode)
        else:
            # No episode numbers. Treat it like a season pack.
            new_season_numbers.append(ex_season)

        return new_episode_numbers, new_season_numbers, new_absolute_numbers

    @staticmethod
    def _parse_special(result):
        new_episode_numbers = []
        new_season_numbers = []

        episode_title = result.guess.get('episode_title')
        if not episode_title:
            log.info(
                '{name}: This episode is marked as a special. We could not find an episode title. And we need that to map it to an episode in the library.',
                {'name': result.series.name}
            )
            return new_episode_numbers, new_season_numbers

        # Sanitize the episode title.
        episode_title = episode_title.lower()
        if episode_title.startswith('special'):
            episode_title = episode_title.split('special')[-1].strip()

        all_episodes = result.series.get_all_episodes(season=0)
        for special_episode in all_episodes:
            if special_episode.name.lower() == episode_title:
                new_season_numbers.append(0)
                new_episode_numbers.append(special_episode.episode)
                return new_episode_numbers, new_season_numbers

        return [], []

    def _cache_name(self, name):
        """Build a cache key that separates air-by-date GuessIt context.

        Numeric MM.YYYY conversion depends on air_by_date, so a result from one
        context must not be reused in the other.
        """
        if self.air_by_date:
            return 'air_by_date:{0}'.format(name)
        return name

    def _parse_string(self, name):
        options = dict(show_type=self.show_type)
        # Numeric MM.YYYY is ambiguous with S2016E05; only opt into month/year
        # conversion when air-by-date context was requested (explicitly or via series).
        if self.air_by_date:
            options['air_by_date'] = True
        guess = guessit.guessit(name, options)

        result = self.to_parse_result(name, guess)
        search_series = helpers.get_show(result.series_name, self.try_indexers) if not self.naming_pattern else None

        if not search_series and not self.naming_pattern:
            title = guess.get('title')
            alias = guess.get('alias')
            year = guess.get('year')

            # Only fall back for the exact year alias produced by CreateAliasWithCountryOrYear.
            if title and year and alias == '{title} {year}'.format(title=title, year=year):
                candidate = helpers.get_show(title, self.try_indexers)
                candidate_year = candidate and (candidate.imdb_year or candidate.start_year)
                if candidate_year == year:
                    search_series = candidate

        # confirm passed in show object indexer id matches result show object indexer id
        series_obj = None if search_series and self.series and search_series.indexerid != self.series.indexerid else search_series
        result.series = series_obj or self.series

        # RSS and post-processing start with a bare NameParser(), so numeric
        # MM.YYYY stays disabled until the series is known. Once title
        # resolution identifies an air-by-date series, reparse with that
        # GuessIt context. air_by_date remains independent of series identity
        # and of the cache key used below.
        if (
            result.series
            and result.series.air_by_date
            and not self.air_by_date
            and not self.naming_pattern
        ):
            return NameParser(
                series=result.series,
                try_indexers=self.try_indexers,
                naming_pattern=self.naming_pattern,
                parse_method=self.show_type,
                allow_multi_season=self.allow_multi_season,
                air_by_date=True,
            )._parse_string(name)

        # if this is a naming pattern test or result doesn't have a show object then return best result
        if not result.series or self.naming_pattern:
            return result

        new_episode_numbers = []
        new_season_numbers = []
        new_absolute_numbers = []

        parsed_anime = False
        # Try to map special episodes without an episode number using the episode title.
        if result.is_episode_special and not result.episode_numbers:
            new_episode_numbers, new_season_numbers = self._parse_special(result)

        # if we have an air-by-date show and the result is air-by-date,
        # then get the real season/episode numbers
        elif result.series.air_by_date and result.is_air_by_date:
            new_episode_numbers, new_season_numbers = self._parse_air_by_date(result)

        elif result.series.is_anime or result.is_anime:
            parsed_anime = True
            new_episode_numbers, new_season_numbers, new_absolute_numbers = self._parse_anime(result)

        else:
            new_episode_numbers, new_season_numbers, new_absolute_numbers = self._parse_series(result)

        # Remove None from the list of seasons, as we can't sort on that
        new_season_numbers = sorted({season for season in new_season_numbers if season is not None})

        if not new_season_numbers and not new_absolute_numbers:
            raise InvalidNameException('The result that was found ({result_name}) is not yet supported by Medusa '
                                       'and will be skipped. Sorry.'.format(result_name=result.original_name))

        # need to do a quick sanity check here ex. It's possible that we now have episodes
        # from more than one season (by tvdb numbering), and this is just too much
        # for the application, so we'd need to flag it.
        if len(new_season_numbers) > 1:
            raise InvalidNameException('Scene numbering results episodes from seasons {seasons}, (i.e. more than one) '
                                       'and Medusa does not support this. Sorry.'.format(seasons=new_season_numbers))

        # If guess it's possible that we'd have duplicate episodes too,
        # so lets eliminate them
        new_episode_numbers = sorted(set(new_episode_numbers))

        # maybe even duplicate absolute numbers so why not do them as well
        new_absolute_numbers = sorted(set(new_absolute_numbers))

        if parsed_anime or new_absolute_numbers:
            result.ab_episode_numbers = new_absolute_numbers
        if parsed_anime or new_episode_numbers:
            result.episode_numbers = new_episode_numbers
        if parsed_anime or new_season_numbers:
            result.season_number = new_season_numbers[0] if new_season_numbers else None

        # For anime that we still couldn't get a season, let's assume we should use 1.
        if result.series.is_anime and result.season_number is None and result.episode_numbers:
            result.season_number = 1
            log.info(
                'Unable to parse season number for anime {name}, '
                'assuming absolute numbered anime with season 1',
                {'name': result.series.name}
            )

        if result.series.is_scene:
            log.debug(
                'Converted parsed result {original} into {result}',
                {'original': result.original_name, 'result': result}
            )

        return result

    @staticmethod
    def erase_cached_parse(indexer, indexer_id):
        """Remove all names from given indexer and indexer_id."""
        name_parser_cache.remove_by_indexer(indexer, indexer_id)

    def parse(self, name, cache_result=True, use_cache=True):
        """Parse the name into a ParseResult.

        :param name:
        :type name: str
        :param cache_result:
        :type cache_result: bool
        :param use_cache:
        :type use_cache: bool
        :return:
        :rtype: ParseResult
        """
        name = helpers.unicodify(name)
        cache_name = self._cache_name(name)

        if self.naming_pattern:
            cache_result = False

        if use_cache:
            cached = name_parser_cache.get(cache_name)
            if cached:
                return cached

        start_time = time.time()
        result = self._parse_string(name)
        if result:
            result.total_time = time.time() - start_time

        self.assert_supported(result)

        if cache_result:
            name_parser_cache.add(cache_name, result)
            log.debug('Parsed {name} into {result} and added to cache', {'name': name, 'result': result})
        else:
            log.debug('Parsed {name} into {result}', {'name': name, 'result': result})

        return result

    @staticmethod
    def assert_supported(result):
        """Whether or not the result is supported.

        :param result:
        :type result: ParseResult
        """
        if not result.series:
            raise InvalidShowException('Unable to match {result.original_name} to a series in your database. '
                                       'Parser result: {result}'.format(result=result))

        log.debug(
            'Matched release {release} to a series in your database: {name} using guessit title: {title}',
            {'release': result.original_name, 'name': result.series.name, 'title': result.guess.get('title')}
        )

        if result.season_number is None and not result.episode_numbers and \
                result.air_date is None and not result.ab_episode_numbers and not result.series_name:
            raise InvalidNameException('Unable to parse {result.original_name}. No episode numbering info. '
                                       'Parser result: {result}'.format(result=result))

        if result.season_number is not None and not result.episode_numbers and \
                not result.ab_episode_numbers and result.is_episode_special:
            raise InvalidNameException('Discarding {result.original_name}. Season special is not supported yet. '
                                       'Parser result: {result}'.format(result=result))

    def to_parse_result(self, name, guess):
        """Guess the episode information from a given release name.

        Uses guessit and returns a dictionary with keys and values according to ParseResult
        :param name:
        :type name: str
        :param guess:
        :type guess: dict
        :return:
        :rtype: ParseResult
        """
        if not self.allow_multi_season:
            season_numbers = helpers.ensure_list(guess.get('season'))
            if len(season_numbers) > 1:
                raise InvalidNameException(
                    "Discarding result. Multi-season detected for '{name}': {guess}"
                    .format(name=name, guess=guess))

            versions = helpers.ensure_list(guess.get('version'))
            if len(versions) > 1:
                raise InvalidNameException(
                    "Discarding result. Multi-version detected for '{name}': {guess}"
                    .format(name=name, guess=guess))

        return ParseResult(guess, original_name=name, series_name=guess.get('alias') or guess.get('title'),
                           season_number=helpers.single_or_list(season_numbers, self.allow_multi_season),
                           episode_numbers=helpers.ensure_list(guess.get('episode')),
                           ab_episode_numbers=helpers.ensure_list(guess.get('absolute_episode')),
                           air_date=guess.get('date'), release_group=guess.get('release_group'),
                           proper_tags=helpers.ensure_list(guess.get('proper_tag')), version=guess.get('version', -1),
                           episode_details=helpers.ensure_list(guess.get('episode_details')),
                           date_precision=guess.get('date_precision'))


class ParseResult(object):
    """Represent the release information for a given name."""

    def __init__(self, guess, series_name=None, season_number=None, episode_numbers=None, ab_episode_numbers=None,
                 air_date=None, release_group=None, proper_tags=None, version=None, original_name=None,
                 episode_details=None, date_precision=None):
        """Initialize the class.

        :param guess:
        :type guess: dict
        :param series_name:
        :type series_name: str
        :param season_number:
        :type season_number: int
        :param episode_numbers:
        :type episode_numbers: list of int
        :param ab_episode_numbers:
        :type ab_episode_numbers: list of int
        :param air_date:
        :type air_date: date
        :param release_group:
        :type release_group: str
        :param proper_tags:
        :type proper_tags: list of str
        :param version:
        :type version: int
        :param original_name:
        :type original_name: str
        :param episode_details:
        :type episode_details: list of str
        :param date_precision:
        :type date_precision: str or None
        """
        self.original_name = original_name
        self.series_name = series_name
        self.season_number = season_number
        self.episode_numbers = episode_numbers if episode_numbers else []
        self.ab_episode_numbers = ab_episode_numbers if ab_episode_numbers else []
        self.quality = self.get_quality(guess)
        self.release_group = release_group
        self.air_date = air_date
        self.date_precision = date_precision
        self.series = None
        self.version = version
        self.proper_tags = proper_tags
        self.guess = guess
        self.total_time = None
        self.episode_details = episode_details

    def __eq__(self, other):
        """Equal implementation.

        :param other:
        :return:
        :rtype: bool
        """
        return other and all([
            self.series_name == other.series_name,
            self.season_number == other.season_number,
            self.episode_numbers == other.episode_numbers,
            self.release_group == other.release_group,
            self.air_date == other.air_date,
            self.ab_episode_numbers == other.ab_episode_numbers,
            self.series == other.series,
            self.quality == other.quality,
            self.version == other.version,
            self.proper_tags == other.proper_tags,
            self.is_episode_special == other.is_episode_special,
            self.video_codec == other.video_codec
        ])

    def __str__(self):
        """String.

        :return:
        :rtype: str
        """
        obj = OrderedDict(self.guess, **dict(season=self.season_number,
                                             episode=self.episode_numbers,
                                             absolute_episode=self.ab_episode_numbers,
                                             quality=common.Quality.qualityStrings[self.quality],
                                             total_time=self.total_time))
        return helpers.canonical_name(obj, fmt='{key}: {value}', separator=', ')

    def to_dict(self):
        """Return an dict representation."""
        return OrderedDict(self.guess, **dict(season=self.season_number,
                                              episode=self.episode_numbers,
                                              absolute_episode=self.ab_episode_numbers,
                                              quality=common.Quality.qualityStrings[self.quality],
                                              total_time=self.total_time))

    # Python 2 compatibility
    __unicode__ = __str__

    def get_quality(self, guess, extend=False):
        """Return video quality from guess or name.

        :return:
        :rtype: Quality
        """
        quality = common.Quality.from_guessit(guess)
        if quality != common.Quality.UNKNOWN:
            return quality
        return common.Quality.name_quality(self.original_name, self.is_anime, extend)

    @property
    def is_air_by_date(self):
        """Whether or not this episode has air date.

        :return:
        :rtype: bool
        """
        return bool(self.air_date)

    @property
    def is_anime(self):
        """Whether or not this episode is an anime.

        :return:
        :rtype: bool
        """
        return bool(self.ab_episode_numbers)

    @property
    def is_episode_special(self):
        """Whether or not it represents a special episode.

        :return:
        :rtype: bool
        """
        return self.guess.get('episode_details') == 'Special'

    @property
    def video_codec(self):
        """Return video codec.

        :return:
        :rtype: str
        """
        return self.guess.get('video_codec')


class NameParserCache(BaseCache):
    """Name parser cache."""

    def remove_by_indexer(self, indexer, indexer_id):
        """Remove cache item given indexer and indexer_id."""
        with self.lock:
            to_remove = [
                cached_name
                for cached_name, cached_parsed_result in iteritems(self.cache)
                if cached_parsed_result.series.indexer == indexer
                and cached_parsed_result.series.indexerid == indexer_id
            ]
            for item in to_remove:
                del self.cache[item]
                log.debug('Removed cached parse result for {name}', {'name': item})


name_parser_cache = NameParserCache()


class InvalidNameException(Exception):
    """The given release name is not valid."""


class InvalidShowException(Exception):
    """The given show name is not valid."""
