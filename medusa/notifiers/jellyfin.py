# coding=utf-8
"""Jellyfin connection testing and library refreshes."""

import logging
from urllib.parse import quote, urlsplit

from medusa import app
from medusa.logger.adapters.style import BraceAdapter
from medusa.session.core import MedusaSession

from requests.exceptions import RequestException

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class Notifier(object):
    """Use Jellyfin's authenticated API independently of Emby settings."""

    def __init__(self):
        self.session = MedusaSession()

    def _request(self, method, endpoint, host, api_key):
        """Return a response and a credential-free diagnostic."""
        # Configuration imports providers, which in turn import the notifier registry.
        from medusa.config import clean_url

        if not isinstance(host, str) or not host.strip() or not isinstance(api_key, str) or not api_key.strip():
            return None, 'Enter a Jellyfin server URL and API key.'
        try:
            base_url = clean_url(host).rstrip('/')
            parsed = urlsplit(base_url)
            if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                    or parsed.username or parsed.password or parsed.query or parsed.fragment):
                raise ValueError('Invalid server URL')
            # Accessing port also validates its range and syntax.
            parsed.port
        except ValueError:
            return None, 'Use a Jellyfin HTTP(S) URL, including its base path, without credentials, query or fragment.'

        url = base_url + '/' + endpoint
        headers = {'Authorization': 'MediaBrowser Client="Medusa", Token="{0}"'.format(quote(api_key.strip(), safe=''))}
        try:
            response = self.session.request(method, url, headers=headers, allow_redirects=False)
        except RequestException:
            # Exception strings and response bodies may contain credentials.
            return None, 'Unable to contact Jellyfin at {0} for {1}; check connectivity and TLS certificates.'.format(base_url, endpoint)

        if response.status_code in (401, 403):
            return None, 'Jellyfin rejected authentication or permission for {0} at {1}; check the API key.'.format(endpoint, base_url)
        if response.status_code in (404, 405):
            return None, 'Jellyfin endpoint {0} is unavailable at {1}; check the server URL, base path and server support.'.format(endpoint, base_url)
        expected = 200 if method == 'GET' else 204
        if response.status_code != expected:
            return None, 'Jellyfin {0} at {1} returned HTTP {2}; expected {3}.'.format(endpoint, base_url, response.status_code, expected)
        return response, ''

    def test_connection(self, host, api_key):
        """Validate authentication without sending a notification or starting a scan."""
        response, message = self._request('GET', 'System/Info', host, api_key)
        if response is None:
            return False, message
        try:
            info = response.json()
        except ValueError:
            return False, 'Jellyfin returned invalid system information; check the server URL and base path.'
        if (not isinstance(info, dict) or info.get('ProductName') not in ('Jellyfin', 'Jellyfin Server')
                or not isinstance(info.get('Version'), str) or not info['Version']):
            return False, 'The server did not return Jellyfin system information; check the server URL.'
        if info.get('StartupWizardCompleted') is False:
            return False, 'Complete the Jellyfin setup wizard before testing authentication.'
        return True, 'Connected to Jellyfin {0}. Authentication succeeded.'.format(info['Version'])

    def update_library(self):
        """Request a full library scan after import, including newly added shows."""
        if not app.USE_JELLYFIN:
            return False
        response, message = self._request('POST', 'Library/Refresh', app.JELLYFIN_HOST, app.JELLYFIN_APIKEY)
        if response is None:
            log.warning('JELLYFIN: {0}', message)
            return False
        log.info('JELLYFIN: Library refresh request accepted.')
        return True
