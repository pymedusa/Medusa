# coding=utf-8
"""Request handler for authentication."""
from __future__ import unicode_literals

import logging
import random
import string
import time
from builtins import range

import jwt

from medusa import app, helpers, notifiers
from medusa.logger.adapters.style import BraceAdapter
from medusa.server.api.v2.base import APIController

from pydantic import BaseModel, Field

from six import text_type

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class LoginCredentials(BaseModel):
    """Validated credentials and token lifetime for the public login endpoint."""

    username: str
    password: str
    exp: int = Field(default=86400, gt=0)


class AccessToken(BaseModel):
    """The JWT returned after successful authentication."""

    token: str


class AuthHandler(APIController):
    """Auth request handler."""

    #: resource name
    name = 'authenticate'

    authentication_required = False
    request_model = LoginCredentials
    response_model = AccessToken

    def post(self, *args, **kwargs):
        """Request JWT."""
        username = app.WEB_USERNAME
        password = app.WEB_PASSWORD

        # If the user hasn't set a username and/or password just let them login
        if not username.strip() or not password.strip():
            return self._login()

        if self.payload is None:
            return self._failed_login(error='No Credentials Provided')
        if username != self.payload.username or password != self.payload.password:
            return self._failed_login(error='Invalid credentials')
        return self._login(self.payload.exp)

    def _login(self, exp=86400):
        self.set_header('Content-Type', 'application/json')
        if app.NOTIFY_ON_LOGIN and not helpers.is_ip_private(self.request.client.host):
            notifiers.notify_login(self.request.client.host)

        log.info('{user} logged into the API v2', {'user': app.WEB_USERNAME})
        time_now = int(time.time())
        return AccessToken(token=jwt.encode({
            'iss': 'Medusa ' + text_type(app.APP_VERSION),
            'iat': time_now,
            # @TODO: The jti should be saved so we can revoke tokens
            'jti': ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(20)),
            'exp': time_now + int(exp),
            'username': app.WEB_USERNAME,
            'apiKey': app.API_KEY
        }, app.ENCRYPTION_SECRET, algorithm='HS256'))

    def _failed_login(self, error=None):
        log.warning('{user} attempted a failed login to the API v2 from IP: {ip}', {
            'user': app.WEB_USERNAME,
            'ip': self.request.client.host
        })
        return self._unauthorized(error=error)
