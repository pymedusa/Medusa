# coding=utf-8
"""IMDb recommended shows."""
from __future__ import unicode_literals

import logging
import re

from medusa.cache import recommended_series_cache
from medusa.imdb import Imdb, get_title_metadata
from medusa.indexers.api import indexerApi
from medusa.indexers.config import EXTERNAL_IMDB, INDEXER_TMDB
from medusa.indexers.imdb.api import ImdbIdentifier
from medusa.logger.adapters.style import BraceAdapter
from medusa.show.recommendations.recommended import (
    BasePopular,
    RecommendedShow,
    create_key_from_series,
)

from requests import RequestException

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class ImdbPopular(BasePopular):
    """Gets a list of most popular TV series from imdb."""

    TITLE = 'IMDB Popular'
    CACHE_SUBFOLDER = __name__.split('.')[-1] if '.' in __name__ else __name__

    def __init__(self):
        """Initialize class."""
        super(ImdbPopular, self).__init__()
        self.cache_subfolder = ImdbPopular.CACHE_SUBFOLDER
        self.imdb_api = Imdb(session=self.session, recommendations=True)
        self.recommender = ImdbPopular.TITLE
        self.source = EXTERNAL_IMDB

    @recommended_series_cache.cache_on_arguments(
        # Older cached recommendations have no record of which values were missing.
        namespace='imdb_graphql', function_key_generator=create_key_from_series,
        should_cache_fn=lambda show: show is not None and not show.failed_fields,
    )
    def _create_recommended_show(self, series):
        """Create the RecommendedShow object from the returned showobj."""
        # Cache the assembled recommendation once. Partial results must be retried on the next refresh.
        imdb_id = series['imdb_tt']
        client = Imdb(session=self.session, recommendations=True)
        try:
            details = get_title_metadata(client, imdb_id)
        except Exception as error:
            log.warning('Could not get IMDb recommendation details for {0} ({1}). {2}', series['name'], imdb_id, error)
            return
        if details is None:
            return
        series_id = ImdbIdentifier(imdb_id).series_id
        externals = {'imdb_id': series_id}

        # Get tmdb id using a call to tmdb api.
        t = indexerApi(INDEXER_TMDB).indexer(**indexerApi(INDEXER_TMDB).api_params.copy())
        mapped = t.get_id_by_external(**externals)
        # Keep the chart ID authoritative, including when an external mapping conflicts.
        if mapped.get('imdb_id') in (None, series_id):
            externals.update(mapped, imdb_id=series_id)

        rec_show = RecommendedShow(
            self,
            series_id,
            series.get('name'),
            **{
                'rating': details.get('rating', 0),
                'votes': details.get('votes', 0),
                'image_href': series.get('imdb_url'),
                'ids': externals,
                'subcat': 'popular',
                'genres': [genre.lower() for genre in details.get('genres', [])],
                'plot': details.get('plot')
            }
        )

        rec_show.failed_fields = client.failed_fields[imdb_id] | self.imdb_api.failed_fields[imdb_id]
        # Missing optional values also keep the saved data, without treating them as errors.
        rec_show.preserve_fields = {'rating', 'votes', 'genres', 'plot'} - details.keys()
        if series.get('image_url') and 'image_src' not in rec_show.failed_fields:
            if rec_show.cache_image(series['image_url']) is False:
                rec_show.image_src = None
                rec_show.failed_fields.add('image_src')
                log.warning('Could not download IMDb recommendation poster for {0} ({1})', series['name'], imdb_id)
        if rec_show.image_src is None:
            rec_show.preserve_fields.add('image_src')

        return rec_show

    def fetch_popular_shows(self):
        """Get popular show information from IMDB."""
        self.imdb_api.failed_fields.clear()
        imdb_result = self.imdb_api.get_popular_shows()
        result = []
        if not imdb_result.get('ranks'):
            if not self.imdb_api.failed_fields:
                log.warning('IMDb returned an empty recommendations chart')
            return result
        for imdb_show in imdb_result['ranks']:
            imdb_id = ImdbIdentifier(imdb_show.get('id')).imdb_id
            if not imdb_id or not imdb_show.get('title'):
                continue

            series = {
                'imdb_tt': imdb_id,
                'name': imdb_show['title'],
                'imdb_url': 'https://www.imdb.com/title/{0}/'.format(imdb_id),
            }
            image = (imdb_show.get('image') or {}).get('url')
            if image:
                series['image_url'] = image.split('._V1')[0] + '._V1_SY600_AL_.jpg' if '._V1' in image else image

            try:
                recommended_show = self._create_recommended_show(series)
                if recommended_show:
                    recommended_show.save_to_db()
                    result.append(recommended_show)
            except RequestException:
                log.warning(
                    u'Could not connect to indexers to check if you already have'
                    u' this show in your library: {show} ({imdb_id})',
                    {'show': series['name'], 'imdb_id': imdb_id}
                )

        return result

    @staticmethod
    def change_size(image_url, factor=3):
        """Change the size of the image we get from IMDB.

        :param: image_url: Image source URL
        :param: factor: Multiplier for the image size
        """
        match = re.search(r'(.+[X|Y])(\d+)(_CR\d+,\d+,)(\d+),(\d+)', image_url)

        if match:
            matches = list(match.groups())
            matches[1] = int(matches[1]) * factor
            matches[3] = int(matches[3]) * factor
            matches[4] = int(matches[4]) * factor

            return '{0}{1}{2}{3},{4}_AL_.jpg'.format(matches[0], matches[1], matches[2],
                                                     matches[3], matches[4])
        else:
            return image_url
