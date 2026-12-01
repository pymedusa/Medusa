# coding=utf-8

"""Provider code for Generic Provider."""

from __future__ import unicode_literals

import logging
import operator
import re
from builtins import map
from builtins import object
from builtins import str
from datetime import datetime, timedelta
from os.path import join

from dateutil import parser, tz

import guessit

from medusa import (
    app,
    config,
    scene_exceptions,
    tv,
    ui,
)
from medusa.classes import SearchResult
from medusa.common import (
    MULTI_EP_RESULT,
    Quality,
    SEASON_RESULT,
    USER_AGENT,
)
from medusa.db import DBConnection
from medusa.helper.common import (
    sanitize_filename,
)
from medusa.helpers import (
    chmod_as_parent, download_file,
)
from medusa.indexers.config import INDEXER_TVDBV2
from medusa.logger.adapters.style import BraceAdapter
from medusa.name_parser.parser import (
    InvalidNameException,
    InvalidShowException,
    NameParser,
)
from medusa.search import FORCED_SEARCH, PROPER_SEARCH
from medusa.search.release_matcher import (
    ReleaseMatcher,
    expected_release_numbering,
    extract_strong_numbering,
    has_explicit_non_video_extension,
)
from medusa.session.core import ProviderSession
from medusa.show.show import Show

from pytimeparse import parse

from requests.utils import add_dict_to_cookiejar, dict_from_cookiejar

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

# Keep a list of per provider of recent provider search results
recent_results = {}


class GenericProvider(object):
    """Generic provider."""

    NZB = 'nzb'
    TORRENT = 'torrent'
    NEWZNAB = 'newznab'
    TORZNAB = 'torznab'
    TORRENTRSS = 'torrentrss'
    PROWLARR = 'prowlarr'

    def __init__(self, name):
        """Initialize the class."""
        self.name = name

        self.anime_only = False
        self.cache = tv.Cache(self)
        self.enable_backlog = False
        self.enable_manualsearch = False
        self.enable_daily = False
        self.enabled = False
        self.headers = {'User-Agent': USER_AGENT}
        self.proper_strings = ['PROPER|REPACK|REAL|RERIP']
        self.provider_type = None  # generic type. For ex: nzb or torrent
        self.provider_sub_type = None  # specific type. For ex: neznab or torznab
        self.public = False
        self.search_fallback = False
        self.search_mode = None
        self.session = ProviderSession(cloudflare=True)
        self.session.headers.update(self.headers)
        self.series = None
        self.supports_absolute_numbering = False
        self.supports_backlog = True
        self.url = ''
        self.urls = {}

        # Ability to override the search separator. As for example anizb is using '*' instead of space.
        self.search_separator = ' '
        self.season_templates = (
            'S{season:0>2}',  # example: 'Series.Name.S03'
        )

        # Use and configure the attribute enable_cookies to show or hide the cookies input field per provider
        self.enable_cookies = False
        self.cookies = ''

        # Paramaters for reducting the daily search results parsing
        self.max_recent_items = 5
        self.stop_at = 3

        # Delay downloads
        self.enable_search_delay = False
        self.search_delay = 480  # minutes

    @classmethod
    def kind(cls):
        """Return the name of the current class."""
        return cls.__name__

    def create_magnet(self, filename, result):
        """
        Create a .magnet file containing the Magnet URI.

        :param filename: base filename (without extension).
        :param result: SearchResult object.
        :returns: True if the magnet file is created and verified.
        """
        filename_ext = '{filename}.magnet'.format(filename=filename)
        log.info('Saving magnet file {result} to {location}',
                 {'result': result.name, 'location': filename_ext})

        with open(filename_ext, 'w', encoding='utf-8') as fp:
            fp.write(result.url)

        if self._verify_magnet(filename_ext):
            log.info('Saved .magnet file {result} to {location}',
                     {'result': result.name, 'location': filename_ext})
            chmod_as_parent(filename)
            return True
        return False

    def download_result(self, result):
        """Download result from provider."""
        if not self.login():
            return False

        urls, filename = self._make_url(result)

        for url in urls:
            if 'NO_DOWNLOAD_NAME' in url:
                continue

            if url.startswith('http'):
                self.headers.update({
                    'Referer': '/'.join(url.split('/')[:3]) + '/'
                })

            log.info('Downloading {result} from {provider} at {url}',
                     {'result': result.name, 'provider': self.name, 'url': url})

            verify = False if self.public else None

            filename_ext = '{filename}.{provider_type}'.format(
                filename=filename, provider_type=result.provider.provider_type
            )
            if download_file(url, filename_ext, session=self.session, headers=self.headers,
                             verify=verify):

                if self._verify_download(filename_ext):
                    log.info('Saved {result} to {location}',
                             {'result': result.name, 'location': filename_ext})
                    return True

            if result.url.startswith('magnet:') and app.SAVE_MAGNET_FILE:
                if self.create_magnet(filename, result):
                    return True

        log.warning('Failed to download any results for {result}',
                    {'result': result.name})

        return False

    def _make_url(self, result):
        """Return url if result is a Magnet link."""
        urls = []
        filename = ''

        if not result or not result.url:
            return urls, filename

        urls = [result.url]
        result_name = sanitize_filename(result.name)

        # TODO: Remove this in future versions, kept for the warning
        # Some NZB providers (e.g. Jackett) can also download torrents
        # A similar check is performed for NZB splitting in medusa/search/core.py @ search_providers()
        if (result.url.endswith(GenericProvider.TORRENT)
                or result.url.startswith('magnet:')) and self.provider_type == GenericProvider.NZB:
            filename = join(app.TORRENT_DIR, result_name + '.torrent')
            log.warning('Using Jackett providers as Newznab providers is deprecated!'
                        ' Switch them to Jackett providers as soon as possible.')
        else:
            filename = join(self._get_storage_dir(), result_name + '.' + self.provider_type)

        return urls, filename

    def _verify_download(self, file_name):
        return True

    def get_content(self, url, params=None, timeout=30, **kwargs):
        """Retrieve the torrent/nzb content."""
        return self.session.get_content(url, params=params, timeout=timeout, **kwargs)

    def find_propers(self, proper_candidates):
        """Find propers in providers."""
        results = []

        for proper_candidate in proper_candidates:
            series_obj = Show.find_by_id(app.showList, proper_candidate['indexer'], proper_candidate['showid'])

            if series_obj:
                self.series = series_obj
                episode_obj = series_obj.get_episode(proper_candidate['season'], proper_candidate['episode'])

                for term in self.proper_strings:
                    search_strings = self._get_episode_search_strings(episode_obj, add_string=term)

                    for item in self.search(search_strings[0], ep_obj=episode_obj):
                        search_result = self.get_result(series=series_obj, item=item)
                        if search_result in results:
                            continue

                        search_result.search_type = PROPER_SEARCH
                        results.append(search_result)

        return results

    def search_results_in_cache(self, episodes):
        """
        Search episodes based on param in cache.

        Search the cache (db) for this provider
        :param episodes: List of Episode objects

        :return: A dict of search results, ordered by episode number
        """
        return self.cache.find_episodes(episodes)

    @staticmethod
    def _use_contextual_matching(manual_search, episodes, search_mode, manual_search_type):
        return (
            manual_search
            and len(episodes) == 1
            and search_mode == 'eponly'
            and manual_search_type == 'episode'
        )

    @staticmethod
    def _apply_parsed_result_to_search_result(search_result, parsed_result):
        search_result.parsed_result = parsed_result
        search_result.series = parsed_result.series
        search_result.quality = parsed_result.quality
        search_result.release_group = parsed_result.release_group
        search_result.version = parsed_result.version
        search_result.actual_season = parsed_result.season_number
        search_result.actual_episodes = parsed_result.episode_numbers

    @staticmethod
    def _parsed_result_matches_series(parsed_result, series):
        return (
            parsed_result.series
            and parsed_result.series.indexer == series.indexer
            and parsed_result.series.series_id == series.series_id
        )

    @staticmethod
    def _build_minimal_parse_result(release_name, series, parse_method):
        guess = guessit.guessit(
            release_name,
            dict(show_type=parse_method, contextual_manual=True)
        )
        parser = NameParser(
            series=series,
            parse_method=parse_method,
            contextual_manual=True,
        )
        result = parser.to_parse_result(release_name, guess)
        result.series = series
        return result

    def _apply_contextual_manual_parse(self, search_result, series, target_episode, contextual_matcher):
        """Parse and match a release for a single-episode manual search."""
        parse_method = ('normal', 'anime')[series.is_anime]
        release_name = search_result.name

        if has_explicit_non_video_extension(release_name):
            log.debug(
                'Rejected release because the filename extension is not a supported video type: {release_name}',
                {'release_name': release_name}
            )
            search_result.add_cache_entry = False
            search_result.result_wanted = False
            return False

        parsed_result = None
        strict_succeeded = False
        try:
            parsed_result = NameParser(parse_method=parse_method).parse(
                release_name,
                cache_result=False,
                use_cache=False,
            )
            strict_succeeded = True
        except (InvalidNameException, InvalidShowException) as error:
            log.debug(
                'Strict release parsing failed: {release_name}, with error: {error}',
                {'release_name': release_name, 'error': error}
            )

        if strict_succeeded and parsed_result.series and not self._parsed_result_matches_series(
            parsed_result, series
        ):
            # A confirmed different series must not fall through to title matching
            # for the requested show (spin-offs / similarly named series).
            log.debug(
                'Rejected release because strict parsing matched a different series: {release_name}',
                {'release_name': release_name}
            )
            search_result.add_cache_entry = False
            search_result.result_wanted = False
            return False

        reliable = extract_strong_numbering(release_name)
        if strict_succeeded and reliable:
            strong_season, strong_episodes = reliable
            expected_season, expected_episode = expected_release_numbering(series, target_episode)
            if strong_season == expected_season and expected_episode in strong_episodes:
                # The explicit marker proves this is the requested episode. Keep the
                # parsed numbering (multi-episode releases) only when it still covers
                # the requested episode, otherwise restore the requested numbering.
                if (parsed_result.season_number != target_episode.season
                        or target_episode.episode not in (parsed_result.episode_numbers or [])):
                    log.debug(
                        'Restoring requested numbering {season}x{episode} for reliably matched release: '
                        '{release_name}',
                        {'season': target_episode.season, 'episode': target_episode.episode,
                         'release_name': release_name}
                    )
                    parsed_result.season_number = target_episode.season
                    parsed_result.episode_numbers = [target_episode.episode]
                self._apply_parsed_result_to_search_result(search_result, parsed_result)
                return True

            log.debug(
                'Rejected release because explicit numbering conflicts with the requested episode: {release_name}',
                {'release_name': release_name}
            )
            search_result.add_cache_entry = False
            search_result.result_wanted = False
            return False

        # Preserve reliable air-date and anime-absolute identities from strict
        # parsing even when the filename has no SxxExx / 1x01 marker.
        if (
            strict_succeeded
            and self._parsed_result_matches_series(parsed_result, series)
            and parsed_result.season_number == target_episode.season
            and target_episode.episode in (parsed_result.episode_numbers or [])
        ):
            if series.air_by_date and getattr(parsed_result, 'is_air_by_date', False):
                log.info(
                    'Matched release using air date for the requested episode: {release_name}',
                    {'release_name': release_name}
                )
                self._apply_parsed_result_to_search_result(search_result, parsed_result)
                return True
            if series.is_anime and getattr(parsed_result, 'ab_episode_numbers', None):
                log.info(
                    'Matched release using anime absolute numbering for the requested episode: {release_name}',
                    {'release_name': release_name}
                )
                self._apply_parsed_result_to_search_result(search_result, parsed_result)
                return True

        advisory_parsed = None
        try:
            advisory_parsed = NameParser(
                series=series,
                parse_method=parse_method,
                contextual_manual=True,
            ).parse(
                release_name,
                cache_result=False,
                use_cache=False,
            )
        except (InvalidNameException, InvalidShowException):
            try:
                advisory_parsed = self._build_minimal_parse_result(
                    release_name,
                    series,
                    parse_method,
                )
            except (InvalidNameException, InvalidShowException) as error:
                # e.g. multi-season or multi-version names: reject this release only,
                # never abort processing of the remaining provider results.
                log.debug(
                    'Rejected release because it could not be parsed for contextual matching: '
                    '{release_name}, with error: {error}',
                    {'release_name': release_name, 'error': error}
                )
                search_result.add_cache_entry = False
                search_result.result_wanted = False
                return False

        match = contextual_matcher.match(release_name, advisory_parsed)

        if not match.matched:
            search_result.add_cache_entry = False
            search_result.result_wanted = False
            return False

        advisory_parsed.series = series
        advisory_parsed.season_number = match.season
        advisory_parsed.episode_numbers = match.episodes
        self._apply_parsed_result_to_search_result(search_result, advisory_parsed)
        if match.method != 'explicit_numbering':
            # A title-only match is only valid for this manual search. Do not
            # persist it in the provider cache, where other searches would
            # reuse it as a provider-confirmed episode match.
            search_result.add_cache_entry = False
        return True

    def find_search_results(self, series, episodes, search_mode, forced_search=False, download_current_quality=False,
                            manual_search=False, manual_search_type='episode'):
        """
        Search episodes based on param.

        Search the provider using http queries.
        :param series: Series object
        :param episodes: List of Episode objects
        :param search_mode: 'eponly' or 'sponly'
        :param forced_search: Flag if the search was triggered by a forced search
        :param download_current_quality: Flag if we want to include an already downloaded quality in the new search
        :param manual_search: Flag if the search was triggered by a manual search
        :param manual_search_type: How the manual search was started: For example an 'episode' or 'season'

        :return: A dict of search results, ordered by episode number.
        """
        self._check_auth()
        self.series = series

        season_search = (len(episodes) > 1 or manual_search_type == 'season') and search_mode == 'sponly'
        results = []

        for episode in episodes:
            search_strings = []
            if season_search:
                search_strings = self._get_season_search_strings(episode)
            elif search_mode == 'eponly':
                search_strings = self._get_episode_search_strings(episode)

            for search_string in search_strings:
                # Find results from the provider
                items = self.search(search_string, ep_obj=episode, manual_search=manual_search)
                for item in items:
                    result = self.get_result(series=series, item=item)
                    if result not in results:
                        result.quality = Quality.quality_from_name(result.name, series.is_anime)
                        results.append(result)

            # In season search, we can't loop in episodes lists as we
            # only need one episode to get the season string
            if search_mode == 'sponly':
                break

        log.debug('Found {0} unique search results', len(results))

        # sort qualities in descending order
        results.sort(key=operator.attrgetter('quality'), reverse=True)

        use_contextual_matching = self._use_contextual_matching(
            manual_search, episodes, search_mode, manual_search_type
        )
        contextual_matcher = (
            ReleaseMatcher(series, [episodes[0]])
            if use_contextual_matching
            else None
        )

        # Move through each item and parse with NameParser()
        for search_result in results:

            if forced_search:
                search_result.search_type = FORCED_SEARCH
            search_result.download_current_quality = download_current_quality
            search_result.result_wanted = True

            if use_contextual_matching:
                if not self._apply_contextual_manual_parse(
                    search_result, series, episodes[0], contextual_matcher
                ):
                    continue
            else:
                try:
                    search_result.parsed_result = NameParser(
                        parse_method=('normal', 'anime')[series.is_anime]
                    ).parse(search_result.name)
                except (InvalidNameException, InvalidShowException) as error:
                    log.debug(
                        'Error during parsing of release name: {release_name}, with error: {error}',
                        {'release_name': search_result.name, 'error': error}
                    )
                    search_result.add_cache_entry = False
                    search_result.result_wanted = False
                    continue

                self._apply_parsed_result_to_search_result(search_result, search_result.parsed_result)

            if not manual_search:
                if not (search_result.series.air_by_date or search_result.series.sports):
                    if search_mode == 'sponly':
                        if search_result.parsed_result.episode_numbers:
                            log.debug(
                                'This is supposed to be a season pack search but the result {0} is not a valid '
                                'season pack, skipping it', search_result.name
                            )
                            search_result.result_wanted = False
                            continue
                        elif not [ep for ep in episodes if
                                  search_result.parsed_result.season_number == (ep.season, ep.scene_season)
                                  [ep.series.is_scene]]:
                            log.debug(
                                'This season result {0} is for a season we are not searching for, '
                                'skipping it', search_result.name
                            )
                            search_result.result_wanted = False
                            continue
                    else:
                        # I'm going to split these up for better readability
                        # Check if at least got a season parsed.
                        if search_result.parsed_result.season_number is None:
                            log.debug(
                                "The result {0} doesn't seem to have a valid season that we are currently trying to "
                                'snatch, skipping it', search_result.name
                            )
                            search_result.result_wanted = False
                            continue

                        # Check if we at least got some episode numbers parsed.
                        if not search_result.parsed_result.episode_numbers:
                            log.debug(
                                "The result {0} doesn't seem to match an episode that we are currently trying to "
                                'snatch, skipping it', search_result.name
                            )
                            search_result.result_wanted = False
                            continue

                        # Compare the episodes and season from the result with what was searched.
                        wanted_ep = False
                        for searched_ep in episodes:
                            if searched_ep.series.is_scene and searched_ep.scene_episode:
                                season = searched_ep.scene_season
                                episode = searched_ep.scene_episode
                            else:
                                season = searched_ep.season
                                episode = searched_ep.episode

                            if (season == search_result.parsed_result.season_number
                                    and episode in search_result.parsed_result.episode_numbers):
                                wanted_ep = True
                                break

                        if not wanted_ep:
                            log.debug(
                                "The result {0} doesn't seem to match an episode that we are currently trying to "
                                'snatch, skipping it', search_result.name
                            )
                            search_result.result_wanted = False
                            continue

                    # We've performed some checks to decided if we want to continue with this result.
                    # If we've hit this, that means this is not an air_by_date and not a sports show. And it seems to be
                    # a valid result. Let's store the parsed season and episode number and continue.
                    search_result.actual_season = search_result.parsed_result.season_number
                    search_result.actual_episodes = search_result.parsed_result.episode_numbers
                else:
                    # air_by_date or sportshow.
                    search_result.same_day_special = False

                    if not search_result.parsed_result.is_air_by_date:
                        log.debug(
                            "This is supposed to be a date search but the result {0} didn't parse as one, "
                            'skipping it', search_result.name
                        )
                        search_result.result_wanted = False
                        continue
                    else:
                        # Use a query against the tv_episodes table, to match the parsed air_date against.
                        air_date = search_result.parsed_result.air_date.toordinal()
                        db = DBConnection()
                        sql_results = db.select(
                            'SELECT season, episode FROM tv_episodes WHERE indexer = ? AND showid = ? AND airdate = ?',
                            [search_result.series.indexer, search_result.series.series_id, air_date]
                        )

                        if len(sql_results) == 2:
                            if int(sql_results[0]['season']) == 0 and int(sql_results[1]['season']) != 0:
                                search_result.actual_season = int(sql_results[1]['season'])
                                search_result.actual_episodes = [int(sql_results[1]['episode'])]
                                search_result.same_day_special = True
                            elif int(sql_results[1]['season']) == 0 and int(sql_results[0]['season']) != 0:
                                search_result.actual_season = int(sql_results[0]['season'])
                                search_result.actual_episodes = [int(sql_results[0]['episode'])]
                                search_result.same_day_special = True
                        elif len(sql_results) != 1:
                            log.warning(
                                "Tried to look up the date for the episode {0} but the database didn't return proper "
                                'results, skipping it', search_result.name
                            )
                            search_result.result_wanted = False
                            continue

                        # @TODO: Need to verify and test this.
                        if search_result.result_wanted and not search_result.same_day_special:
                            search_result.actual_season = int(sql_results[0]['season'])
                            search_result.actual_episodes = [int(sql_results[0]['episode'])]

        final_results = {}
        cl = []
        # Iterate again over the search results, and see if there is anything we want.
        for search_result in results:

            # Try to cache the item if we want to.
            cache_result = search_result.add_result_to_cache(self.cache)
            if cache_result is not None:
                cl.append(cache_result)

            if not search_result.result_wanted:
                log.debug("We aren't interested in this result: {0} with url: {1}",
                          search_result.name, search_result.url)
                continue

            log.debug('Found result {0} at {1}', search_result.name, search_result.url)

            search_result.update_search_result()

            if search_result.episode_number == SEASON_RESULT:
                log.debug('Found season pack result {0} at {1}', search_result.name, search_result.url)
            elif search_result.episode_number == MULTI_EP_RESULT:
                log.debug('Found multi-episode ({0}) result {1} at {2}',
                          ', '.join(map(str, search_result.parsed_result.episode_numbers)),
                          search_result.name,
                          search_result.url)
            else:
                log.debug('Found single episode result {0} at {1}', search_result.name, search_result.url)

            if search_result.episode_number not in final_results:
                final_results[search_result.episode_number] = [search_result]
            else:
                final_results[search_result.episode_number].append(search_result)

        if cl:
            # Access to a protected member of a client class
            db = self.cache._get_db()
            db.mass_action(cl)

        return final_results

    def get_id(self):
        """Get ID of the provider."""
        return GenericProvider.make_id(self.name)

    def get_result(self, series, item=None, cache=None):
        """Get result."""
        search_result = SearchResult(provider=self, series=series,
                                     item=item, cache=cache)

        return search_result

    def image_name(self):
        """Return provider image name."""
        return self.get_id() + '.png'

    def is_active(self):
        """Check if provider is active."""
        return False

    def is_enabled(self):
        """Check if provider is enabled."""
        return bool(self.enabled)

    @staticmethod
    def make_id(name):
        """Make ID of the provider."""
        if not name:
            return ''

        return re.sub(r'[^\w\d_]', '_', str(name).strip().lower())

    def seed_ratio(self):
        """Return ratio."""
        return ''

    def _check_auth(self):
        """Check if we are autenticated."""
        return True

    def login(self):
        """Login to provider."""
        return True

    def search(self, search_strings, age=0, ep_obj=None, **kwargs):
        """Search the provider."""
        return []

    @staticmethod
    def parse_pubdate(pubdate, human_time=False, timezone=None, **kwargs):
        """
        Parse publishing date into a datetime object.

        :param pubdate: date and time string
        :param human_time: string uses human slang ("4 hours ago")
        :param timezone: use a different timezone ("US/Eastern")

        :keyword dayfirst: Interpret the first value as the day
        :keyword yearfirst: Interpret the first value as the year

        :returns: a datetime object or None
        """
        now_alias = ('right now', 'just now', 'now')

        df = kwargs.pop('dayfirst', False)
        yf = kwargs.pop('yearfirst', False)
        fromtimestamp = kwargs.pop('fromtimestamp', False)

        # This can happen from time to time
        if pubdate is None:
            log.debug('Skipping invalid publishing date.')
            return

        try:
            if human_time:
                if pubdate.lower() in now_alias:
                    seconds = 0
                else:
                    match = re.search(r'(?P<time>[\d.]+\W*)(?P<granularity>\w+)', pubdate)
                    matched_time = match.group('time')
                    matched_granularity = match.group('granularity')

                    # The parse method does not support decimals used with the month,
                    # months, year or years granularities.
                    if matched_granularity and matched_granularity in ('month', 'months', 'year', 'years'):
                        matched_time = int(round(float(matched_time.strip())))

                    seconds = parse('{0} {1}'.format(matched_time, matched_granularity))
                    if seconds is None:
                        log.warning('Failed parsing human time: {0} {1}', matched_time, matched_granularity)
                        raise ValueError('Failed parsing human time: {0} {1}'.format(matched_time, matched_granularity))

                return datetime.now(tz.tzlocal()) - timedelta(seconds=seconds)

            if fromtimestamp:
                dt = datetime.fromtimestamp(int(pubdate), tz=tz.gettz('UTC'))
            else:
                day_offset = 0
                date_default = None
                if 'yesterday at' in pubdate.lower() or 'today at' in pubdate.lower():
                    # Extract a time
                    time = re.search(r'(?P<time>[0-9:]+)', pubdate)
                    if time:
                        if 'yesterday' in pubdate:
                            day_offset = 1
                        date_default = datetime.now(tz=tz.gettz('UTC')).replace(
                            hour=0, minute=0, second=0, microsecond=0
                        )
                        pubdate = time.group('time').strip()

                dt = parser.parse(pubdate, dayfirst=df, yearfirst=yf, fuzzy=True, default=date_default) - timedelta(
                    days=day_offset
                )

            # Always make UTC aware if naive
            if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
                dt = dt.replace(tzinfo=tz.gettz('UTC'))
            if timezone:
                dt = dt.astimezone(tz.gettz(timezone))

            return dt
        except (AttributeError, TypeError, ValueError):
            log.exception('Failed parsing publishing date: {0}', pubdate)

    def _create_air_by_date_search_string(self, show_scene_name, episode, search_string, add_string=None):
        """Create a search string used for series that are indexed by air date."""
        episode_string = show_scene_name + self.search_separator
        episode_string += str(episode.airdate).replace('-', ' ')

        if add_string:
            episode_string += self.search_separator + add_string

        search_string['Episode'].append(episode_string.strip())

    def _create_sports_search_string(self, show_scene_name, episode, search_string, add_string=None):
        """Create a search string used for sport series."""
        episode_string = show_scene_name + self.search_separator

        episode_string += str(episode.airdate).replace('-', ' ')
        episode_string += ('|', ' ')[len(self.proper_strings) > 1]
        episode_string += episode.airdate.strftime('%b')

        if add_string:
            episode_string += self.search_separator + add_string

        search_string['Episode'].append(episode_string.strip())

    def _create_anime_search_string(self, show_scene_name, episode, search_string, add_string=None):
        """Create a search string used for as anime 'marked' shows."""
        episode_string = show_scene_name + self.search_separator

        # If the show name is a season scene exception, we want to use the episode number
        if episode.scene_season is not None and show_scene_name in [
            exception.title for exception in scene_exceptions.get_season_scene_exceptions(
                episode.series, episode.scene_season
            )
        ]:
            # This is apparently a season exception, let's use the episode instead of absolute
            ep = episode.scene_episode
        else:
            if episode.series.is_scene and episode.scene_absolute_number:
                ep = episode.scene_absolute_number
            else:
                ep = episode.absolute_number

        episode_string += '{episode:0>2}'.format(episode=ep)

        if add_string:
            episode_string += self.search_separator + add_string

        search_string['Episode'].append(episode_string.strip())

    def _create_default_search_string(self, show_scene_name, episode, search_string, add_string=None):
        """Create a default search string, used for standard type S01E01 tv series."""
        episode_string = show_scene_name + self.search_separator

        if episode.series.is_scene and episode.scene_episode:
            season_number = episode.scene_season
            episode_number = episode.scene_episode
        else:
            season_number = episode.season
            episode_number = episode.episode

        episode_string += config.naming_ep_type[2] % {
            'seasonnumber': season_number,
            'episodenumber': episode_number
        }

        if add_string:
            episode_string += self.search_separator + add_string

        search_string['Episode'].append(episode_string.strip())

    def _get_episode_search_strings(self, episode, add_string=''):
        """Get episode search strings."""
        if not episode:
            return []

        search_string = {
            'Episode': []
        }

        # If show.use_templates is enabled, where using those instead of creating them here.
        if episode.series.use_templates:
            for template in episode.series.search_templates.templates:

                # Only limit to episode search templates. And filter out disabled search templates.
                if template.season_search or not template.enabled:
                    continue

                # Make sure we only use a season search template when searched for that season.
                if episode.scene_season is not None and template.season != -1 and episode.scene_season != template.season:
                    continue

                search_string['Episode'].append(episode.formatted_search_string(template.template, title=template.title))
            return [search_string]

        all_possible_show_names = episode.series.get_all_possible_names()
        if episode.scene_season is not None:
            all_possible_show_names = all_possible_show_names.union(
                episode.series.get_all_possible_names(season=episode.scene_season)
            )

        for show_name in all_possible_show_names:

            if episode.series.air_by_date:
                self._create_air_by_date_search_string(show_name, episode, search_string, add_string=add_string)
            elif episode.series.sports:
                self._create_sports_search_string(show_name, episode, search_string, add_string=add_string)
            elif episode.series.anime:
                self._create_anime_search_string(show_name, episode, search_string, add_string=add_string)
            else:
                self._create_default_search_string(show_name, episode, search_string, add_string=add_string)

        return [search_string]

    def _get_tvdb_id(self):
        """Return the tvdb id if the shows indexer is tvdb. If not, try to use the externals to get it."""
        if not self.series:
            return None

        return self.series.indexerid if self.series.indexer == INDEXER_TVDBV2 else self.series.externals.get('tvdb_id')

    def _get_season_search_strings(self, episode):
        search_string = {
            'Season': []
        }

        # If show.use_templates is enabled, where using those instead of creating them here.
        if episode.series.use_templates:
            for template in episode.series.search_templates.templates:
                if not template.season_search or not template.enabled:
                    continue

                if episode.scene_season and template.season != -1 and episode.scene_season != template.season:
                    continue

                search_string['Season'].append(episode.formatted_search_string(template.template, title=template.title))
            return [search_string]

        for show_name in episode.series.get_all_possible_names(season=episode.scene_season):
            episode_string = show_name + self.search_separator

            if episode.series.air_by_date or episode.series.sports:
                search_string['Season'].append(episode_string + str(episode.airdate).split('-')[0])
            elif episode.series.anime:
                search_string['Season'].append(episode_string + 'Season')
            else:
                for season_template in self.season_templates:
                    templated_episode_string = episode_string + season_template.format(season=episode.scene_season)
                    search_string['Season'].append(templated_episode_string.strip())

        return [search_string]

    def _get_size(self, item):
        """Return default size."""
        return -1

    def _get_storage_dir(self):
        """Return storage dir."""
        return ''

    def _get_result_info(self, item):
        """Return default seeders and leechers."""
        return -1, -1

    def _get_pubdate(self, item):
        """Return publish date of the item.

        If provider doesnt have _get_pubdate function this will be used
        """
        return None

    def _get_title_and_url(self, item):
        """Return title and url from result."""
        if not item:
            return '', ''

        title = item.get('title', '')
        url = item.get('link', '')

        if title:
            title = title.replace(' ', '.')
        else:
            title = ''

        if url:
            url = url.replace('&amp;', '&').replace('%26tr%3D', '&tr=')
        else:
            url = ''

        return title, url

    @staticmethod
    def _get_identifier(item):
        """
        Return the identifier for the item.

        By default this is the url. Providers can overwrite this, when needed.
        """
        return item.url

    @property
    def recent_results(self):
        """Return recent RSS results from provier."""
        return recent_results.get(self.get_id(), [])

    @recent_results.setter
    def recent_results(self, items):
        """Set recent results from provider."""
        if not recent_results.get(self.get_id()):
            recent_results.update({self.get_id(): []})
        if items:
            add_to_list = []
            for item in items:
                if item not in recent_results[self.get_id()]:
                    add_to_list += [item]
            results = add_to_list + recent_results[self.get_id()]
            recent_results[self.get_id()] = results[:self.max_recent_items]

    def add_cookies_from_ui(self):
        """
        Add the cookies configured from UI to the providers requests session.

        :return: A dict with the the keys result as bool and message as string
        """
        # Added exception for rss torrent providers, as for them adding cookies initial should be optional.
        from medusa.providers.torrent.rss.rsstorrent import TorrentRssProvider
        if isinstance(self, TorrentRssProvider) and not self.cookies:
            return {'result': True,
                    'message': 'This is a TorrentRss provider without any cookies provided. '
                               'Cookies for this provider are considered optional.'}

        # This is the generic attribute used to manually add cookies for provider authentication
        if not self.enable_cookies:
            return {'result': False,
                    'message': 'Adding cookies is not supported for provider: {0}'.format(self.name)}

        if not self.cookies:
            return {'result': False,
                    'message': 'No Cookies added from ui for provider: {0}'.format(self.name)}

        cookie_validator = re.compile(r'([\w%]+=[\w%]+)')
        if not cookie_validator.findall(self.cookies):
            ui.notifications.message(
                'Failed to validate cookie for provider {provider}'.format(provider=self.name),
                'Cookie is not correctly formatted: {0}'.format(self.cookies))
            return {'result': False,
                    'message': 'Cookie is not correctly formatted: {0}'.format(self.cookies)}

        if self.required_cookies:
            if self.name == 'Beyond-HD':
                if not any('remember_web_' in x.rsplit('=', 1)[0] for x in self.cookies.split(';')):
                    return {
                        'result': False,
                        'message': "You haven't configured the required cookies. Please login at {provider_url}, "
                        'and make sure you have copied the following cookies: {required_cookies!r}'.format(
                            provider_url=self.name, required_cookies=self.required_cookies
                        )
                    }
            else:
                if not all(req_cookie in [x.rsplit('=', 1)[0] for x in self.cookies.split(';')]
                           for req_cookie in self.required_cookies):
                    return {
                        'result': False,
                        'message': "You haven't configured the required cookies. Please login at {provider_url}, "
                        'and make sure you have copied the following cookies: {required_cookies!r}'.format(
                            provider_url=self.name, required_cookies=self.required_cookies
                        )
                    }

        # cookie_validator got at least one cookie key/value pair, let's return success
        add_dict_to_cookiejar(self.session.cookies, dict(x.rsplit('=', 1) for x in self.cookies.split(';')))
        return {'result': True,
                'message': ''}

    def check_required_cookies(self):
        """
        Check if we have the required cookies in the requests sessions object.

        Meaning that we've already successfully authenticated once, and we don't need to go through this again.
        Note! This doesn't mean the cookies are correct!
        """
        if not hasattr(self, 'required_cookies'):
            # A reminder for the developer, implementing cookie based authentication.
            log.error(
                'You need to configure the required_cookies attribute, for the provider: {provider}',
                {'provider': self.name}
            )
            return False
        return all(dict_from_cookiejar(self.session.cookies).get(cookie) for cookie in self.required_cookies)

    def cookie_login(self, check_login_text, check_url=None):
        """
        Check the response for text that indicates a login prompt.

        In that case, the cookie authentication was not successful.
        :param check_login_text: A string that's visible when the authentication failed.
        :param check_url: The url to use to test the login with cookies. By default the providers home page is used.

        :return: False when authentication was not successful. True if successful.
        """
        check_url = check_url or self.url

        if self.check_required_cookies():
            # All required cookies have been found within the current session, we don't need to go through this again.
            return True

        if self.cookies:
            result = self.add_cookies_from_ui()
            if not result['result']:
                ui.notifications.message(result['message'])
                log.warning(result['message'])
                return False
        else:
            log.warning('Failed to login, you will need to add your cookies in the provider settings')
            ui.notifications.error('Failed to auth with {provider}'.format(provider=self.name),
                                   'You will need to add your cookies in the provider settings')
            return False

        response = self.session.get(check_url)
        if not response or any([not (response.text and response.status_code == 200),
                                check_login_text.lower() in response.text.lower()]):
            log.warning('Please configure the required cookies for this provider. Check your provider settings')
            ui.notifications.error('Wrong cookies for {provider}'.format(provider=self.name),
                                   'Check your provider settings')
            self.session.cookies.clear()
            return False
        else:
            return True

    def __str__(self):
        """Return provider name and provider type."""
        return '{provider_name} ({provider_type})'.format(provider_name=self.name, provider_type=self.provider_type)

    def __unicode__(self):
        """Return provider name and provider type."""
        return '{provider_name} ({provider_type})'.format(provider_name=self.name, provider_type=self.provider_type)

    def to_json(self):
        """Return a json representation for a provider."""
        from medusa.providers.torrent.torrent_provider import TorrentProvider
        # Generic options
        data = {
            'name': self.name,
            'id': self.get_id(),
            'imageName': self.image_name(),
            'config': {
                'enabled': self.enabled,
                'search': {
                    'backlog': {
                        'enabled': self.enable_backlog
                    },
                    'manual': {
                        'enabled': self.enable_manualsearch
                    },
                    'daily': {
                        'enabled': self.enable_daily,
                        'maxRecentItems': self.max_recent_items,
                        'stopAt': self.stop_at
                    },
                    'fallback': self.search_fallback,
                    'mode': self.search_mode,
                    'separator': self.search_separator,
                    'seasonTemplates': self.season_templates,
                    'delay': {
                        'enabled': self.enable_search_delay,
                        'duration': self.search_delay
                    }
                },
                'cookies': {
                    'enabled': self.enable_cookies,
                    'values': self.cookies
                },
                'url': self.custom_url or self.url if hasattr(self, 'custom_url') else self.url
            },
            'animeOnly': self.anime_only,
            'type': self.provider_type,
            'subType': self.provider_sub_type,
            'public': self.public,
            'btCacheUrls': self.bt_cache_urls if isinstance(self, TorrentProvider) else [],
            'properStrings': self.proper_strings,
            'headers': self.headers,
            'supportsAbsoluteNumbering': self.supports_absolute_numbering,
            'supportsBacklog': self.supports_backlog,
            'url': self.custom_url or self.url if hasattr(self, 'custom_url') else self.url,
            'urls': self.urls
        }

        # Custom options (torrent client specific)
        if hasattr(self, 'username'):
            data['config']['username'] = self.username

        if hasattr(self, 'password'):
            data['config']['password'] = self.password

        if hasattr(self, 'api_key'):
            data['config']['apikey'] = self.api_key

        if hasattr(self, 'custom_url'):
            data['config']['customUrl'] = self.custom_url

        if hasattr(self, 'minseed'):
            data['config']['minseed'] = self.minseed

        if hasattr(self, 'minleech'):
            data['config']['minleech'] = self.minleech

        if hasattr(self, 'ratio'):
            data['config']['ratio'] = self.ratio

        if hasattr(self, 'client_ratio'):
            data['config']['clientRatio'] = self.client_ratio

        if hasattr(self, 'passkey'):
            data['config']['passkey'] = self.passkey

        if hasattr(self, 'hash'):
            data['config']['hash'] = self.hash

        if hasattr(self, 'digest'):
            data['config']['digest'] = self.digest

        if hasattr(self, 'pin'):
            data['config']['pin'] = self.pin

        if hasattr(self, 'pid'):
            data['config']['pid'] = self.pid

        if hasattr(self, 'confirmed'):
            data['config']['confirmed'] = self.confirmed

        if hasattr(self, 'ranked'):
            data['config']['ranked'] = self.ranked

        if hasattr(self, 'sorting'):
            data['config']['sorting'] = self.sorting

        if hasattr(self, 'required_cookies'):
            data['config']['cookies']['required'] = self.required_cookies

        # Custom options (newznab specific)
        if hasattr(self, 'default'):
            data['default'] = self.default

        if hasattr(self, 'cat_ids'):
            data['config']['catIds'] = self.cat_ids

        if hasattr(self, 'params'):
            data['config']['params'] = self.params

        if hasattr(self, 'needs_auth'):
            data['needsAuth'] = self.needs_auth

        # Custom options (torrentrss)
        if hasattr(self, 'title_tag'):
            data['config']['titleTag'] = self.title_tag

        # Custom options (prowlarr):
        if hasattr(self, 'manager'):
            data['manager'] = self.manager

        if hasattr(self, 'id_manager'):
            data['idManager'] = self.id_manager

        return data
