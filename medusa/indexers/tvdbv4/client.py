# coding=utf-8
"""Authenticated TVDB v4 transport without legacy or Plex fallbacks."""

import threading
from urllib.parse import parse_qs, urlparse

from medusa import app
from medusa.indexers.exceptions import IndexerAuthFailed, IndexerShowNotFound, IndexerUnavailable

from requests.exceptions import RequestException


API_BASE_TVDB = 'https://api4.thetvdb.com/v4'
_CLIENT_LOCK = threading.Lock()


class TVDBClient:
    """Share a token and serialize access to an indexer's shared HTTP session."""

    def __init__(self, session):
        """Initialize an unauthenticated client."""
        self.session = session
        self.lock = threading.RLock()
        self.credentials = None
        self.token = None

    @classmethod
    def for_session(cls, session):
        """Create one client per shared indexer session."""
        with _CLIENT_LOCK:
            if not hasattr(session, 'tvdb_v4_client'):
                session.tvdb_v4_client = cls(session)
            return session.tvdb_v4_client

    def _send(self, method, path, **kwargs):
        try:
            response = self.session.request(
                method, API_BASE_TVDB + path, timeout=app.INDEXER_TIMEOUT or 30,
                allow_redirects=False, **kwargs)
        except RequestException:
            # Do not include request bodies or headers containing credentials in errors.
            raise IndexerUnavailable('Unable to connect to TheTVDB v4') from None
        if response is None:
            raise IndexerUnavailable('TheTVDB v4 returned no response')
        return response

    @staticmethod
    def _decode(response):
        try:
            payload = response.json()
        except ValueError:
            raise IndexerUnavailable('TheTVDB v4 returned invalid JSON') from None
        if not isinstance(payload, dict) or payload.get('status') != 'success' or 'data' not in payload:
            raise IndexerUnavailable('TheTVDB v4 returned an invalid response')
        return payload

    def _login(self, key, pin):
        if not key:
            raise IndexerAuthFailed('Configure a TheTVDB v4 project API key and, if required, a subscriber PIN in General settings.')
        body = {'apikey': key}
        if pin:
            body['pin'] = pin
        # The default response hook logs POST bodies. Never log login credentials.
        response = self._send('POST', '/login', json=body, headers={'Authorization': None},
                              hooks={'response': lambda response, **kwargs: response})
        if response.status_code in (401, 403):
            raise IndexerAuthFailed('TheTVDB v4 rejected the API key or subscriber PIN. Check your credentials and subscription.')
        if response.status_code != 200:
            raise IndexerUnavailable('TheTVDB v4 login failed (HTTP {0})'.format(response.status_code))
        data = self._decode(response)['data']
        token = data.get('token') if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise IndexerAuthFailed('TheTVDB v4 login did not return an access token')
        self.token = token

    def get(self, path, **params):
        """Request JSON, renewing rejected tokens once and never changing hosts."""
        with self.lock:
            credentials = (app.TVDB_V4_API_KEY.strip(), app.TVDB_V4_PIN.strip())
            if credentials != self.credentials:
                self.credentials = credentials
                self.token = None
            if not self.token:
                self._login(*credentials)
            for attempt in range(2):
                response = self._send('GET', path, params=params, headers={'Authorization': 'Bearer ' + self.token})
                if response.status_code == 401 and attempt == 0:
                    self.token = None
                    self._login(*credentials)
                    continue
                if response.status_code in (401, 403):
                    self.token = None
                    raise IndexerAuthFailed('TheTVDB v4 access denied. Check your API key, subscriber PIN, and subscription.')
                if response.status_code == 404:
                    raise IndexerShowNotFound('TheTVDB v4 record was not found')
                if response.status_code != 200:
                    raise IndexerUnavailable('TheTVDB v4 request failed (HTTP {0})'.format(response.status_code))
                return self._decode(response)

    def pages(self, path, **params):
        """Iterate zero-based pages without following server-provided URLs."""
        page = 0
        seen = set()
        while page not in seen:
            seen.add(page)
            payload = self.get(path, page=page, **params)
            yield payload['data']
            links = payload.get('links') or {}
            if not isinstance(links, dict):
                raise IndexerUnavailable('TheTVDB v4 returned invalid pagination')
            next_page = links.get('next')
            if next_page is None or next_page == '':
                return
            try:
                if isinstance(next_page, str) and not next_page.isdigit():
                    next_page = parse_qs(urlparse(next_page).query)['page'][0]
                page = int(next_page)
                if page < 0:
                    raise ValueError()
            except (KeyError, IndexError, TypeError, ValueError):
                raise IndexerUnavailable('TheTVDB v4 returned invalid pagination') from None
        raise IndexerUnavailable('TheTVDB v4 returned repeated pagination')
