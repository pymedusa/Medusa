"""Issue a JWT to an authenticated browser session."""
import secrets
import time

import jwt
from fastapi import Depends
from starlette.responses import PlainTextResponse

from medusa import app
from medusa.server.web.core.authentication import require_web_user


def get_token(user=Depends(require_web_user)):
    now = int(time.time())
    token = jwt.encode({
        'iss': 'Medusa {}'.format(app.APP_VERSION),
        'iat': now,
        'jti': secrets.token_urlsafe(20),
        'exp': now + 86400,
        'username': app.WEB_USERNAME,
        'apiKey': app.API_KEY,
        'webRoot': app.WEB_ROOT,
    }, app.ENCRYPTION_SECRET, algorithm='HS256')
    return PlainTextResponse(token)
