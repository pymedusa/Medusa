"""Native FastAPI page operations with request-scoped services."""
import inspect

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from medusa.server.security import require_browser_session

page_services = []


def page_path(prefix):
    """Declare a literal URL prefix for a collection of page operations."""
    def register(service):
        page_services.append((prefix, service))
        return service
    return register


async def page_arguments(request: Request):
    """Merge native query and form data without consuming it in a worker thread."""
    arguments = {key: request.query_params.getlist(key) for key in request.query_params}
    if request.method == 'POST':
        form = await request.form()
        for key in form:
            arguments.setdefault(key, []).extend(form.getlist(key))
    return {key: values[0] if len(values) == 1 else values for key, values in arguments.items()}


def page_endpoint(service, name):
    """Bind one known operation at registration time, not from user-supplied paths."""
    method = getattr(service, name)
    signature = inspect.signature(method)

    def endpoint(request: Request, response: Response, arguments=Depends(page_arguments)):
        instance = service(request, response)
        function = method if isinstance(inspect.getattr_static(service, name), staticmethod) else method.__get__(instance, service)
        if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values()):
            arguments = {key: value for key, value in arguments.items() if key in signature.parameters}
        result = function(**arguments)
        if isinstance(result, dict):
            return JSONResponse(result, headers=dict(response.headers))
        return result if result is not None else ''

    endpoint.__name__ = service.__name__ + '_' + name
    endpoint.__doc__ = method.__doc__
    return endpoint


def create_page_router(prefix='', services=None):
    """Register explicit page actions followed by a presentation-only SPA fallback."""
    from medusa.server.web.core.base import WebPage
    router = APIRouter(dependencies=[Depends(require_browser_session)])
    for path, service in reversed(page_services if services is None else services):
        actions = {}
        for parent in reversed(service.__mro__):
            if parent in (object, WebPage):
                continue
            actions.update({name: value for name, value in vars(parent).items()
                            if not name.startswith('_') and (inspect.isfunction(value) or isinstance(value, staticmethod))})
        for name in actions:
            endpoint = page_endpoint(service, name)
            suffixes = {name, name.replace('_', '-'), name.replace('_', '.')}
            if name == 'index':
                suffixes.add('')
            for suffix in sorted(suffixes):
                url = prefix + path + ('/' + suffix if suffix else '')
                for variant in dict.fromkeys([url or '/', url.rstrip('/') + '/']):
                    router.add_api_route(variant, endpoint, methods=['GET', 'POST'], response_class=HTMLResponse,
                                         tags=['Pages'], include_in_schema=False)

    @router.get(prefix + '/{path:path}', response_class=HTMLResponse, include_in_schema=False)
    @router.post(prefix + '/{path:path}', response_class=HTMLResponse, include_in_schema=False)
    def page_shell(request: Request, response: Response):
        from medusa.server.web.core.base import PageTemplate
        return PageTemplate(WebPage(request, response), 'index.mako').render()

    return router
