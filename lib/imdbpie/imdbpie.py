# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import copy
import re
import json
import time
from datetime import date
import tempfile
import logging
import unicodedata

import requests
from urllib.parse import urljoin, urlparse, quote

from .constants import (
    BASE_URI,
    GRAPHQL_CLIENT_NAME,
    GRAPHQL_URI,
    SEARCH_BASE_URI,
)
from .auth import Auth
from .exceptions import ImdbAPIError
from .graphql import Fetcher

logger = logging.getLogger(__name__)

# client method name -> api path
_SIMPLE_GET_ENDPOINTS = {
    'get_name_images': '/name/{imdb_id}/images',
    'get_name_videos': '/name/{imdb_id}/videos',
    'get_title_metacritic_reviews': '/title/{imdb_id}/metacritic',
    'get_title_user_reviews': '/title/{imdb_id}/userreviews',
    'get_title_videos': '/title/{imdb_id}/videos',
    'get_title_images': '/title/{imdb_id}/images',
    'get_title_companies': '/title/{imdb_id}/companies',
    'get_title_technical': '/title/{imdb_id}/technical',
    'get_title_trivia': '/title/{imdb_id}/trivia',
    'get_title_goofs': '/title/{imdb_id}/goofs',
    'get_title_soundtracks': '/title/{imdb_id}/soundtracks',
    'get_title_news': '/title/{imdb_id}/news',
    'get_title_plot': '/title/{imdb_id}/plot',
    'get_title_plot_synopsis': '/title/{imdb_id}/plotsynopsis',
    'get_title_plot_taglines': '/title/{imdb_id}/taglines',
    'get_title_versions': '/title/{imdb_id}/versions',
    'get_title_releases': '/title/{imdb_id}/releases',
    'get_title_quotes': '/title/{imdb_id}/quotes',
    'get_title_connections': '/title/{imdb_id}/connections',
    'get_title_genres': '/title/{imdb_id}/genres',
    'get_title_similarities': '/title/{imdb_id}/similarities',
    'get_title_awards': '/title/{imdb_id}/awards',
    'get_title_ratings': '/title/{imdb_id}/ratings',
    'get_title_credits': '/title/{imdb_id}/fullcredits',
    'get_title_keywords': '/title/{imdb_id}/keywords',
    'get_title_certificates': '/title/{imdb_id}/certificates',
    'get_title_business': '/title/{imdb_id}/business',
    'get_title_watch_options': '/title/{imdb_id}/watchoptions',
    'get_title_principals': '/title/{imdb_id}/principals',
    'get_title_filming_locations': '/title/{imdb_id}/filminglocations',
    'get_title_crazy_credits': '/title/{imdb_id}/crazycredits',
    'get_name': '/name/{imdb_id}/fulldetails',
    'get_name_filmography': '/name/{imdb_id}/filmography',
    'get_name_known_for': '/name/{imdb_id}/knownfor',
    'get_name_awards': '/name/{imdb_id}/awards',
    'get_name_bio': '/name/{imdb_id}/bio',
    'get_name_trivia': '/name/{imdb_id}/trivia',
    'get_name_quotes': '/name/{imdb_id}/quotes',
    'get_name_news': '/name/{imdb_id}/news',
}


class Imdb(Auth):
    CACHE_MAX_ENTRIES = 128

    def __init__(
        self,
        locale=None,
        exclude_episodes=False,
        session=None,
        cache_ttl=300,
    ):
        super().__init__()
        self.locale = locale or 'en_US'
        self.region = self.locale.split('_')[-1].upper()
        self.exclude_episodes = exclude_episodes
        self.session = session or requests.Session()
        self._cachedir = tempfile.gettempdir()
        self.cache_ttl = cache_ttl
        self._resource_cache = {}

    def __getattr__(self, name):
        if name in _SIMPLE_GET_ENDPOINTS:
            return self._simple_get_method(
                method=name, path=_SIMPLE_GET_ENDPOINTS[name]
            )
        else:
            msg = '{obj!r} object has no attribute {name!r}'.format(
                obj=self.__class__.__name__,
                name=name,
            )
            raise AttributeError(msg)

    def get_title(self, imdb_id):
        logger.info('called get_title %s', imdb_id)
        self.validate_imdb_id(imdb_id)
        # redirection check using API response
        self._redirection_title_check(imdb_id)
        try:
            resource = self._get_resource_cached(
                '/title/{0}/auxiliary'.format(imdb_id)
            )
        except LookupError:
            self._title_not_found()

        if (
            self.exclude_episodes is True
            and resource['base']['titleType'] == 'tvEpisode'
        ):
            raise LookupError(
                'Title not found. Title was an episode and '
                '"exclude_episodes" is set to true'
            )
        return resource

    def _fetch_title_auxiliary(self, imdb_id):
        path = '/template/imdb-ios-writable/title-auxiliary-v31.jstl/render'
        return self._get_cached(
            url=urljoin(BASE_URI, path),
            params={
                'inlineBannerAdWeblabOn': 'false',
                'minwidth': '320',
                'osVersion': '11.3.0',
                'region': self.region,
                'tconst': imdb_id,
                'today': date.today().strftime('%Y-%m-%d'),
            },
        )

    def get_title_auxiliary(self, imdb_id):
        logger.info('called get_title_auxiliary %s', imdb_id)
        self.validate_imdb_id(imdb_id)
        # redirection check using API response
        self._redirection_title_check(imdb_id)
        try:
            resource = self._fetch_title_auxiliary(imdb_id)
        except LookupError:
            self._title_not_found()

        if (
            self.exclude_episodes is True
            and resource['titleType'].lower() == 'tvepisode'
        ):
            raise LookupError(
                'Title not found. Title was an episode and '
                '"exclude_episodes" is set to true'
            )
        return resource

    def _simple_get_method(self, method, path):
        """Return client method generated from ``_SIMPLE_GET_ENDPOINTS``."""

        def get(imdb_id):
            logger.info('called %s %s', method, imdb_id)
            self.validate_imdb_id(imdb_id)
            self._redirection_title_check(imdb_id)
            return self._get_resource(path.format(imdb_id=imdb_id))

        return get

    def title_exists(self, imdb_id):
        self.validate_imdb_id(imdb_id)
        try:
            self._get_resource('/title/{0}/auxiliary'.format(imdb_id))
            return True
        except LookupError:
            return False

    def _suggest_search(self, query):
        if not any(char.isalnum() for char in query):
            return {'d': []}

        # Public JSON suggestions accept Unicode without API credentials.
        path = '/suggestion/x/{0}.json'.format(quote(query, safe=''))
        url = urljoin(SEARCH_BASE_URI, path)
        response = self.session.get(
            url, headers={'Accept-Language': self.locale}, timeout=30
        )
        response.raise_for_status()
        return response.json()

    def search_for_name(self, name):
        logger.info('called search_for_name %s', name)
        name = self._normalize_search_query(name)
        search_results = self._suggest_search(name)
        results = []
        for result in search_results.get('d', ()):
            if not result['id'].startswith('nm'):
                # ignore non-person results
                continue
            result_item = {
                'name': result['l'],
                'imdb_id': result['id'],
            }
            results.append(result_item)
        return results

    def search_for_title(self, title):
        logger.info('called search_for_title %s', title)
        title = self._normalize_search_query(title)
        search_results = self._suggest_search(title)
        results = []
        for result in search_results.get('d', ()):
            if not result['id'].startswith('tt'):
                # ignore non-title results
                continue
            result_item = {
                'title': result['l'],
                'year': str(result['y']) if result.get('y') else None,
                'imdb_id': result['id'],
                'type': result.get('q'),
            }
            results.append(result_item)
        return results

    def get_popular_titles(self):
        return self._get_resource('/chart/titlemeter')

    def get_popular_shows(self):
        return self._get_resource('/chart/tvmeter')

    def get_popular_movies(self):
        return self._get_resource('/chart/moviemeter')

    def get_title_episodes(self, imdb_id):
        logger.info('called get_title_episodes %s', imdb_id)
        self.validate_imdb_id(imdb_id)
        if self.exclude_episodes:
            raise ValueError('exclude_episodes is current set to true')
        return self._get_resource('/title/{0}/episodes'.format(imdb_id))

    def get_title_episodes_detailed(
        self, imdb_id, season, limit=500, region=None, offset=0
    ):
        """
        Request detailed information for a tv series, for a specific season.

        :param imdb_id: The imdb id including the TT prefix.
        :param limit: Limit the amound of episodes returned for a season.
        :param region: Two capital letter region code in ISO 3166-1 alpha-2.
        :param season: The season you want the detailed information for.
        :param offset: Offset episode results by this value.
        """
        logger.info('called get_title_episodes_detailed %s', imdb_id)
        self.validate_imdb_id(imdb_id)
        if season < 1:
            raise ValueError('season must be greater than zero')
        params = {
            'end': limit,
            'start': offset,
            'season': season - 1,  # api seasons are zero indexed
            'tconst': imdb_id,
        }
        if region:
            params.update({'region': region})

        return self._get(
            urljoin(
                BASE_URI,
                '/template/imdb-ios-writable/tv-episodes-v2.jstl/render',
            ),
            params=params,
        )

    def get_title_top_crew(self, imdb_id):
        """
        Request detailed information about title's top crew
        (ie: directors, writters, etc.).

        :param imdb_id: The imdb id including the TT prefix.
        """
        logger.info('called get_title_top_crew %s', imdb_id)
        self.validate_imdb_id(imdb_id)
        params = {'tconst': imdb_id}
        return self._get(
            urljoin(
                BASE_URI,
                '/template/imdb-android-writable/7.3.top-crew.jstl/render',
            ),
            params=params,
        )

    @staticmethod
    def _parse_dirty_json(data, query=None):
        if query is None:
            match_json_within_dirty_json = r'imdb\$.+\({1}(.+)\){1}'
        else:
            # No need to unquote as the json is containing quoted query
            match_json_within_dirty_json = r'imdb\${}\((.+)\)'.format(query)
        data_clean = re.match(
            match_json_within_dirty_json, data, re.IGNORECASE
        ).groups()[0]
        return json.loads(data_clean)

    @staticmethod
    def validate_imdb_id(imdb_id):
        match_id = r'[a-zA-Z]{2}[0-9]{7,8}'
        try:
            re.match(match_id, imdb_id, re.IGNORECASE).group()
        except (AttributeError, TypeError):
            raise ValueError('invalid imdb id')

    @staticmethod
    def _is_redirection_result(response):
        """
        Return True if response is that of a redirection else False
        Redirection results have no information of use.
        """
        imdb_id = response['data'].get('tconst')
        if imdb_id and imdb_id != response['data'].get('news', {}).get(
            'channel'
        ):
            return True
        return False

    def _get_resource(self, path):
        url = urljoin(BASE_URI, path)
        return self._get(url=url)['resource']

    def _get_resource_cached(self, path):
        url = urljoin(BASE_URI, path)
        return self._get_cached(url=url)['resource']

    def clear_cache(self):
        """Drop resources cached by this client instance."""
        self._resource_cache.clear()

    def _evict_cache(self, now):
        for key, (expires_at, _) in list(self._resource_cache.items()):
            if expires_at <= now:
                del self._resource_cache[key]
        while len(self._resource_cache) >= self.CACHE_MAX_ENTRIES:
            oldest = next(iter(self._resource_cache))
            del self._resource_cache[oldest]

    def _get_cached(self, url, params=None):
        """``_get`` with a ``cache_ttl`` second memory cache."""
        key = (url, tuple(sorted((params or {}).items())))
        return self._cached(key, lambda: self._get(url=url, params=params))

    def _cached(self, key, fetch):
        if not self.cache_ttl:
            return fetch()
        cached = self._resource_cache.get(key)
        now = time.monotonic()
        if cached is not None and cached[0] > now:
            # Hand out a copy so callers cannot mutate the cached payload.
            return copy.deepcopy(cached[1])
        resource = fetch()
        if resource is not None:
            self._evict_cache(now)
            self._resource_cache[key] = (
                now + self.cache_ttl,
                copy.deepcopy(resource),
            )
        return resource

    def _get(self, url, query=None, params=None):
        """Return the legacy resource for ``url``, built from GraphQL."""
        return Fetcher(self).fetch(urlparse(url).path, params)

    def _graphql(self, query, variables=None):
        language = self.locale.replace('_', '-')
        headers = {
            'Accept-Language': self.locale,
            'Content-Type': 'application/json',
            'x-imdb-client-name': GRAPHQL_CLIENT_NAME,
            'x-imdb-user-country': self.region,
            'x-imdb-user-language': language,
        }
        resp = self.session.post(
            GRAPHQL_URI,
            json={'query': query, 'variables': variables or {}},
            headers=headers,
            timeout=30,
        )
        if resp is None:
            # Medusa's indexer session can return None on a transport failure.
            raise ImdbAPIError('IMDb GraphQL request received no response')
        try:
            payload = resp.json()
        except ValueError:
            payload = None
        data = payload.get('data') if isinstance(payload, dict) else None
        errors = payload.get('errors') if isinstance(payload, dict) else None
        if not resp.ok or not isinstance(data, dict) or not data or (
            errors and not any(data.values())
        ):
            # Medusa logs exceptions. Never include response bodies.
            raise ImdbAPIError('IMDb GraphQL request failed (HTTP {0})'.format(resp.status_code))
        if errors:
            self._report_partial_errors(query, variables or {}, data, errors)
        return data

    def _report_partial_errors(self, query, variables, data, errors):
        """Optional Medusa hook. See medusa/imdb.py and lib/readme.md."""

    def _graphql_cached(self, query, variables):
        """``_graphql`` with a ``cache_ttl`` second memory cache."""
        key = ('graphql', query, tuple(sorted(variables.items())))
        return self._cached(
            key, lambda: self._graphql(query=query, variables=variables)
        )

    def _redirection_title_check(self, imdb_id):
        if self.is_redirection_title(imdb_id):
            self._title_not_found(
                msg='{0} is a redirection imdb id'.format(imdb_id)
            )

    def is_redirection_title(self, imdb_id):
        self.validate_imdb_id(imdb_id)
        try:
            if imdb_id.startswith('nm'):
                resource = self._get_resource_cached(
                    '/name/{0}/fulldetails'.format(imdb_id)
                )
                returned_id = resource['base'].get('id', '')
                if returned_id:
                    match = re.search(r'nm\d{7,8}', returned_id)
                    if match:
                        actual_id = match.group()
                        # If the returned ID differs, it's a redirection
                        return actual_id != imdb_id
            else:
                resource = self._fetch_title_auxiliary(imdb_id)
                returned_id = resource.get('id', '')
                if returned_id:
                    match = re.search(r'tt\d{7,8}', returned_id)
                    if match:
                        actual_id = match.group()
                        # If the returned ID differs, it's a redirection
                        return actual_id != imdb_id
            return False
        except LookupError:
            # If ID doesn't exist at all, it's not a redirection
            return False

    @staticmethod
    def _normalize_search_query(query):
        words = []
        current = []
        for char in query:
            if (
                char.isalnum()
                or char == '_'
                or unicodedata.category(char).startswith('M')
            ):
                current.append(char)
            elif current:
                words.append(''.join(current))
                current = []
        if current:
            words.append(''.join(current))
        return '+'.join(words)

    @staticmethod
    def _title_not_found(msg=''):
        if msg:
            msg = ' {0}'.format(msg)
        raise LookupError('Title not found.{0}'.format(msg))
