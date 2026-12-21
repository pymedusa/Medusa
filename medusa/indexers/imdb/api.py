# coding=utf-8
"""Imdb indexer api module."""

from __future__ import unicode_literals

import locale
import logging
import re
from collections import OrderedDict, defaultdict
from datetime import datetime
from itertools import chain
from urllib.parse import urlsplit

from imdbpie import ImdbAPIError

from medusa import app, imdb
from medusa.indexers.base import (Actor, Actors, BaseIndexer)
from medusa.indexers.exceptions import (
    IndexerError, IndexerException, IndexerShowIncomplete, IndexerShowNotFound, IndexerUnavailable
)
from medusa.logger.adapters.style import BraceAdapter
from medusa.show.show import Show

from requests.exceptions import RequestException

from six import integer_types, string_types, text_type


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class ImdbIdentifier(object):
    """Imdb identifier class."""

    def __init__(self, imdb_id):
        """Initialize an identifier object. Can be used to get the full textual id e.a. 'tt3986523'.

        Or the series_id: 3986523
        """
        self._imdb_id = None
        self._series_id = None
        self.imdb_id = imdb_id

    def _clean(self, imdb_id):
        """Extract a complete identifier from text or unambiguous URL path segments."""
        imdb_id = imdb_id.strip()
        if not imdb_id or re.search(r'[\x00-\x1f\x7f-\x9f]|\s', imdb_id):
            return
        if re.fullmatch(r'[0-9]+', imdb_id):
            return 'tt' + imdb_id.zfill(7)

        try:
            parsed = urlsplit(imdb_id)
            if parsed.scheme and (parsed.scheme not in ('http', 'https') or not parsed.netloc):
                return
            if parsed.netloc:
                # Validate malformed hosts and ports before interpreting their paths.
                if not parsed.hostname:
                    return
                parsed.port
        except ValueError:
            return

        identifiers = {segment for segment in parsed.path.split('/') if re.fullmatch(r'tt[0-9]+', segment)}
        if len(identifiers) == 1:
            return identifiers.pop()

    @property
    def series_id(self):
        """Return series id."""
        return self._series_id

    @series_id.setter
    def series_id(self, value):
        """Set series id."""
        self._series_id = value

    @property
    def imdb_id(self):
        """Return imdb id."""
        return self._imdb_id

    @imdb_id.setter
    def imdb_id(self, value):
        """Set imdb id."""
        self._imdb_id = self.series_id = None
        try:
            if isinstance(value, string_types):
                imdb_id = self._clean(value)
            elif isinstance(value, integer_types) and not isinstance(value, bool) and value >= 0:
                imdb_id = 'tt' + text_type(value).zfill(7)
            else:
                return

            if imdb_id is not None:
                series_id = int(imdb_id[2:])
                self._imdb_id = imdb_id
                self.series_id = series_id
        except ValueError:
            # Python may reject excessively long integer/string conversions.
            return


class Imdb(BaseIndexer):
    """Create easy-to-use interface to name of season/episode name.

    >>> indexer_api = imdb()
    >>> indexer_api['Scrubs'][1][24]['episodename']
    u'My Last Day'
    """

    def __init__(self, *args, **kwargs):  # pylint: disable=too-many-locals,too-many-arguments
        """Imdb constructor."""
        super(Imdb, self).__init__(*args, **kwargs)

        self.indexer = 10

        self.imdb_api = imdb.Imdb(session=self.config['session'])

        # IMDb can match a localized title but only return its English display title.
        self.config['filter_by_title'] = False
        self.config['artwork_prefix'] = '{base_url}{image_size}{file_path}'

        # An api to indexer series/episode object mapping
        self.series_map = [
            ('id', 'imdb_id'),
            ('id', 'base.id'),
            ('seriesname', 'title'),
            ('seriesname', 'base.title'),
            ('overview', 'plot.outline.text'),
            ('firstaired', 'year'),
            ('poster', 'base.image.url'),
            ('show_url', 'base.id'),
            ('firstaired', 'base.seriesStartYear'),
            ('runtime', 'base.runningTimeInMinutes'),
            ('rating', 'ratings.rating'),
            ('votes', 'ratings.ratingCount'),
            ('nextepisode', 'base.nextEpisode'),
            ('lastaired', 'base.seriesEndYear'),
            # Could not find contentrating in api.
        ]

        self.episode_map = [
            ('id', 'id'),
            ('episodename', 'title'),
            ('filename', 'image.url'),
            ('firstaired', 'year'),
            ('absolute_number', 'absolute_number'),
        ]

    def _map_results(self, imdb_response, key_mappings=None, list_separator='|'):
        """
        Map results to a a key_mapping dict.

        :param imdb_response: imdb response obect, or a list of response objects.
        :type imdb_response: list(object)
        :param key_mappings: Dict of imdb attributes, that are mapped to normalized keys.
        :type key_mappings: list
        :param list_separator: A list separator used to transform lists to a character separator string.
        :type list_separator: string.
        """
        parsed_response = []

        if not isinstance(imdb_response, list):
            imdb_response = [imdb_response]

        for item in imdb_response:
            return_dict = {}
            try:
                title_type = item.get('type') or item.get('base', {}).get('titleType')
                if title_type in ('feature', 'video game', 'TV short', 'TV movie', None):
                    continue

                for key, config in self.series_map:
                    value = self.get_nested_value(item, config)
                    if value is None:
                        continue
                    if key == 'id' and value:
                        value = ImdbIdentifier(value.rstrip('/')).series_id
                        return_dict['imdb_id'] = value
                    if key == 'contentrating':
                        value = text_type(value)
                    if key == 'poster':
                        return_dict['poster_thumb'] = value.split('V1')[0] + 'V1_SY{0}_AL_.jpg'.format('640').split('/')[-1]
                    return_dict[key] = value

                # Add static value for airs time.
                return_dict['airs_time'] = '0:00AM'

                if return_dict.get('lastaired'):
                    return_dict['status'] = 'Ended'
                elif return_dict.get('nextepisode'):
                    return_dict['status'] = 'Continuing'

            except Exception as error:
                log.warning('Exception trying to parse attribute: {0}, with exception: {1!r}', item, error)

            parsed_response.append(return_dict)

        return parsed_response if len(parsed_response) != 1 else parsed_response[0]

    def _show_search(self, series):
        """Search IMDb for series suggestions."""
        try:
            return self.imdb_api.search_for_series(series)
        except LookupError as error:
            raise IndexerShowNotFound('Could not get any results searching for {series} using indexer Imdb. Cause: {cause!r}'.format(
                series=series, cause=error
            ))
        except (AttributeError, RequestException) as error:
            raise IndexerUnavailable('Could not get any results searching for {series} using indexer Imdb. Cause: {cause!r}'.format(
                series=series, cause=error
            ))

    def search(self, series):
        """Search imdb.com for the series name.

        :param series: the query for the series name
        :return: An ordered dict with the show searched for. In the format of OrderedDict{"series": [list of shows]}
        """
        # series = series.encode('utf-8')
        log.debug('Searching for show {0}', series)
        mapped_results = []
        try:
            if series.startswith('tt'):
                show_by_id = self._get_show_by_id(series)
                # The search by id result, is already mapped. We can just add it to the array with results.
                mapped_results.append(show_by_id['series'])
                return OrderedDict({'series': mapped_results})['series']
            results = self._show_search(series)
        except IndexerShowNotFound:
            results = None

        if not results:
            return

        mapped_results = self._map_results(results, self.series_map, '|')

        return OrderedDict({'series': mapped_results})['series']

    def _get_show_by_id(self, imdb_id, include_network=True):
        """Retrieve imdb show information by imdb id, or if no imdb id provided by passed external id.

        :param imdb_id: The shows imdb id
        :param include_network: Full imports defer this until the pilot ID is available.
        :return: An ordered dict with the show searched for.
        """
        log.debug('Getting all show data for {0}', imdb_id)
        title_id = ImdbIdentifier(imdb_id).imdb_id
        try:
            results = self.imdb_api.get_title(title_id)
        except LookupError as error:
            raise IndexerShowNotFound('Could not find show {imdb_id} using indexer Imdb. Cause: {cause!r}'.format(
                imdb_id=imdb_id, cause=error
            ))
        except (AttributeError, ImdbAPIError, RequestException) as error:
            raise IndexerUnavailable('Could not get IMDb title {0}'.format(title_id)) from error

        if not results:
            return

        mapped_results = self._map_results(results, self.series_map)

        if not mapped_results:
            return

        try:
            releases = self.imdb_api.get_title_releases(title_id)
        except LookupError:
            # IMDbPie raises LookupError for a known title without release dates.
            releases = {}
        except (AttributeError, ImdbAPIError, RequestException) as error:
            log.warning('Could not get IMDb release dates for {0}. {1}', title_id,
                        error if isinstance(error, ImdbAPIError) else type(error).__name__)
            releases = {}

        if releases.get('releases'):
            first_released = sorted([r['date'] for r in releases['releases']])[0]
            mapped_results['firstaired'] = first_released

        if include_network:
            mapped_results.update(self._original_network(title_id))

        return OrderedDict({'series': mapped_results})

    @staticmethod
    def _broadcast_credit(companies, country, premiere_year):
        """Return a single premiere TV credit or a concise reason for skipping the match."""
        originals = {}
        stations = {}
        excluded = set()
        for credit in companies.get('distribution', []):
            if not premiere_year or credit.get('startYear') != premiere_year or country not in (credit.get('regions') or []):
                continue
            labels = {label.strip().casefold() for label in credit.get('attributes', [])}
            if labels.intersection({'video', 'vod'}):
                excluded.add('video/VOD')
                continue
            if 'tv' not in labels:
                excluded.add('no TV label')
                continue
            attributes = ' '.join(labels)
            if re.search(r'\b(?:re-?runs?|re-?air(?:s|ed|ing)?|repeats?|syndicat(?:ion|ed)|re-release|footage|banned)\b', attributes):
                excluded.add('non-original broadcast')
                continue
            seasons = re.findall(r'\bseasons?\s+0*([0-9]+)\b', attributes)
            if seasons and '1' not in seasons:
                excluded.add('later season')
                continue

            company = credit.get('company', {})
            candidates = originals if labels.intersection({'original airing', 'original broadcast'}) else stations
            # Count unidentified companies too. Dropping one could make a tie look unique.
            candidates[company.get('id')] = company.get('name')

        candidates = originals or stations
        if not candidates:
            reason = 'excluded ' + ', '.join(sorted(excluded)) if excluded else 'has no credits in the premiere year and country'
            return None, reason
        if len(candidates) > 1:
            return None, 'has {0} competing TV companies'.format(len(candidates))
        company_id, name = next(iter(candidates.items()))
        if not name or not re.fullmatch(r'/company/co[0-9]+/', company_id or ''):
            return None, 'has a missing company name or invalid ID'
        # Syndicated shows can label a distributor as the original broadcaster.
        if re.search(r'\b(?:syndication|productions?|distribution|distributors?)\b', name, re.IGNORECASE):
            return None, 'company name indicates syndication, production or distribution'
        return (company_id, name, bool(originals)), None

    def _original_network(self, title_id, pilot_ids=()):
        """Prefer explicit series or pilot credits over IMDb's default for TV stations."""
        target = title_id
        try:
            # Use the cached title year. The first release date may be from another market.
            title = self.imdb_api.get_title_auxiliary(title_id) or {}
        except (AttributeError, ImdbAPIError, LookupError, RequestException, TypeError) as error:
            log.warning('IMDb original network lookup failed for {0}. {1}', target, type(error).__name__)
            return {}

        if title.get('title'):
            target = '{0} ({1})'.format(title['title'], title_id)
        origins = title.get('origins')
        if not origins or not title.get('year'):
            # GraphQL field failures already have a grouped warning.
            if not {'origins', 'year'}.intersection(self.imdb_api.failed_fields.get(title_id, ())):
                log.debug('IMDb network for {0} skipped (missing country of origin or premiere year)', target)
            return {}

        target += ' [{0}, {1}]'.format(origins[0], title['year'])
        pilot_id = next(iter(pilot_ids)) if len(pilot_ids) == 1 else None
        series_credit = None
        for credit_id in (title_id, pilot_id):
            if not credit_id or (series_credit and credit_id == title_id):
                reason = 'no unique S01E01 ID' if pilot_ids else 'S01E01 unavailable'
                break
            if credit_id != title_id:
                target += ' via episode {0}'.format(credit_id)
            try:
                companies = self.imdb_api.get_title_companies(credit_id)
            except (AttributeError, ImdbAPIError, LookupError, RequestException, TypeError) as error:
                log.warning('IMDb original network lookup failed for {0}. {1}', target,
                            error if isinstance(error, ImdbAPIError) else type(error).__name__)
                return {}

            credit, reason = self._broadcast_credit(companies, origins[0], title['year'])
            if not credit:
                reason = '{0} {1}'.format('series' if credit_id == title_id else 'pilot', reason)
                break
            company_id, name, explicit = credit
            if credit_id == title_id:
                if explicit:
                    log.debug('IMDb network for {0} matched {1} (explicit series credit)', target, name)
                    return {'network': name}
                series_credit = credit
            elif company_id == series_credit[0]:
                # IMDb assumes unmarked TV stations are original. Only fill a blank on agreement.
                if explicit:
                    log.debug('IMDb network for {0} matched {1} (explicit pilot credit)', target, name)
                    return {'network': name}
                log.debug('IMDb network for {0} inferred {1} (matching series and pilot TV credits)', target, series_credit[1])
                return {'network': series_credit[1], 'network_inferred': True}
            else:
                reason = 'series and pilot company IDs differ'
        log.debug('IMDb network for {0} skipped ({1})', target, reason)
        return {}

    def _episode_seasons(self, imdb_id):
        """Read the season list shared by the updater and episode importer."""
        try:
            results = self.imdb_api.get_title_episodes(imdb_id)
        except LookupError as error:
            raise IndexerShowIncomplete('IMDb has no episode listing for {0}'.format(imdb_id)) from error
        except (AttributeError, ImdbAPIError, RequestException) as error:
            raise IndexerUnavailable('Could not get IMDb episodes for {0}'.format(imdb_id)) from error

        if not isinstance(results, dict) or not isinstance(results.get('seasons'), list):
            raise IndexerUnavailable('IMDb returned invalid season data for {0}'.format(imdb_id))
        return results['seasons']

    def _get_episodes(self, imdb_id, detailed=True, aired_season=None, *args, **kwargs):  # pylint: disable=unused-argument
        """Get all the episodes for a show by imdb id.

        :param imdb_id: Series imdb id.
        :return: IMDb IDs listed as S01E01, before any season filter.
        """
        # Parse episode data
        log.debug('Getting all episodes of {0}', imdb_id)

        if aired_season:
            aired_season = [aired_season] if not isinstance(aired_season, list) else aired_season

        series_id = imdb_id
        imdb_id = ImdbIdentifier(imdb_id).imdb_id

        seasons = self._episode_seasons(imdb_id)
        # IMDb can omit numbering without reporting an error. Keep the IDs even
        # when a missing season cannot be matched to a season-only request.
        unnumbered = {
            ImdbIdentifier(ep.get('id')).series_id
            for season in seasons for ep in season['episodes']
            if ep.get('season') is None or ep.get('episode') is None
        }
        self._set_show_data(series_id, 'unnumbered_episode_ids', sorted(unnumbered - {None}))
        if not seasons:
            return set()

        absolute_number_counter = 1
        for season in seasons:
            selected = not aired_season or season.get('season') in aired_season

            for episode in season['episodes']:
                season_no, episode_no = episode.get('season'), episode.get('episode')

                if season_no is None or episode_no is None:
                    log.debug('{0}: Found incomplete episode with season: {1!r} and episode: {2!r})',
                              imdb_id, season_no, episode_no)
                    continue  # Skip to next episode

                if season_no > 0:
                    episode['absolute_number'] = absolute_number_counter
                    absolute_number_counter += 1

                # Count preceding seasons even when importing only the requested season.
                if not selected:
                    continue

                for k, config in self.episode_map:
                    v = self.get_nested_value(episode, config)
                    if v is not None:
                        if k == 'id':
                            v = ImdbIdentifier(v).series_id
                        if k == 'firstaired':
                            # `year` is only a rough estimate IMDb provides for
                            # unaired episodes, not a confirmed air date. Skip it
                            # here; _get_episodes_detailed() sets a precise date
                            # from `releaseDate` if/when IMDb actually has one.
                            continue

                        self._set_item(series_id, season_no, episode_no, k, v)

            if selected and detailed and season.get('season'):
                # Enrich episode for the current season.
                self._get_episodes_detailed(imdb_id, season['season'])

        # Try to calculate the airs day of week
        self._calc_airs_day_of_week(imdb_id)
        # An unnumbered episode could be the missing pilot. Never guess its ID.
        pilots = set()
        for season in seasons:
            if season.get('season') not in (None, 1):
                continue
            for ep in season['episodes']:
                if ep.get('season') == 1 and ep.get('episode') == 1:
                    pilots.add(ImdbIdentifier(ep.get('id')).imdb_id)
                elif ep.get('episode') in (None, 1):
                    pilots.add(None)
        return pilots

    def _calc_airs_day_of_week(self, imdb_id):
        series_id = ImdbIdentifier(imdb_id).series_id

        if self[series_id]:
            all_episodes = []

            for season in self[series_id]:
                all_episodes.extend([
                    self[series_id][season][ep]
                    for ep in self[series_id][season]
                    if self[series_id][season][ep].get('firstaired')
                ])

            # Get the last (max 10 airdates) and try to calculate an airday + time.
            last_airdates = sorted(all_episodes, key=lambda x: x['firstaired'], reverse=True)[:10]
            weekdays = {}
            for episode in last_airdates:
                if episode['firstaired']:
                    day = self._parse_date_with_local(datetime.strptime(episode['firstaired'], '%Y-%m-%d'), '%A', 'C', method='strftime')
                    weekdays[day] = 1 if day not in weekdays else weekdays[day] + 1

            airs_day_of_week = sorted(weekdays.keys(), key=lambda x: weekdays[x], reverse=True)[0] if weekdays else None
            self._set_show_data(series_id, 'airs_dayofweek', airs_day_of_week)

    @staticmethod
    def _parse_date_with_local(date, template, locale_format='C', method='strptime'):
        lc = locale.setlocale(locale.LC_TIME)
        locale.setlocale(locale.LC_ALL, locale_format)
        try:
            if method == 'strptime':
                return datetime.strptime(date, template)
            else:
                return date.strftime(template)
        except (AttributeError, ValueError):
            raise
        finally:
            locale.setlocale(locale.LC_TIME, lc)

    def _get_episodes_detailed(self, imdb_id, season):
        """Enrich the episodes with additional information for a specific season.

        :param imdb_id: imdb id including the `tt`.
        :param season: season passed as integer.
        """
        try:
            # IMDbPie already paginates the entire season. Do not slice it to the default 500.
            results = self.imdb_api.get_title_episodes_detailed(imdb_id=ImdbIdentifier(imdb_id).imdb_id, season=season, limit=None)
        except (AttributeError, ImdbAPIError, LookupError, RequestException) as error:
            raise IndexerShowIncomplete('Could not get IMDb episodes for {0} season {1}'.format(imdb_id, season)) from error

        if not results.get('episodes'):
            return

        series_id = ImdbIdentifier(imdb_id).series_id
        listed = self.shows.get(series_id, {}).get(season, {})
        for episode in results['episodes']:
            number = episode.get('episode')
            if number not in listed or episode.get('season') != season:
                continue
            # Numbering can change between the listing and detail queries.
            episode_id = ImdbIdentifier(episode.get('id')).series_id
            if not episode_id or episode_id != listed[number].get('id'):
                continue

            # Either response can omit an optional field. Only fill gaps for the same episode.
            for key, field in (('title', 'episodename'), ('image.url', 'filename')):
                value = self.get_nested_value(episode, key)
                if value is not None and listed[number].get(field) is None:
                    self._set_item(series_id, season, number, field, value)

            # IMDbPie can return just YYYY or YYYY-MM for unaired episodes.
            release = episode.get('releaseDate')
            if release:
                try:
                    first_aired = datetime.strptime(release, '%Y-%m-%d').date()
                except ValueError:
                    pass
                else:
                    self._set_item(series_id, season, number, 'firstaired', first_aired.isoformat())

            for key, field in (('rating', 'rating'), ('ratingCount', 'votes'), ('plot', 'overview')):
                if episode.get(key) is not None:
                    self._set_item(series_id, season, number, field, episode[key])

    def _parse_images(self, imdb_id, language='en'):
        """Parse Show and Season posters.

        Any key starting with an underscore has been processed (not the raw
        data from the XML)

        This interface will be improved in future versions.
        Available sources: amazon, custom, getty, paidcustomer, presskit, userupload.
        Available types: behind_the_scenes, event, poster, product, production_art, publicity, still_frame
        """
        log.debug('Getting show banners for {0}', imdb_id)

        try:
            images = self.imdb_api.get_title_images(ImdbIdentifier(imdb_id).imdb_id)
        except LookupError as error:
            raise IndexerShowNotFound('Could not find show {imdb_id} using indexer Imdb. Cause: {cause!r}'.format(
                imdb_id=imdb_id, cause=error
            ))
        except (AttributeError, ImdbAPIError, RequestException) as error:
            raise IndexerUnavailable('Could not get images for show {imdb_id} using indexer Imdb. Cause: {cause!r}'.format(
                imdb_id=imdb_id, cause=error
            ))

        image_mapping = {'poster': 'poster', 'production_art': 'fanart'}  # Removed 'still_frame': 'fanart',
        thumb_height = 640

        _images = {}
        try:
            for image in images.get('images', []):
                image_type = image_mapping.get(image.get('type'))
                if image_type not in ('poster', 'fanart') or not all(image.get(key) for key in ('id', 'width', 'height')):
                    continue
                image_type_thumb = image_type + '_thumb'
                if image_type not in _images:
                    _images[image_type] = {}
                    _images[image_type + '_thumb'] = {}

                # Store the images for each resolution available
                # Always provide a resolution or 'original'.
                resolution = '{0}x{1}'.format(image['width'], image['height'])
                thumb_width = int((float(image['width']) / image['height']) * thumb_height)
                resolution_thumb = '{0}x{1}'.format(thumb_width, thumb_height)

                if resolution not in _images[image_type]:
                    _images[image_type][resolution] = {}
                    _images[image_type_thumb][resolution_thumb] = {}

                bid = image['id'].split('/')[-1]

                if image_type in ['season', 'seasonwide']:
                    if int(image.sub_key) not in _images[image_type][resolution]:
                        _images[image_type][resolution][int(image.sub_key)] = {}
                    if bid not in _images[image_type][resolution][int(image.sub_key)]:
                        _images[image_type][resolution][int(image.sub_key)][bid] = {}
                    base_path = _images[image_type_thumb][resolution][int(image.sub_key)][bid]
                else:
                    if bid not in _images[image_type][resolution]:
                        _images[image_type][resolution][bid] = {}
                        _images[image_type_thumb][resolution_thumb][bid] = {}
                    base_path = _images[image_type][resolution][bid]
                    base_path_thumb = _images[image_type_thumb][resolution_thumb][bid]

                base_path['bannertype'] = image_type
                base_path['bannertype2'] = resolution
                base_path['_bannerpath'] = image.get('url')
                base_path['bannerpath'] = image.get('url').split('/')[-1]
                base_path['languages'] = image.get('languages')
                base_path['source'] = image.get('source')
                base_path['id'] = bid

                base_path_thumb['bannertype'] = image_type_thumb
                base_path_thumb['bannertype2'] = resolution_thumb
                base_path_thumb['_bannerpath'] = image['url'].split('V1')[0] + 'V1_SY{0}_AL_.jpg'.format(thumb_height)
                base_path_thumb['bannerpath'] = image['url'].split('V1')[0] + 'V1_SY{0}_AL_.jpg'.format(thumb_height).split('/')[-1]
                base_path_thumb['id'] = bid

        except Exception as error:
            log.warning('Could not parse Poster for show id: {0}, with exception: {1!r}', imdb_id, error)
            return

        def _get_poster_thumb(thumbs):
            for bid in thumbs.values():
                for image in bid.values():
                    return image.get('bannerpath')

        if _images.get('poster_thumb'):
            self._set_show_data(imdb_id, 'poster_thumb', _get_poster_thumb(_images.get('poster_thumb')))

        self._save_images(imdb_id, _images, language=language)
        self._set_show_data(imdb_id, '_banners', _images)

    def _save_images(self, series_id, images, language='en'):
        """
        Save the highest rated images for the show.

        :param series_id: The series ID
        :param images: A nested mapping of image info
            images[type][res][id] = image_info_mapping
                type: image type such as `banner`, `poster`, etc
                res: resolution such as `1024x768`, `original`, etc
                id: the image id
        """
        def by_aspect_ratio(image):
            w, h = image['bannertype2'].split('x')
            return int(w) / int(h)

        # Parse Posters and Banners (by aspect ratio)
        if images.get('poster'):
            # Flatten image_type[res][id].values() into list of values
            merged_images = chain.from_iterable(
                resolution.values()
                for resolution in images['poster'].values()
            )

            # Sort by aspect ratio
            sort_images = sorted(
                merged_images,
                key=by_aspect_ratio
            )

            # Filter out the posters with an aspect ratio between 0.6 and 0.8
            posters = [
                image for image in sort_images if by_aspect_ratio(image) > 0.6 and by_aspect_ratio(image) < 0.8
                and image.get('languages')
                and image['languages'] == [language]
            ]
            banners = [image for image in sort_images if by_aspect_ratio(image) > 3]

            if len(posters):
                highest_rated = posters[0]
                img_url = highest_rated['_bannerpath']
                log.debug(
                    u'Selecting poster with the lowest aspect ratio (resolution={resolution})\n'
                    'aspect ratio of {aspect_ratio} ', {
                        'resolution': highest_rated['bannertype2'],
                        'aspect_ratio': by_aspect_ratio(highest_rated)
                    }
                )
                self._set_show_data(series_id, 'poster', img_url)

            if len(banners):
                highest_rated = banners[-1]
                img_url = highest_rated['_bannerpath']
                log.debug(
                    u'Selecting poster with the lowest aspect ratio (resolution={resolution})\n'
                    'aspect ratio of {aspect_ratio} ', {
                        'resolution': highest_rated['bannertype2'],
                        'aspect_ratio': by_aspect_ratio(highest_rated)
                    }
                )
                self._set_show_data(series_id, 'banner', img_url)

        if images.get('fanart'):
            # Flatten image_type[res][id].values() into list of values
            merged_images = chain.from_iterable(
                resolution.values()
                for resolution in images['fanart'].values()
            )

            # Sort by resolution
            sort_images = sorted(
                merged_images,
                key=by_aspect_ratio,
                reverse=True,
            )

            if len(sort_images):
                highest_rated = sort_images[0]
                img_url = highest_rated['_bannerpath']
                log.debug(
                    u'Selecting poster with the lowest aspect ratio (resolution={resolution})\n'
                    'aspect ratio of {aspect_ratio} ', {
                        'resolution': highest_rated['bannertype2'],
                        'aspect_ratio': by_aspect_ratio(highest_rated)
                    }
                )
                self._set_show_data(series_id, 'fanart', img_url)

    def _parse_actors(self, imdb_id):
        """Get and parse actors using the get_title_credits route.

        Actors are retrieved using t['show name]['_actors'].

        Any key starting with an underscore has been processed (not the raw
        data from the indexer)
        """
        log.debug('Getting actors for {0}', imdb_id)

        try:
            actors = self.imdb_api.get_title_credits(ImdbIdentifier(imdb_id).imdb_id)
        except LookupError as error:
            raise IndexerShowNotFound('Could not find show {imdb_id} using indexer Imdb. Cause: {cause!r}'.format(
                imdb_id=imdb_id, cause=error
            ))
        except (AttributeError, ImdbAPIError, RequestException) as error:
            raise IndexerUnavailable('Could not get actors for show {imdb_id} using indexer Imdb. Cause: {cause!r}'.format(
                imdb_id=imdb_id, cause=error
            ))

        if not actors.get('credits') or not actors['credits'].get('cast'):
            return

        cur_actors = Actors()
        for cur_actor in actors['credits']['cast']:
            if not cur_actor.get('name'):
                continue
            save_actor = Actor()
            save_actor['id'] = cur_actor['id'].split('/')[-2]
            save_actor['image'] = cur_actor.get('image', {}).get('url', None)
            save_actor['name'] = cur_actor['name']
            save_actor['role'] = cur_actor['characters'][0] if cur_actor.get('characters') else ''
            save_actor['sortorder'] = len(cur_actors)
            cur_actors.append(save_actor)
            if len(cur_actors) == 25:
                break
        self._set_show_data(imdb_id, '_actors', cur_actors)

    def _get_show_data(self, imdb_id, language='en'):
        """Only keep a completed import in the indexer's show cache."""
        try:
            return self._load_show_data(imdb_id, language)
        except IndexerException:
            self.shows.discard(imdb_id)
            raise

    def _load_show_data(self, imdb_id, language):  # pylint: disable=too-many-branches,too-many-statements,too-many-locals
        """Get show data by imdb id.

        Take a series ID, gets the epInfo URL and parses the imdb json response into the shows dict in a format:
        shows[series_id][season_number][episode_number]
        """
        # Parse show information
        log.debug('Getting all series data for {0}', imdb_id)

        # Parse show information
        series_info = self._get_show_by_id(imdb_id, include_network=False)

        if not series_info:
            log.debug('Series result returned zero')
            raise IndexerError('Series result returned zero')

        # save all retrieved show information to Show object.
        for k, v in series_info['series'].items():
            if v is not None:
                self._set_show_data(imdb_id, k, v)

        # Get external ids.
        # As the external id's are not part of the shows default response, we need to make an additional call for it.
        # Im checking for the external value. to make sure only externals with a value get in.
        self._set_show_data(imdb_id, 'externals', {external_id: text_type(getattr(self.shows[imdb_id], external_id, None))
                                                   for external_id in ['tvdb_id', 'imdb_id', 'tvrage_id']
                                                   if getattr(self.shows[imdb_id], external_id, None)})

        # Check the pilot only if the episode listing already gave us its ID.
        pilot_ids = set()
        if self.config['episodes_enabled']:
            pilot_ids = self._get_episodes(imdb_id, aired_season=self.config['limit_seasons'])

        network = self._original_network(ImdbIdentifier(imdb_id).imdb_id, pilot_ids)
        for key, value in network.items():
            self._set_show_data(imdb_id, key, value)

        # Parse banners
        if self.config['banners_enabled']:
            self._parse_images(imdb_id, language=language)

        # Parse actors
        if self.config['actors_enabled']:
            self._parse_actors(imdb_id)

        return True

    @staticmethod
    def _calc_update_interval(date_season_last, season_finished=True):

        minimum_interval = 2 * 24 * 3600  # 2 days

        # Season net yet finished, let's use the minimum update interval of 2 days.
        if not season_finished:
            return minimum_interval

        # season is finished, or show has ended. So let's calculate using the delta divided by 50.
        interval = int((datetime.combine(date_season_last, datetime.min.time()) - datetime.utcfromtimestamp(0)).total_seconds() / 50)

        return max(minimum_interval, interval)

    def get_last_updated_seasons(self, show_list=None, cache=None, *args, **kwargs):
        """Check for new episode numbers and seasons due for a periodic refresh."""
        show_season_updates = {}
        for series_id in show_list:
            seasons = self._episode_seasons(ImdbIdentifier(series_id).imdb_id)
            series = Show.find_by_id(app.showList, self.indexer, series_id)
            local = defaultdict(dict)
            for episode in series.get_all_episodes():
                if episode.episode:
                    local[episode.season][episode.episode] = episode.airdate

            season_numbers = {season.get('season') for season in seasons}
            updates = set()
            for season in seasons:
                number = season.get('season')
                if not number:
                    continue

                # Unnumbered entries cannot be imported, and duplicates share one episode record.
                remote = {ep['episode'] for ep in season['episodes'] if ep.get('season') == number and ep.get('episode')}
                if not remote:
                    continue
                known = local[number]
                latest = max(filter(None, known.values()), default=datetime.min.date())
                finished = number + 1 in season_numbers and remote == known.keys()
                interval = self._calc_update_interval(latest, season_finished=finished)
                if cache.season_update_due(self.indexer, series_id, number, known.keys(), remote, interval):
                    updates.add(number)

            show_season_updates[series_id] = sorted(updates)
        return show_season_updates
