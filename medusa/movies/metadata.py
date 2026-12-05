"""TMDB movie metadata with bounded caching and explicit network failures."""

import math
import re
import time
from collections import OrderedDict
from copy import deepcopy
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from threading import RLock

from medusa.movies.models import MovieMetadata, ReleaseDate, validate_imdb_id, validate_tmdb_id
from medusa.session.core import IndexerSession


class MovieMetadataError(Exception):
    """Movie metadata is unavailable or malformed; local library state is unchanged."""


class MovieNotFound(MovieMetadataError):
    """No movie matches the requested external identifier."""


class MovieRateLimited(MovieMetadataError):
    """TMDB asks the caller to defer subsequent network requests."""

    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__('Movie metadata rate limited; retry after {} seconds'.format(retry_after))


class MovieMetadataClient:
    """Movie-only client; authentication uses a TMDB API Read Access Token header."""

    base_url = 'https://api.themoviedb.org/3'

    def __init__(self, access_token, language='en-US', cache_seconds=300, clock=time.monotonic):
        # Reject malformed header values before requests can include their contents
        # in an InvalidHeader exception handled by the shared session logger.
        if not isinstance(access_token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', access_token):
            raise ValueError('A valid TMDB API Read Access Token is required for movie metadata')
        if not isinstance(language, str) or not language.strip():
            raise ValueError('Movie metadata language is required')
        if not isinstance(cache_seconds, (float, int)) or not math.isfinite(cache_seconds) or cache_seconds < 0:
            raise ValueError('Movie metadata cache duration must be finite and nonnegative')
        self.language = language
        self.cache_seconds = cache_seconds
        self.clock = clock
        self._session = IndexerSession()
        self._session.headers['Authorization'] = 'Bearer {}'.format(access_token)
        self._cache = OrderedDict()
        self._lock = RLock()
        self._retry_at = 0

    def close(self):
        """Release transport resources and cached responses."""
        with self._lock:
            self._cache.clear()
            self._session.close()

    @staticmethod
    def _retry_delay(value):
        try:
            delay = float(value)
            if math.isfinite(delay):
                return max(1, math.ceil(delay))
        except (TypeError, ValueError):
            pass
        try:
            instant = parsedate_to_datetime(value)
            if instant.tzinfo is not None:
                return max(1, math.ceil((instant - datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            pass
        return 60

    def _get(self, path, params=None, force=False):
        params = dict(params or {}, language=self.language)
        key = ('movies', path, tuple(sorted(params.items())))
        # Serialize requests and refreshes: an older in-flight response cannot
        # repopulate a cache entry after a force refresh on this client.
        with self._lock:
            cached = self._cache.get(key)
            if not force and cached and cached[0] > self.clock():
                self._cache.move_to_end(key)
                return deepcopy(cached[1])
            self._cache.pop(key, None)
            remaining = self._retry_at - self.clock()
            if remaining > 0:
                raise MovieRateLimited(math.ceil(remaining))
            response = self._session.get(self.base_url + path, params=params, timeout=30, allow_redirects=False)
            if response is None:
                raise MovieMetadataError('TMDB movie metadata request failed')
            if response.status_code == 429:
                delay = self._retry_delay(response.headers.get('Retry-After'))
                self._retry_at = self.clock() + delay
                raise MovieRateLimited(delay)
            if response.status_code == 404:
                raise MovieNotFound('TMDB movie not found')
            if response.status_code in (401, 403):
                raise MovieMetadataError('TMDB movie metadata authentication failed; check the API Read Access Token')
            if response.status_code != 200:
                raise MovieMetadataError('TMDB movie metadata returned HTTP {}'.format(response.status_code))
            try:
                payload = response.json()
            except ValueError:
                raise MovieMetadataError('TMDB movie metadata returned invalid JSON') from None
            if not isinstance(payload, dict):
                raise MovieMetadataError('TMDB movie metadata returned an invalid object')
            return payload

    def _remember(self, path, params, payload):
        key = ('movies', path, tuple(sorted(dict(params or {}, language=self.language).items())))
        if key in self._cache:
            return
        self._cache[key] = (self.clock() + self.cache_seconds, deepcopy(payload))
        self._cache.move_to_end(key)
        while len(self._cache) > 256:
            self._cache.popitem(last=False)

    @staticmethod
    def _parse(payload):
        """Parse movie details or search summaries, preserving unknown dates."""
        try:
            release_date = payload.get('release_date')
            year = date.fromisoformat(release_date).year if release_date else None
            aliases = tuple(item['title'] for item in payload.get('alternative_titles', {}).get('titles', []))
            releases = []
            for country in payload.get('release_dates', {}).get('results', []):
                for release in country['release_dates']:
                    if release.get('release_date'):
                        # TMDB timestamps represent release calendar dates. Keep the
                        # supplied date, without converting through the host timezone.
                        instant = datetime.fromisoformat(release['release_date'].replace('Z', '+00:00'))
                        releases.append(ReleaseDate(country['iso_3166_1'], release['type'], instant.date().isoformat()))
            return MovieMetadata(payload['id'], payload['title'], payload.get('imdb_id') or None, year,
                                 payload.get('original_title', ''), aliases, payload.get('overview') or '',
                                 payload.get('poster_path'), tuple(releases))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise MovieMetadataError('TMDB movie metadata has invalid fields') from None

    def search(self, title, year=None, page=1):
        """Return one page of candidates; title/year never selects a movie implicitly."""
        if not isinstance(title, str) or not title.strip():
            raise ValueError('Movie search title is required')
        if year is not None and (type(year) is not int or not 1 <= year <= 9999):
            raise ValueError('Movie search year must be a calendar year')
        if type(page) is not int or not 1 <= page <= 500:
            raise ValueError('Movie search page must be between 1 and 500')
        params = {'query': title.strip(), 'include_adult': 'false', 'page': page}
        if year is not None:
            params['year'] = year
        with self._lock:
            payload = self._get('/search/movie', params)
            if not isinstance(payload.get('results'), list):
                raise MovieMetadataError('TMDB movie search has invalid results')
            results = [self._parse(item) for item in payload['results']]
            self._remember('/search/movie', params, payload)
            return results

    def details(self, tmdb_id, force=False):
        """Fetch one selected movie, including aliases and regional release evidence."""
        validate_tmdb_id(tmdb_id)
        path = '/movie/{}'.format(tmdb_id)
        params = {'append_to_response': 'alternative_titles,release_dates'}
        with self._lock:
            payload = self._get(path, params, force)
            result = self._parse(payload)
            if result.tmdb_id != tmdb_id:
                raise MovieMetadataError('TMDB returned a different movie identity')
            self._remember(path, params, payload)
            return result

    def find_imdb(self, imdb_id):
        """Resolve only movie results, rejecting absent or ambiguous cross-references."""
        validate_imdb_id(imdb_id)
        path = '/find/{}'.format(imdb_id)
        params = {'external_source': 'imdb_id'}
        with self._lock:
            payload = self._get(path, params)
            candidates = payload.get('movie_results')
            if not isinstance(candidates, list):
                raise MovieMetadataError('TMDB IMDb lookup has invalid movie results')
            if not candidates:
                raise MovieNotFound('IMDb identifier has no TMDB movie match')
            if len(candidates) != 1:
                raise MovieMetadataError('IMDb identifier has multiple TMDB movie matches')
            candidate = self._parse(candidates[0])
            result = self.details(candidate.tmdb_id)
            if result.imdb_id != imdb_id:
                raise MovieMetadataError('TMDB movie details do not confirm the requested IMDb identifier')
            self._remember(path, params, payload)
            return result
