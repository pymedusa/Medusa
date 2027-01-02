# coding=utf-8
"""IMDbPie shim."""

from __future__ import unicode_literals

import os.path

from imdbpie import imdbpie

from medusa import app


class Imdb(imdbpie.Imdb):
    """Subclass imdbpie.Imdb to override the cache folder location."""

    def __init__(self, *args, **kwargs):
        super(Imdb, self).__init__(*args, **kwargs)
        self._cachedir = os.path.join(app.CACHE_DIR or self._cachedir, 'diskcache')

    def search_for_series(self, title):
        """Limit IMDb title suggestions to series and miniseries."""
        return [result for result in self.search_for_title(title) if result['type'] in ('TV series', 'TV mini-series')]

    def iter_title_names(self, imdb_id):
        """Yield IMDb titles, fetching the full alias list only if needed."""
        info = self.get_title_auxiliary(imdb_id)
        for key in ('title', 'originalTitle'):
            if info.get(key):
                yield info[key]

        sample = info.get('alternateTitlesSample') or ()
        yield from sample
        if len(sample) < (info.get('alternateTitlesCount') or 0):
            versions = self.get_title_versions(imdb_id)
            for alias in versions.get('alternateTitles') or ():
                if alias.get('title'):
                    yield alias['title']
