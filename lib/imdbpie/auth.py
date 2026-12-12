# -*- coding: utf-8 -*-
"""Sign IMDb API requests with temporary credentials."""
from __future__ import absolute_import, unicode_literals

import json
import tempfile
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from boto import provider
from boto.auth import HmacAuthV4Handler
from boto.connection import HTTPRequest

from dateutil.parser import parse
from dateutil.tz import tzutc

import diskcache

import requests

from .constants import APP_KEY, BASE_URI, HOST, USER_AGENT


def _get_credentials():
    url = '{0}/authentication/credentials/temporary/ios82'.format(BASE_URI)
    response = requests.post(
        url, json={'appKey': APP_KEY}, headers={'User-Agent': USER_AGENT}
    )
    response.raise_for_status()
    return json.loads(response.content.decode('utf8'))['resource']


class Auth(object):
    """Manage cached IMDb credentials and request signing."""

    SOON_EXPIRES_SECONDS = 60
    _CREDS_STORAGE_KEY = 'imdbpie-credentials'

    def __init__(self, creds=None):
        self._cachedir = tempfile.gettempdir()

    def _get_creds(self):
        with diskcache.Cache(directory=self._cachedir) as cache:
            return cache.get(self._CREDS_STORAGE_KEY)

    def _set_creds(self, creds):
        with diskcache.Cache(directory=self._cachedir) as cache:
            cache[self._CREDS_STORAGE_KEY] = creds
        return creds

    def clear_cached_credentials(self):
        """Discard the cached credentials so the next API request renews them."""
        with diskcache.Cache(directory=self._cachedir) as cache:
            cache.delete(self._CREDS_STORAGE_KEY)

    def _creds_soon_expiring(self):
        creds = self._get_creds()
        if not creds:
            return creds, True
        expires_at = parse(creds['expirationTimeStamp'])
        now = datetime.now(tzutc())
        if now < expires_at:
            time_diff = expires_at - now
            if time_diff.total_seconds() < self.SOON_EXPIRES_SECONDS:
                # creds will soon expire, so renew them
                return creds, True
            return creds, False
        else:
            return creds, True

    def get_auth_headers(self, url_path):
        """Return the user agent and sign HTTPS requests to the IMDb API."""
        parsed_url = urlparse(url_path)
        # Public suggestions use a separate host and need no API credentials.
        if parsed_url.scheme != 'https' or parsed_url.netloc != HOST:
            return {'User-Agent': USER_AGENT}

        creds, soon_expires = self._creds_soon_expiring()
        if soon_expires:
            creds = self._set_creds(creds=_get_credentials())

        handler = HmacAuthV4Handler(
            host=HOST,
            service_name='imdbapi',
            region_name='us-east-1',
            config={},
            provider=provider.Provider(
                name='aws',
                access_key=creds['accessKeyId'],
                secret_key=creds['secretAccessKey'],
                security_token=creds['sessionToken'],
            ),
        )
        params = {
            key: val[0] for key, val in parse_qs(parsed_url.query).items()
        }
        request = HTTPRequest(
            method='GET',
            protocol='https',
            host=HOST,
            port=443,
            path=parsed_url.path,
            auth_path=None,
            params=params,
            headers={},
            body='',
        )
        handler.add_auth(req=request)
        headers = request.headers
        headers['User-Agent'] = USER_AGENT
        return headers
