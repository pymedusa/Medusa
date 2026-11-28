"""FastAPI routes for browser pages and existing web actions.

Each action is registered as a concrete APIRoute. Authentication and parsed
arguments are dependencies; synchronous application operations use FastAPI's
worker pool rather than blocking the ASGI event loop.
"""
import inspect
from itertools import product

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

from medusa import app
from medusa.server.routing import route
from medusa.server.web.core.authentication import (
    get_key, login, login_page, logout, require_web_user,
)
from medusa.server.web.core.base import PageTemplate, WebController, WebRoot
from medusa.server.web.core.calendar import get_calendar
from medusa.server.web.core.token import get_token


async def web_arguments(request: Request):
    """Read legacy form/query inputs through Starlette's native parsers."""
    values = {}
    for key, value in request.query_params.multi_items():
        values.setdefault(key, []).append(value)
    if request.method in ('POST', 'PUT', 'PATCH'):
        content_type = request.headers.get('content-type', '').split(';', 1)[0].lower()
        if content_type in ('application/x-www-form-urlencoded', 'multipart/form-data'):
            form = await request.form()
            for key, value in form.multi_items():
                values.setdefault(key, []).append(value)
    return {key: items[0] if len(items) == 1 else items for key, items in values.items()}


def _action_endpoint(controller_class, action_name):
    def endpoint(request: Request, response: Response,
                 user=Depends(require_web_user), arguments=Depends(web_arguments)):
        context = controller_class(request, response, user)
        action = getattr(context, action_name)
        try:
            inspect.signature(action).bind(**arguments)
        except TypeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result = action(**arguments)
        if isinstance(result, Response):
            for key, value in response.headers.items():
                result.headers[key] = value
            return result
        if isinstance(result, (dict, list, bool, int, float)):
            return JSONResponse(result, headers=dict(response.headers))
        return HTMLResponse('' if result is None else result, headers=dict(response.headers))

    endpoint.__name__ = '{}_{}'.format(controller_class.__name__, action_name)
    endpoint.__doc__ = getattr(controller_class, action_name).__doc__
    return endpoint


def build_web_router(web_root='', settings=None, router=None):
    """Build explicit browser routes; include after API and static routes."""
    path_prefix = web_root if router is not None else ''
    route_tags = ['Web interface'] if router is not None else []
    if router is None:
        router = APIRouter(prefix=web_root, tags=['Web interface'])

    def add_route(path, endpoint, **options):
        options.setdefault('tags', route_tags)
        router.add_api_route(path_prefix + path, endpoint, **options)

    for suffix in ('', '/'):
        add_route('/login' + suffix, login_page, methods=['GET', 'HEAD'], include_in_schema=False)
        add_route('/login' + suffix, login, methods=['POST'], include_in_schema=False)
        add_route('/logout' + suffix, logout, methods=['GET', 'HEAD'], include_in_schema=False)
        add_route('/token' + suffix, get_token, methods=['GET', 'HEAD'], include_in_schema=False)
        add_route('/getkey' + suffix, get_key, methods=['GET', 'HEAD'], include_in_schema=False)
    add_route('/calendar', get_calendar, methods=['GET'], response_class=Response)
    add_route('/calendar', get_calendar, methods=['HEAD'], response_class=Response, include_in_schema=False)

    def builder_redirect():
        return RedirectResponse(web_root + '/apibuilder/', status_code=301)
    add_route('/api/builder', builder_redirect, methods=['GET', 'HEAD'], include_in_schema=False)

    # Specific route groups precede parents (e.g. /home/postprocess before /home).
    seen = set()
    for spec in sorted(route.get_routes(), key=lambda item: len(item.prefix), reverse=True):
        controller = spec.controller
        if not issubclass(controller, WebController):
            continue
        prefix = spec.prefix
        for name, action in inspect.getmembers(controller, callable):
            if name.startswith('_'):
                continue
            endpoint = _action_endpoint(controller, name)
            paths = []
            if name == 'index':
                paths.extend([prefix or '/', prefix + '/'])
            # The previous UI accepted explicit /index and normalized both
            # dots and hyphens to underscores, with or without a final slash.
            for separators in product(('_', '.', '-'), repeat=name.count('_')):
                parts = name.split('_')
                alias = parts[0] + ''.join(separator + part for separator, part in zip(separators, parts[1:]))
                paths.extend([prefix + '/' + alias, prefix + '/' + alias + '/'])
            for path in paths:
                if path in seen:
                    continue
                seen.add(path)
                add_route(path, endpoint, methods=['GET', 'HEAD', 'POST'], response_class=HTMLResponse,
                                     include_in_schema=False)

    def spa(request: Request, response: Response, user=Depends(require_web_user)):
        if request.url.path.startswith(web_root + '/api/'):
            raise HTTPException(status_code=404, detail='API route not found')
        return HTMLResponse(PageTemplate(WebRoot(request, response, user), 'index.mako').render())

    add_route('/{path:path}', spa, methods=['GET', 'HEAD'], include_in_schema=False)
    return router
