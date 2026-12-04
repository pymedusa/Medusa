"""Shared signed-session dependencies for HTTP pages and WebSockets."""
from urllib.parse import urlencode

from fastapi import Request, WebSocketException
from fastapi.responses import RedirectResponse

from itsdangerous import BadSignature, URLSafeTimedSerializer

from medusa import app

from starlette.requests import HTTPConnection


class LoginRequired(Exception):
    """Redirect an unauthenticated browser to the login page."""


def session_signer(connection):
    """Build the session signer from application configuration."""
    secret = connection.app.state.settings['cookie_secret']
    if not secret:
        raise RuntimeError('A cookie secret is required')
    return URLSafeTimedSerializer(secret, salt='medusa-session')


def read_session(connection, name, max_age_days=31):
    """Verify a named cookie's signature and age."""
    value = connection.cookies.get(name)
    if not value:
        return None
    try:
        payload = session_signer(connection).loads(value, max_age=max_age_days * 86400)
        if payload['name'] == name:
            return payload['value'].encode('utf-8')
    except (BadSignature, KeyError, TypeError, AttributeError):
        pass
    return None


def require_browser_session(connection: HTTPConnection):
    """Authenticate both HTTP and WebSocket endpoints through Depends."""
    if not (app.WEB_USERNAME and app.WEB_PASSWORD):
        return
    if read_session(connection, app.SECURE_TOKEN):
        return
    if connection.scope['type'] == 'websocket':
        raise WebSocketException(code=1008)
    raise LoginRequired()


async def login_required(request: Request, exc: LoginRequired):
    """Preserve the login redirect and destination query string."""
    destination = request.url.path + ('?' + request.url.query if request.url.query else '')
    return RedirectResponse(request.app.state.settings['login_url'] + '?' + urlencode({'next': destination}), status_code=302)
