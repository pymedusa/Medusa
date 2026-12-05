"""Authenticated movie library API, independent of episode endpoints."""

import json
import os
import re
from contextlib import contextmanager
from dataclasses import asdict
from functools import wraps
from threading import RLock

from medusa import app, db, logger
from medusa.common import Quality
from medusa.helpers.utils import to_camel_case
from medusa.movies.metadata import MovieMetadataClient, MovieMetadataError, MovieNotFound, MovieRateLimited
from medusa.movies.models import QualityProfile
from medusa.movies.repository import MovieIdentityConflict, MovieRepository
from medusa.movies.service import MovieLibrary
from medusa.server.api.v2.base import BaseRequestHandler

from tornado.web import HTTPError


_client = None
_client_token = None
_client_lock = RLock()


@contextmanager
def metadata_client():
    """Share bounded caching and cooldown, replacing the client when credentials change."""
    global _client, _client_token
    with _client_lock:
        if not app.MOVIE_TMDB_TOKEN:
            raise HTTPError(503, 'Configure a TMDB API Read Access Token in Movies before searching or refreshing')
        if _client is None or _client_token != app.MOVIE_TMDB_TOKEN:
            if _client is not None:
                _client.close()
            _client = MovieMetadataClient(app.MOVIE_TMDB_TOKEN)
            _client_token = app.MOVIE_TMDB_TOKEN
        yield _client


def movie_errors(method):
    """Map expected domain errors to stable API responses without exposing credentials."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except MovieRateLimited as error:
            return self.api_response(429, error=str(error), headers={'Retry-After': str(error.retry_after)})
        except MovieNotFound as error:
            return self._not_found(str(error))
        except MovieMetadataError as error:
            return self.api_response(502, error=str(error))
        except (MovieIdentityConflict, db.StaleRecordError) as error:
            return self._conflict(str(error))
        except KeyError:
            return self._not_found('Movie not found')
        except ValueError as error:
            return self._bad_request(str(error))
    return wrapped


def metadata_payload(metadata):
    """Serialize metadata and allow poster references only on TMDB's image host."""
    data = asdict(metadata)
    path = metadata.poster_path
    data['poster_url'] = 'https://image.tmdb.org/t/p/w185' + path if isinstance(path, str) and re.fullmatch(r'/[A-Za-z0-9_-]+\.(jpg|png)', path) else None
    return data


def api_payload(value):
    """Use the existing API's camelCase JSON field convention."""
    if isinstance(value, dict):
        return {to_camel_case(key): api_payload(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [api_payload(item) for item in value]
    return value


def movie_payload(repository, movie):
    """Report observed file/download state without claiming automation exists."""
    data = asdict(movie)
    data['metadata'] = metadata_payload(movie.metadata)
    movie_file = repository.get_file(movie.id)
    downloads = repository.downloads(movie.id)
    data['file'] = asdict(movie_file) if movie_file else None
    data['state'] = 'downloaded' if movie_file else 'missing'
    data['downloads'] = [asdict(download) for download in downloads]
    return data


def settings_payload(data):
    """Validate complete preferences before network or database work."""
    if set(data) != {'monitored', 'libraryRoot', 'quality'}:
        raise ValueError('Provide monitored, libraryRoot, and quality settings')
    if type(data['monitored']) is not bool:
        raise ValueError('monitored must be a boolean')
    root = data['libraryRoot']
    if not isinstance(root, str) or not os.path.isabs(root) or not os.path.isdir(root):
        raise ValueError('Choose an existing absolute movie library folder on the server')
    quality = data['quality']
    if (not isinstance(quality, dict) or set(quality) != {'allowed', 'cutoff'}
            or not isinstance(quality['allowed'], list) or not quality['allowed']):
        raise ValueError('Choose at least one allowed quality and an optional cutoff')
    if any(item in (Quality.NA, Quality.UNKNOWN) for item in quality['allowed']):
        raise ValueError('Choose known movie qualities')
    return dict(monitored=data['monitored'], library_root=os.path.normpath(root), quality=QualityProfile(**quality))


class MovieHandler(BaseRequestHandler):
    """Movie CRUD and synchronous metadata operations under existing API authentication."""

    name = 'movies'
    identifier = ('identifier', r'[A-Za-z0-9-]+')
    allowed_methods = ('GET', 'POST', 'PATCH', 'DELETE')

    def _body(self):
        try:
            value = json.loads(self.request.body)
        except (ValueError, UnicodeDecodeError):
            raise ValueError('Request body must be a JSON object') from None
        if not isinstance(value, dict):
            raise ValueError('Request body must be a JSON object')
        return value

    @movie_errors
    def get(self, identifier=None):
        """List a page, read details, search metadata, or inspect configuration."""
        if identifier == 'config':
            return self._ok({'configured': bool(app.MOVIE_TMDB_TOKEN), 'roots': app.ROOT_DIRS[1:] if app.ROOT_DIRS else [],
                             'qualities': [{'id': key, 'name': value} for key, value in Quality.qualityStrings.items()
                                           if key not in (Quality.NA, Quality.UNKNOWN)]})
        if identifier == 'search':
            title = self.get_argument('title', '')
            year = self.get_argument('year', '')
            year = int(year) if year else None
            with metadata_client() as client:
                results = client.search(title, year, self._get_page())
            return self._ok(api_payload([metadata_payload(item) for item in results]))
        repository = MovieRepository()
        if identifier:
            return self._ok(api_payload(movie_payload(repository, repository.get(identifier))))
        page = self._get_page()
        limit = int(self.get_argument('limit', '24'))
        if not 1 <= limit <= 100:
            raise ValueError('Movie page limit must be between 1 and 100')
        movies, total = repository.page(limit, (page - 1) * limit)
        return self._ok(api_payload({'results': [movie_payload(repository, movie) for movie in movies], 'total': total, 'page': page, 'limit': limit}))

    @movie_errors
    def post(self, identifier=None):
        """Add a selected movie or explicitly refresh an existing movie's metadata."""
        data = self._body()
        repository = MovieRepository()
        if identifier:
            if data != {'action': 'refresh'}:
                return self._bad_request('Only metadata refresh is available for movies')
            repository.get(identifier)
            with metadata_client() as client:
                movie = MovieLibrary(repository, client).refresh(identifier)
            return self._ok(api_payload(movie_payload(repository, movie)))
        if set(data) != {'tmdbId', 'settings'}:
            return self._bad_request('Provide a selected tmdbId and settings')
        if not isinstance(data['settings'], dict):
            return self._bad_request('settings must be an object')
        settings = settings_payload(data['settings'])
        with metadata_client() as client:
            movie = MovieLibrary(repository, client).add(tmdb_id=data['tmdbId'], reject_duplicate=True, **settings)
        return self._created(api_payload(movie_payload(repository, movie)), identifier=movie.id)

    @movie_errors
    def patch(self, identifier=None):
        """Save movie preferences or a write-only metadata credential."""
        global _client, _client_token
        data = self._body()
        if identifier == 'config':
            if set(data) != {'accessToken'} or not isinstance(data['accessToken'], str):
                return self._bad_request('Provide an accessToken string; an empty string clears it')
            token = data['accessToken']
            if token:
                candidate = MovieMetadataClient(token)
                candidate.close()
            with _client_lock:
                previous = app.MOVIE_TMDB_TOKEN
                app.MOVIE_TMDB_TOKEN = token
                try:
                    app.instance.save_config()
                except Exception:
                    app.MOVIE_TMDB_TOKEN = previous
                    raise HTTPError(500, 'Could not save movie metadata configuration') from None
                if _client is not None:
                    _client.close()
                _client = _client_token = None
                logger.censored_items['General', 'movie_tmdb_token'] = token
                logger.rebuild_censored_list()
            return self._ok({'configured': bool(token)})
        if not identifier:
            return self._bad_request('Select a movie to edit')
        repository = MovieRepository()
        movie = repository.update_settings(identifier, **settings_payload(data))
        return self._ok(api_payload(movie_payload(repository, movie)))

    @movie_errors
    def delete(self, identifier=None):
        """Remove the library entry only; refuse unsupported file deletion explicitly."""
        if not identifier or identifier in ('config', 'search'):
            return self._bad_request('Select a movie to remove')
        if self.request.body or set(self.request.arguments) - {'api_key'}:
            return self._bad_request('Movie removal keeps files; file deletion options are not supported')
        MovieRepository().remove(identifier)
        return self._no_content()

    def log_exception(self, typ, value, tb):
        """Never log request bodies containing a movie metadata credential."""
        if self.request.path.rstrip('/').endswith('/movies/config'):
            return
        super().log_exception(typ, value, tb)
