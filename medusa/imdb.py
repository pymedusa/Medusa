# coding=utf-8
"""IMDbPie shim."""

from __future__ import unicode_literals

import logging
import os.path
import re
from collections import defaultdict

from imdbpie import ImdbAPIError, imdbpie
from imdbpie.graphql import Fetcher

from medusa import app
from medusa.logger.adapters.style import BraceAdapter

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class Imdb(imdbpie.Imdb):
    """Adapt the bundled client's cache location and diagnostics for Medusa."""

    def __init__(self, *args, recommendations=False, **kwargs):
        super(Imdb, self).__init__(*args, **kwargs)
        self._recommendations = recommendations
        self.failed_fields = defaultdict(set)
        self._cachedir = os.path.join(app.CACHE_DIR or self._cachedir, 'diskcache')

    # Map failures to the stored values that must survive a partial refresh.
    _TITLE_FIELDS = {
        'titleText': ('title',), 'releaseYear': ('year',), 'runtime': ('runtimes',),
        'genres': ('genres',), 'plot': ('plot',), 'plots': ('plot',),
        'ratingsSummary': ('rating', 'votes'), 'ratingsSummary.aggregateRating': ('rating',),
        'ratingsSummary.voteCount': ('votes',), 'countriesOfOrigin': ('origins',),
    }

    def _report_partial_errors(self, query, variables, data, errors):
        """Group failed fields by show without logging response bodies or error messages."""
        match = re.search(r'\bquery\s+(\w+)', query)
        operation = match.group(1) if match else 'GraphQL'
        # Log only names from the local query. Skip array indices and connection wrappers.
        names = set(re.findall(r'\w+', query)) - {'title', 'node', 'edges', 'conn', 'chartTitles'}
        groups = defaultdict(set)
        incomplete = False
        for error in errors if isinstance(errors, list) else [{}]:
            path = error.get('path') if isinstance(error, dict) else None
            path = path if isinstance(path, list) else []
            identifier, target = self._error_target(data, variables.get('id'), path)
            field = '.'.join(key for key in path if isinstance(key, str) and key in names)
            groups[target].add(field or 'unknown field')
            if operation == 'TitleCore':
                key = field if field.startswith('ratingsSummary.') else field.split('.')[0]
                self.failed_fields[identifier].update(self._TITLE_FIELDS.get(key, ()))
                if key in ('countriesOfOrigin', 'releaseYear'):
                    # Neither a failed origin nor a failed premiere year can identify the network.
                    data['title'][key] = None
            elif operation == 'Chart':
                self.failed_fields[identifier].add('image_src' if field.startswith('primaryImage') else 'chart')
            elif operation == 'TitleCompanyCredits' and (not path or 'conn' in path):
                incomplete = True
            elif operation == 'TitleEpisodes' and (not path or 'episodes' in path):
                # The update queue deletes episodes absent from a successful listing.
                optional = {'titleText', 'ratingsSummary', 'plot', 'releaseDate', 'primaryImage', 'runtime'}
                if not any(key in optional for key in path if isinstance(key, str)):
                    incomplete = True

        for target, fields in groups.items():
            detail = ', '.join(sorted(fields))
            if incomplete and operation == 'TitleCompanyCredits':
                # The indexer reports the failure with the series and optional pilot ID.
                raise ImdbAPIError('incomplete company credits ({0})'.format(detail))
            log.warning('IMDb {0} returned partial data in {1}. Failed fields include {2}', target, operation, detail)
        if incomplete:
            raise ImdbAPIError('Incomplete IMDb episode listing')

    def _error_target(self, data, identifier, path):
        """Resolve a chart error's array index to the affected recommendation where possible."""
        title = data.get('title') or {}
        chart = data.get('chartTitles')
        if chart is not None:
            edges = chart.get('edges') or []
            if len(path) > 2 and path[:2] == ['chartTitles', 'edges'] and isinstance(path[2], int) and 0 <= path[2] < len(edges):
                title = (edges[path[2]] or {}).get('node') or {}
            if not title.get('id'):
                return None, 'recommendations chart'

        label = 'recommendation' if self._recommendations or chart is not None else 'show'
        identifier = title.get('id') or identifier
        name = (title.get('titleText') or {}).get('text')
        target = '{0} {1} ({2})'.format(label, name, identifier) if name else '{0} {1}'.format(label, identifier)
        return identifier, target

    def iter_title_names(self, imdb_id):
        """Yield IMDb titles, fetching the full alias list only if needed."""
        info = self.get_title_auxiliary(imdb_id)
        for key in ('title', 'originalTitle'):
            if info.get(key):
                yield info[key]

        sample = info.get('alternateTitlesSample') or ()
        yield from sample
        count = info.get('alternateTitlesCount')
        if count is None or len(sample) < count:
            # get_title_versions also requests alternate cuts, which cannot help match a title.
            title, aliases, _ = Fetcher(self).connection('title', imdb_id, 'akas', 'text')
            if title.get('id') == imdb_id:
                yield from (alias['text'] for alias in aliases if alias.get('text'))

    def search_for_series(self, title):
        """Limit IMDb title suggestions to series and miniseries."""
        return [result for result in self.search_for_title(title) if result['type'] in ('TV series', 'TV mini-series')]
