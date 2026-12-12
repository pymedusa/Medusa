# coding=utf-8

"""Base class for indexer api's."""

from __future__ import division, unicode_literals

import getpass
import logging
import os
import tempfile
import time
import warnings
from operator import itemgetter

from medusa import statistics as stats
from medusa.helpers.utils import gen_values_by_key
from medusa.indexers.exceptions import (
    IndexerAttributeNotFound,
    IndexerEpisodeNotFound,
    IndexerSeasonNotFound,
    IndexerSeasonUpdatesNotSupported,
    IndexerShowNotFound,
    IndexerShowUpdatesNotSupported,
)
from medusa.indexers.ui import BaseUI, ConsoleUI
from medusa.logger.adapters.style import BraceAdapter
from medusa.session.core import IndexerSession
from medusa.statistics import weights

from six import integer_types, itervalues, string_types, text_type, viewitems


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

# A date-based feed can include an already processed change. An empty season
# list can still mean the series metadata needs updating.
NO_SERIES_CHANGES = object()


class BaseIndexer(object):
    """Base class for indexer api's."""

    def __init__(self,
                 interactive=False,
                 select_first=False,
                 debug=False,
                 cache=True,
                 episodes=True,
                 banners=False,
                 actors=False,
                 custom_ui=None,
                 language=None,
                 search_all_languages=False,
                 apikey=None,
                 force_connect=False,
                 use_zip=False,
                 dvdorder=False,
                 proxy=None,
                 session=None,
                 image_type=None):  # pylint: disable=too-many-locals,too-many-arguments
        """Pass these arguments on as args from the subclass."""
        self.shows = ShowContainer()  # Holds all Show classes
        self.corrections = {}  # Holds show-name to show_id mapping
        self.name = None

        self.config = {
            'debug_enabled': debug,
            'custom_ui': custom_ui,
            'interactive': interactive,
            'select_first': select_first,
            'search_all_languages': search_all_languages,
            'use_zip': use_zip,
            'dvdorder': dvdorder,
            'proxy': proxy
        }

        if cache is True:
            self.config['cache_enabled'] = True
            self.config['cache_location'] = self._get_temp_dir()
        elif cache is False:
            self.config['cache_enabled'] = False
        elif isinstance(cache, string_types):
            self.config['cache_enabled'] = True
            self.config['cache_location'] = cache
        else:
            raise ValueError('Invalid value for Cache {0!r} (type was {1})'.format(cache, type(cache)))

        self.config['session'] = session if session else IndexerSession(cache_control={'cache_etags': False})

        self.config['episodes_enabled'] = episodes
        self.config['banners_enabled'] = banners
        self.config['image_type'] = image_type
        self.config['actors_enabled'] = actors
        self.config['limit_seasons'] = []

        if self.config['debug_enabled']:
            warnings.warn('The debug argument to tvdbv2_api.__init__ will be removed in the next version. '
                          'To enable debug messages, use the following code before importing: '
                          'import logging; logging.basicConfig(level=logging.DEBUG)')
            logging.basicConfig(level=logging.DEBUG)

        # List of language from http://thetvdbv2.com/api/0629B785CE550C8D/languages.xml
        # Hard-coded here as it is realtively static, and saves another HTTP request, as
        # recommended on http://thetvdbv2.com/wiki/index.php/API:languages.xml
        self.config['valid_languages'] = [
            'da', 'fi', 'nl', 'de', 'it', 'es', 'fr', 'pl', 'hu', 'el', 'tr',
            'ru', 'he', 'ja', 'pt', 'zh', 'cs', 'sl', 'hr', 'ko', 'en', 'sv', 'no'
        ]

        # thetvdb.com should be based around numeric language codes,
        # but to link to a series like http://thetvdb.com/?tab=series&id=79349&lid=16
        # requires the language ID, thus this mapping is required (mainly
        # for usage in the indexer ui - the api will use the language abbreviations)
        self.config['langabbv_to_id'] = {'el': 20, 'en': 7, 'zh': 27,
                                         'it': 15, 'cs': 28, 'es': 16, 'ru': 22, 'nl': 13, 'pt': 26, 'no': 9,
                                         'tr': 21, 'pl': 18, 'fr': 17, 'hr': 31, 'de': 14, 'da': 10, 'fi': 11,
                                         'hu': 19, 'ja': 25, 'he': 24, 'ko': 32, 'sv': 8, 'sl': 30}

        if language is None:
            self.config['language'] = 'en'
        else:
            if language not in self.config['valid_languages']:
                raise ValueError('Invalid language {0}, options are: {1}'.format(
                    language, self.config['valid_languages']
                ))
            else:
                self.config['language'] = language

    def get_nested_value(self, value, config):
        """
        Get a nested value from a dictionary using a dot separated string.

        For example the config 'plot.summaries[0].text' will return the value for dict['plot']['summaries'][0].
        :param value: Dictionary you want to get a value from.
        :param config: Dot separated string.
        :return: The value matching the config.
        """
        # Remove a level
        split_config = config.split('.')
        check_key = split_config[0]

        if check_key.endswith(']'):
            list_index = int(check_key.split('[')[-1].rstrip(']'))
            check_key = check_key.split('[')[0]
            check_value = value.get(check_key)
            if check_value and list_index < len(check_value):
                check_value = check_value[list_index]
        else:
            check_value = value.get(check_key)
        next_keys = '.'.join(split_config[1:])

        if check_value is None:
            return None

        if isinstance(check_value, dict) and next_keys:
            return self.get_nested_value(check_value, next_keys)
        else:
            try:
                # Some object have a __dict__ attr. Let's try that.
                # It shouldn't match basic types like strings, integers or floats.
                parse_dict = check_value.__dict__
            except AttributeError:
                return check_value
            else:
                return self.get_nested_value(parse_dict, next_keys)

    @staticmethod
    def _get_temp_dir():  # pylint: disable=no-self-use
        """Return the [system temp dir]/tvdb_api-u501 (or tvdb_api-myuser)."""
        if hasattr(os, 'getuid'):
            uid = 'u{0}'.format(os.getuid())  # pylint: disable=no-member
        else:
            # For Windows
            try:
                uid = getpass.getuser()
            except ImportError:
                return os.path.join(tempfile.gettempdir(), 'tvdbv2_api')

        return os.path.join(tempfile.gettempdir(), 'tvdbv2_api-{0}'.format(uid))

    def _get_show_data(self, sid, language):
        """Return dummy _get_show_data method."""
        return None

    def _get_series(self, series):
        """Search indexer for the series name.

        If a custom_ui UI is configured, it uses this to select the correct
        series. If not, and interactive == True, ConsoleUI is used, if not
        BaseUI is used to select the first result.

        :param series: the query for the series name
        :return: A list of series mapped to a UI (for example: a BaseUi or custom_ui).
        """
        all_series = self.search(series)
        if not all_series:
            log.debug('Series result returned zero')
            raise IndexerShowNotFound(
                'Show search for {series} returned zero results (cannot find show on Indexer)'.format(series=series)
            )

        if not isinstance(all_series, list):
            all_series = [all_series]

        if self.config['custom_ui'] is not None:
            log.debug('Using custom UI: {0!r}', self.config['custom_ui'])
            custom_ui = self.config['custom_ui']
            ui = custom_ui(config=self.config)
        else:
            if not self.config['interactive']:
                log.debug('Auto-selecting first search result using BaseUI')
                ui = BaseUI(config=self.config)
            else:
                log.debug('Interactively selecting show using ConsoleUI')
                ui = ConsoleUI(config=self.config)  # pylint: disable=redefined-variable-type

        return ui.select_series(all_series)

    @staticmethod
    def _normalize_imdb_id(imdb_id):
        """Return a comparable numeric IMDb ID, if the provided value is valid."""
        if imdb_id is None or imdb_id == '':
            return

        normalized_id = text_type(imdb_id).strip('/').split('/')[-1].casefold()
        if normalized_id.startswith('tt'):
            normalized_id = normalized_id[2:]
        if normalized_id.isdigit():
            return int(normalized_id)

    @staticmethod
    def _normalize_title(title):
        """Normalize a title for conservative exact matching."""
        return ' '.join(text_type(title or '').split()).casefold()

    @classmethod
    def _search_result_titles(cls, result):
        """Return normalized titles and aliases from an indexer search result."""
        titles = set()
        for key in ('seriesname', 'name', 'title', 'aliasnames', 'aliases'):
            value = result.get(key)
            if isinstance(value, dict):
                values = value.values()
            elif isinstance(value, (list, tuple, set)):
                values = value
            else:
                values = text_type(value or '').split('|')

            titles.update(cls._normalize_title(title) for title in values if title)
        return titles

    @classmethod
    def _search_result_imdb_ids(cls, result):
        """Return normalized IMDb IDs from an indexer search result."""
        imdb_ids = {
            cls._normalize_imdb_id(result.get('imdb_id')),
        }
        for key in ('externals', 'external_ids'):
            externals = result.get(key) or {}
            if isinstance(externals, dict):
                imdb_ids.update({
                    cls._normalize_imdb_id(externals.get('imdb_id')),
                    cls._normalize_imdb_id(externals.get('imdb')),
                })
        imdb_ids.discard(None)
        return imdb_ids

    @classmethod
    def _resolve_series_id_from_results(cls, results, show, imdb_id=None, year=None):
        """Return a unique strongly matching series ID from normalized search results."""
        if not results:
            return
        if not isinstance(results, list):
            results = [results]

        expected_imdb_id = cls._normalize_imdb_id(imdb_id)
        normalized_title = cls._normalize_title(show)
        imdb_matches = set()
        title_year_matches = set()

        try:
            expected_year = int(year) if year else None
        except (TypeError, ValueError):
            expected_year = None

        for result in results:
            if not isinstance(result, dict):
                continue
            try:
                series_id = int(result.get('id'))
            except (TypeError, ValueError):
                continue

            result_imdb_ids = cls._search_result_imdb_ids(result)
            if expected_imdb_id in result_imdb_ids:
                imdb_matches.add(series_id)

            if not expected_year:
                continue
            if expected_imdb_id and result_imdb_ids and expected_imdb_id not in result_imdb_ids:
                continue

            result_year = result.get('firstaired') or result.get('year')
            try:
                result_year = int(text_type(result_year).split('-', 1)[0])
            except (TypeError, ValueError):
                continue

            if result_year == expected_year and normalized_title in cls._search_result_titles(result):
                title_year_matches.add(series_id)

        if len(imdb_matches) == 1:
            return imdb_matches.pop()
        if imdb_matches:
            return
        if len(title_year_matches) == 1:
            return title_year_matches.pop()

    def resolve_series_id(self, show, imdb_id=None, year=None):
        """Search once and resolve a stale ID only when the identity match is unique."""
        resolved_id = self._resolve_series_id_from_results(
            self.search(show), show, imdb_id=imdb_id, year=year
        )
        if resolved_id:
            return resolved_id

        log.debug(
            '{indexer} search did not return a unique identity match for {show}',
            {'indexer': self.name, 'show': show}
        )

    def _set_show_data(self, sid, key, value):
        """Set self.shows[sid] to a new Show instance, or sets the data."""
        if sid not in self.shows:
            self.shows[sid] = Show()
        self.shows[sid].data[key] = value

    def __repr__(self):
        """Indexer representation, returning representation of all shows indexed."""
        return str(self.shows)

    def _set_item(self, sid, seas, ep, attrib, value):  # pylint: disable=too-many-arguments
        """Create a new episode, creating Show(), Season() and Episode()s as required.

        Called by _get_show_data to populate show.
        Since the nice-to-use tvdb[1][24]['name] interface
        makes it impossible to do tvdb[1][24]['name] = "name"
        and still be capable of checking if an episode exists
        so we can raise tvdb_shownotfound, we have a slightly
        less pretty method of setting items.. but since the API
        is supposed to be read-only, this is the best way to
        do it!
        The problem is that calling tvdb[1][24]['episodename'] = "name"
        calls __getitem__ on tvdb[1], there is no way to check if
        tvdb.__dict__ should have a key "1" before we auto-create it
        """
        if sid not in self.shows:
            self.shows[sid] = Show()
        if seas not in self.shows[sid]:
            self.shows[sid][seas] = Season(show=self.shows[sid])
        if ep not in self.shows[sid][seas]:
            self.shows[sid][seas][ep] = Episode(season=self.shows[sid][seas])
        self.shows[sid][seas][ep][attrib] = value

    def _save_images_by_type(self, image_type, series_id, images):
        """
        Save the highest rated images for a show by image type.

        :param image_type: Image type being processed (e.g. `fanart`)
        :param series: ID of series being processed
        :param images: Images to be processed
        """
        def pop_stats(it, key):
            """Get the population statistics for a key."""
            values = list(gen_values_by_key(it, key))
            num_values = len(values)
            total = sum(values)
            mean = total / num_values
            std_dev = stats.population_standard_deviation(values)
            return mean, std_dev, values

        def result(item, threshold, mean):
            """Calculate a score given a threshold and population mean."""
            if not threshold:
                threshold = 1  # Prevent division by zero
            value = item['rating']
            weight = item['ratingcount']
            res_index = item['res_index']
            score_rated = weights.bayesian(weight, value, threshold, mean)
            weight_score = .5
            weight_res = .5
            score_weighted = weight_score * score_rated + weight_res * res_index
            item['score_rated'] = score_rated
            item['score_weighted'] = score_weighted
            return score_weighted, value, weight, item

        def format_result(item):
            """Format result row for logging output."""
            row = '{score:>10.3f} {rating:>10.3f} {votes:>6} {res:>15}\t{url}'
            return row.format(
                score=item[0],
                rating=item[1],
                votes=item[2],
                res=item[3]['resolution'],
                url=item[3]['_bannerpath'],
            )

        # Header for display of format results
        column_header = '{:>10} {:>10} {:>6} {:>15}\t{}'.format(
            'Score', 'Rating', 'Votes', 'Resolution', 'URL'
        )

        available_res = sorted(list(images), key=lambda x: int(x.split('x')[0]) * int(x.split('x')[1]))

        # add resolution information to each image and flatten dict
        merged_images = []
        for resolution in images:
            images_by_resolution = images[resolution]
            for image in itervalues(images_by_resolution):
                image['resolution'] = resolution
                image['res_index'] = available_res.index(resolution) + 1
            # add all current resolution images to the merged list
            merged_images.extend(list(itervalues(images_by_resolution)))
            log.debug(
                u'Found {x} {image}s at {res} ({res_index}) resolution for series {id}', {
                    'x': len(images_by_resolution),
                    'image': image_type,
                    'res': image['resolution'],
                    'res_index': image['res_index'],
                    'id': series_id,
                }
            )

        # Get population statistics
        num_items = len(merged_images)
        log.debug(
            u'Found {x} total {image}s for series {id}', {
                'x': num_items,
                'image': image_type,
                'id': series_id,
            }
        )

        # Get population rating statistics
        rating_mean, rating_dev, ratings = pop_stats(merged_images, 'rating')

        # Get population rating statistics
        vote_mean, vote_dev, votes = pop_stats(merged_images, 'ratingcount')

        # Set vote threshold to one standard deviation above the mean
        # This would be the 84th percentile in a normal distribution
        vote_threshold = vote_mean + vote_dev
        log.debug(u'{image} threshold set to {x} votes',
                  {'image': image_type.capitalize(), 'x': vote_threshold})

        # create a list of results
        rated_images = (
            result(image, vote_threshold, rating_mean)
            for image in merged_images
        )
        # sort results by score
        sorted_results = sorted(rated_images, key=itemgetter(0), reverse=True)
        log.debug(
            u'Weighted {image} results for series {id}:'
            u'\n{header}'
            u'\n{items}', {
                'image': image_type,
                'id': series_id,
                'header': column_header,
                'items': '\n'.join(
                    format_result(item)
                    for item in sorted_results
                )
            }
        )
        # filter only highest rated results
        best_result = sorted_results[0]
        best_results = [
            item for item in sorted_results
            if item[0] >= best_result[0]
        ]
        if len(best_results) > 1:
            log.debug(
                u'Multiple {image}s at highest weighted score for series {id}:'
                u'\n{header}'
                u'\n{results}', {
                    'image': image_type,
                    'id': series_id,
                    'header': column_header,
                    'results': '\n'.join(
                        format_result(item)
                        for item in best_results
                    )
                }
            )
        img_score, img_rating, img_votes, img = best_result
        img_url = img['_bannerpath']
        img_res = img['resolution']
        img_bay_score = img['score_rated']
        log.info(
            u'Selected {image} for series {id}'
            u' (score={x}, score_bay={b}, rating={y}, votes={z}, res={r}): {url}', {
                'image': image_type,
                'id': series_id,
                'x': img_score,
                'b': img_bay_score,
                'y': img_rating,
                'z': img_votes,
                'r': img_res,
                'url': img_url,
            }
        )
        log.debug(u'Full info for best {image} for series {id}: {info}',
                  {'image': image_type, 'id': series_id, 'info': img})

        self._set_show_data(series_id, image_type, img_url)

    def _save_images(self, series_id, images):
        """
        Save the highest rated images for the show.

        :param series_id: The series ID
        :param images: A nested mapping of image info
            images[type][res][id] = image_info_mapping
                type: image type such as `banner`, `poster`, etc
                res: resolution such as `1024x768`, `original`, etc
                id: the image id
        """
        image_types = 'banner', 'fanart', 'poster'

        # Iterate through desired image types
        for img_type in image_types:
            try:
                images_by_type = images[img_type]
            except KeyError:
                log.debug(
                    u'No {image}s found for {series}', {
                        'image': img_type,
                        'series': series_id,
                    }
                )
                continue

            self._save_images_by_type(img_type, series_id, images_by_type)

    def __getitem__(self, key):
        """Handle indexer['seriesname'] calls. The dict index should be the show id."""
        if isinstance(key, (integer_types, int)):
            # Item is integer, treat as show id
            if key not in self.shows:
                self._get_show_data(key, self.config['language'])
            return self.shows[key]

        key = str(key).lower()
        self.config['searchterm'] = key
        selected_series = self._get_series(key)
        if isinstance(selected_series, dict):
            selected_series = [selected_series]

        for show in selected_series:
            for k, v in viewitems(show):
                self._set_show_data(show['id'], k, v)
        return selected_series

    def get_last_updated_series(self, *args, **kwargs):
        """Retrieve a list with updated shows."""
        raise IndexerShowUpdatesNotSupported('Method get_last_updated_series not implemented by this indexer')

    def get_last_updated_seasons(self, *args, **kwargs):
        """Retrieve a list with updated show seasons."""
        raise IndexerSeasonUpdatesNotSupported('Method get_last_updated_series not implemented by this indexer')


class ShowContainer(dict):
    """Simple dict that holds a series of Show instances."""

    def __init__(self):
        """Init for ShowContainer."""
        dict.__init__(self)
        self._stack = []
        self._lastgc = time.time()

    def __setitem__(self, key, value):
        """Set ShowContainer attribut."""
        self._stack.append(key)

        # keep only the 100th latest results
        if time.time() - self._lastgc > 20:
            for o in self._stack[:-100]:
                del self[o]

            self._stack = self._stack[-100:]

            self._lastgc = time.time()

        super(ShowContainer, self).__setitem__(key, value)


class Show(dict):
    """Hold a dict of seasons, and show data."""

    def __init__(self):
        """Init method of show dict."""
        dict.__init__(self)
        self.data = {}

    def __repr__(self):
        """Represent a Show object."""
        return '<Show {0} (containing {1} seasons)>'.format(
            self.data.get(u'seriesname', 'instance'),
            len(self)
        )

    def __getattr__(self, key):
        """Return Episode or Show-data."""
        if key in self:
            # Key is an episode, return it
            return self[key]

        if key in self.data:
            # Non-numeric request is for show-data
            return self.data[key]

        raise AttributeError

    def __getitem__(self, key):
        """Return Episode or Show-data."""
        if key in self:
            # Key is an episode, return it
            return dict.__getitem__(self, key)

        if key in self.data:
            # Non-numeric request is for show-data
            return dict.__getitem__(self.data, key)

        # Data wasn't found, raise appropriate error
        if isinstance(key, integer_types) or key.isdigit():
            # Episode number x was not found
            raise IndexerSeasonNotFound('Could not find season {0!r}'.format(key))
        else:
            # If it's not numeric, it must be an attribute name, which
            # doesn't exist, so attribute error.
            raise IndexerAttributeNotFound('Cannot find attribute {0!r}'.format(key))

    def __bool__(self):
        """Magic method for returning self.data as a boolean."""
        return bool(self.data)

    __nonzero__ = __bool__

    def aired_on(self, date):
        """Search and return a list of episodes with the airdates."""
        ret = self.search(str(date), 'firstaired')
        if len(ret) == 0:
            raise IndexerEpisodeNotFound('Could not find any episodes that aired on {0}'.format(date))
        return ret

    def search(self, term=None, key=None):
        """Search all episodes in show.

        Can search all data, or a specific key (for
        example, episodename).
        Always returns an array (can be empty). First index contains the first
        match, and so on.

        Each array index is an Episode() instance, so doing
        search_results[0]['episodename'] will retrieve the episode name of the
        first match.
        """
        results = []
        for cur_season in itervalues(self):
            searchresult = cur_season.search(term=term, key=key)
            if len(searchresult) != 0:
                results.extend(searchresult)

        return results


class Season(dict):
    """Hold all Seasons instances for a show."""

    def __init__(self, show=None):  # pylint: disable=super-init-not-called
        """Show attribute points to the parent show."""
        self.show = show

    def __repr__(self):
        """Representation of a season object."""
        return '<Season instance (containing {0} episodes)>'.format(
            len(list(self))
        )

    def __getattr__(self, episode_number):
        """Get an attribute by passing it as episode number."""
        if episode_number in self:
            return self[episode_number]
        raise AttributeError

    def __getitem__(self, episode_number):
        """Get the episode dict by passing it as a dict key."""
        if episode_number not in self:
            raise IndexerEpisodeNotFound('Could not find episode {0!r}'.format(episode_number))
        else:
            return dict.__getitem__(self, episode_number)

    def search(self, term=None, key=None):
        """Search all episodes in season, returns a list of matching Episode instances.

        >>> indexer_api = Tvdb()
        >>> indexer_api['scrubs'][1].search('first day')
        [<Episode 01x01 - My First Day>]
        >>>

        See Show.search documentation for further information on search

        """
        results = []
        for ep in itervalues(self):
            searchresult = ep.search(term=term, key=key)
            if searchresult is not None:
                results.append(
                    searchresult
                )
        return results


class Episode(dict):
    """Hold all episodes instances of a show."""

    def __init__(self, season=None):
        """Initialize class with season attribute that points to the parent season."""
        self.season = season

    def __repr__(self):
        """Representation of an episode object."""
        seasno = int(self.get(u'seasonnumber', 0))
        epno = int(self.get(u'episodenumber', 0))
        epname = self.get(u'episodename')
        if epname:
            return '<Episode {0:0>2}x{1:0>2} - {2}>'.format(seasno, epno, epname)
        else:
            return '<Episode {0:0>2}x{1:0>2}>'.format(seasno, epno)

    def __getattr__(self, key):
        """Get an attribute."""
        if key in self:
            return self[key]
        raise AttributeError

    def __getitem__(self, key):
        """Get an attribute, by passing it as a key."""
        try:
            return dict.__getitem__(self, key)
        except KeyError:
            raise IndexerAttributeNotFound('Cannot find attribute {0!r}'.format(key))

    def search(self, term=None, key=None):
        """Search episode data for term, if it matches, return the Episode (self).

        The key parameter can be used to limit the search to a specific element,
        for example, episodename.

        This primarily for use use by Show.search and Season.search. See
        Show.search for further information on search

        Simple example:

        >>> e = Episode()
        >>> e['episodename'] = "An Example"
        >>> e.search("examp")
        <Episode 00x00 - An Example>
        >>>

        Limiting by key:

        >>> e.search("examp", key = "episodename")
        <Episode 00x00 - An Example>
        >>>
        """
        if term is None:
            raise TypeError('must supply string to search for (contents)')

        term = str(term).lower()
        for cur_key, cur_value in viewitems(self):
            cur_key, cur_value = str(cur_key).lower(), str(cur_value).lower()
            if key is not None and cur_key != key:
                # Do not search this key
                continue
            if cur_value.find(str(term).lower()) > -1:
                return self


class Actors(list):
    """Hold all Actor instances for a show."""

    pass


class Actor(dict):
    """Represent a single actor.

    Should contain:
    id,
    image,
    name,
    role,
    sortorder
    """

    def __repr__(self):
        """Representation of actor name."""
        return '<Actor {0!r}>'.format(self.get('name'))
