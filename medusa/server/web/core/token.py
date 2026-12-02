# coding=utf-8
"""Handle the requests fro /token."""
from __future__ import unicode_literals

import random
import string
import time

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

import jwt

from medusa import app
from medusa.server.security import require_browser_session


def create_token_router(prefix=''):
    """Register the signed browser-token endpoint with a session dependency."""
    router = APIRouter(dependencies=[Depends(require_browser_session)], tags=['Browser authentication'])

    @router.get(prefix + '/token', response_class=PlainTextResponse)
    @router.get(prefix + '/token/', response_class=PlainTextResponse, include_in_schema=False)
    def token():
        return jwt.encode({
            'iss': f'Medusa {app.APP_VERSION}', 'iat': int(time.time()),
            'jti': ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(20)),
            'exp': int(time.time()) + 86400, 'username': app.WEB_USERNAME,
            'apiKey': app.API_KEY, 'webRoot': app.WEB_ROOT,
        }, app.ENCRYPTION_SECRET, algorithm='HS256')
    return router
