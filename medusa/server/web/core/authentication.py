"""FastAPI browser login, logout and API-key endpoints."""
from typing import Annotated

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from medusa import app, helpers, logger, notifiers
from medusa.server.security import read_session, session_signer
from medusa.server.web.core.base import PageTemplate, WebPage


def create_auth_router(prefix=''):
    """Register typed form authentication and native cookie responses."""
    router = APIRouter(tags=['Browser authentication'])

    @router.get(prefix + '/getkey')
    @router.get(prefix + '/getkey/', include_in_schema=False)
    def get_key(u: str = '', p: str = ''):
        valid = (u == app.WEB_USERNAME or not app.WEB_USERNAME) and (p == app.WEB_PASSWORD or not app.WEB_PASSWORD)
        return {'success': valid, 'api_key': app.API_KEY if valid else None}

    @router.get(prefix + '/login', response_class=HTMLResponse)
    @router.get(prefix + '/login/', response_class=HTMLResponse, include_in_schema=False)
    def login_page(request: Request, response: Response):
        if not (app.WEB_USERNAME and app.WEB_PASSWORD) or read_session(request, app.SECURE_TOKEN):
            return RedirectResponse(prefix + '/{page}/'.format(page=app.DEFAULT_PAGE), status_code=302)
        return PageTemplate(WebPage(request, response), 'index.mako').render()

    @router.post(prefix + '/login', response_class=RedirectResponse)
    @router.post(prefix + '/login/', response_class=RedirectResponse, include_in_schema=False)
    def login(request: Request, username: Annotated[str, Form()], password: Annotated[str, Form()],
              remember_me: Annotated[int, Form()] = 0, next: Annotated[str | None, Form()] = None):
        valid = (username == app.WEB_USERNAME or not app.WEB_USERNAME) and (password == app.WEB_PASSWORD or not app.WEB_PASSWORD)
        destination = next or request.query_params.get('next') or '/{page}/'.format(page=app.DEFAULT_PAGE)
        # Keep redirects local to this instance.
        if not destination.startswith('/') or destination.startswith('//'):
            destination = '/{page}/'.format(page=app.DEFAULT_PAGE)
        if prefix and not destination.startswith(prefix + '/'):
            destination = prefix + destination
        response = RedirectResponse(destination, status_code=302)
        ip = request.client.host
        if app.NOTIFY_ON_LOGIN and not helpers.is_ip_private(ip):
            notifiers.notify_login(ip)
        if valid and app.API_KEY:
            signed = session_signer(request).dumps({'name': app.SECURE_TOKEN, 'value': app.API_KEY})
            response.set_cookie(app.SECURE_TOKEN, signed, max_age=30 * 86400 if remember_me else None,
                                httponly=True, secure=request.url.scheme == 'https', samesite='lax')
            logger.log('User logged into the Medusa web interface', logger.INFO)
        else:
            logger.log('User attempted a failed login to the Medusa web interface from IP: ' + ip, logger.WARNING)
        return response

    @router.get(prefix + '/logout', response_class=RedirectResponse)
    @router.get(prefix + '/logout/', response_class=RedirectResponse, include_in_schema=False)
    def logout():
        response = RedirectResponse(prefix + '/login/', status_code=302)
        response.delete_cookie(app.SECURE_TOKEN)
        return response

    return router
