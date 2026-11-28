"""Native FastAPI dependencies and endpoints for web authentication."""
from typing import Annotated
from urllib.parse import urlencode, urlsplit

from fastapi import Depends, Form, HTTPException, Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from medusa import app, helpers, logger, notifiers
from medusa.server.http import create_signed_value, decode_signed_value
from medusa.server.web.core.base import PageTemplate, WebController


def current_web_user(request: Request):
    """Resolve the existing signed browser session."""
    if not (app.WEB_USERNAME and app.WEB_PASSWORD):
        return True
    return decode_signed_value(app.WEB_COOKIE_SECRET, app.SECURE_TOKEN,
                               request.cookies.get(app.SECURE_TOKEN))


def require_web_user(request: Request, user=Depends(current_web_user)):
    if user:
        return user
    if request.method not in ('GET', 'HEAD'):
        raise HTTPException(status_code=403, detail='Authentication required')
    target = request.url.path + ('?' + request.url.query if request.url.query else '')
    location = app.WEB_ROOT + '/login/?' + urlencode({'next': target})
    raise HTTPException(status_code=302, headers={'Location': location})


def login_page(request: Request, user=Depends(current_web_user)):
    if user:
        return RedirectResponse(app.WEB_ROOT + '/' + app.DEFAULT_PAGE + '/', status_code=302)
    context = WebController(request, Response(), user)
    return HTMLResponse(PageTemplate(context, 'index.mako').render())


def _redirect_target(candidate):
    """Keep login redirects on this application, including under a web prefix."""
    if candidate and '\\' not in candidate and not any(ord(char) < 32 for char in candidate):
        parsed = urlsplit(candidate)
        if not parsed.scheme and not parsed.netloc and candidate.startswith('/') and not candidate.startswith('//'):
            if not app.WEB_ROOT or candidate.startswith(app.WEB_ROOT + '/'):
                return candidate
    return app.WEB_ROOT + '/' + app.DEFAULT_PAGE + '/'


def login(request: Request,
          username: Annotated[str, Form()] = '',
          password: Annotated[str, Form()] = '',
          remember_me: Annotated[int, Form()] = 0,
          next: Annotated[str | None, Form()] = None):
    valid = ((not app.WEB_USERNAME or username == app.WEB_USERNAME)
             and (not app.WEB_PASSWORD or password == app.WEB_PASSWORD))
    remote_ip = request.client.host if request.client else ''
    if app.NOTIFY_ON_LOGIN and not helpers.is_ip_private(remote_ip):
        notifiers.notify_login(remote_ip)
    response = RedirectResponse(_redirect_target(next), status_code=302)
    if valid:
        signed = create_signed_value(app.WEB_COOKIE_SECRET, app.SECURE_TOKEN, app.API_KEY).decode('utf-8')
        response.set_cookie(app.SECURE_TOKEN, signed, max_age=30 * 86400 if remember_me else None,
                            httponly=True, samesite='lax', secure=request.url.scheme == 'https')
        logger.log('User logged into the Medusa web interface', logger.INFO)
    else:
        logger.log('User attempted a failed login to the Medusa web interface from IP: {}'.format(remote_ip), logger.WARNING)
    return response


def logout():
    response = RedirectResponse(app.WEB_ROOT + '/login/', status_code=302)
    response.delete_cookie(app.SECURE_TOKEN)
    return response


def get_key(u: str | None = None, p: str | None = None):
    valid = ((not app.WEB_USERNAME or u == app.WEB_USERNAME)
             and (not app.WEB_PASSWORD or p == app.WEB_PASSWORD))
    return {'success': valid, 'api_key': app.API_KEY if valid else None}
