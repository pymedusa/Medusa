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
