"""Native FastAPI routes and dependencies for the v2 API."""
import base64
import binascii
import inspect
import logging

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Request, Security
from fastapi.responses import JSONResponse, Response
from fastapi.security import APIKeyHeader, APIKeyQuery
from fastapi.security.http import HTTPBase

import jwt

from medusa import app
from medusa.server.api.v2.base import APIJSONResponse

api_key_header = APIKeyHeader(name='X-Api-Key', auto_error=False)
api_key_query = APIKeyQuery(name='api_key', auto_error=False)
jwt_header = APIKeyHeader(name='X-Auth', scheme_name='JWT', auto_error=False)
basic_header = HTTPBase(scheme='basic', auto_error=False)


def require_api_access(request: Request, api_key=Security(api_key_header), query_key=Security(api_key_query),
                       token=Security(jwt_header), basic=Security(basic_header)):
    """Authenticate API keys, UTF-8 Basic credentials, or signed JWTs."""
    if request.method == 'OPTIONS':
        return
    if (query_key or api_key) == app.API_KEY and app.API_KEY:
        return
    if token:
        if not token.startswith('Bearer '):
            raise HTTPException(401, 'Invalid token.')
        try:
            jwt.decode(token[7:], app.ENCRYPTION_SECRET, algorithms=['HS256'])
        except jwt.ExpiredSignatureError:
            raise HTTPException(401, 'Token has expired.')
        except jwt.InvalidTokenError:
            raise HTTPException(401, 'Invalid token.')
        return
    if basic and basic.scheme.lower() == 'basic':
        try:
            username, password = base64.b64decode(basic.credentials, validate=True).decode('utf-8').split(':', 1)
        except (ValueError, UnicodeError, binascii.Error):
            raise HTTPException(401, 'Invalid user/pass.')
        if username == app.WEB_USERNAME and password == app.WEB_PASSWORD:
            return
        raise HTTPException(401, 'Invalid user/pass.')
    raise HTTPException(401, 'No authorization token.')


async def request_body(request: Request):
    """Read the body once before entering FastAPI's managed worker pool."""
    return await request.body()


def controller_dependency(controller_class):
    """Build request-scoped controller state using FastAPI dependencies."""
    def controller(request: Request, body=Depends(request_body)):
        return controller_class(request, body)
    return controller


def endpoint_for(controller_class, method, parameters, present):
    """Expose a synchronous controller method as a typed path operation."""
    dependency = controller_dependency(controller_class)

    def endpoint(controller=Depends(dependency), **path_parameters):
        if hasattr(controller_class, 'request_model'):
            controller.payload = path_parameters.pop('payload', None)
        arguments = {name: path_parameters.get(name) for name, _ in parameters}
        function = getattr(controller, method.lower())
        signature = inspect.signature(function)
        if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values()):
            arguments = {name: value for name, value in arguments.items() if name in signature.parameters}
        response = function(**arguments)
        if controller.request.method == 'HEAD' and isinstance(response, Response):
            response.body = b''
        return response

    endpoint.__name__ = '{}_{}'.format(controller_class.name.replace('-', '_'), method.lower())
    endpoint.__doc__ = getattr(controller_class, method.lower()).__doc__
    endpoint.__signature__ = inspect.Signature([
        inspect.Parameter('controller', inspect.Parameter.KEYWORD_ONLY, default=Depends(dependency)),
        *[inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, annotation=str,
                            default=Path(pattern='^(?:' + pattern + ')$')) for name, pattern in present],
    ])
    if hasattr(controller_class, 'request_model'):
        endpoint.__signature__ = endpoint.__signature__.replace(parameters=[
            *endpoint.__signature__.parameters.values(),
            inspect.Parameter('payload', inspect.Parameter.KEYWORD_ONLY,
                              annotation=controller_class.request_model | None, default=Body(default=None)),
        ])
    return endpoint


def resource_routes(controller_class, prefix):
    """Expand optional legacy resource segments into explicit FastAPI paths."""
    parent = controller_class.parent_handler
    required = [parent.identifier] if parent else []
    path = prefix
    if parent:
        path += '/' + parent.name + '/{' + parent.identifier[0] + '}'
    path += '/' + controller_class.name
    optional = [p for p in (controller_class.identifier, controller_class.path_param) if p]
    for count in range(len(optional) + 1):
        present = required + optional[:count]
        yield path + ''.join('/{' + name + '}' for name, _ in optional[:count]), required + optional, present


def create_api_router(controllers, prefix=''):
    """Register independently documented path operations for every API resource."""
    router = APIRouter()

    @router.get(prefix + '/openapi.json', dependencies=[Depends(require_api_access)], include_in_schema=False)
    def openapi(request: Request):
        return request.app.openapi()

    for controller_class in controllers:
        dependencies = [Depends(require_api_access)] if getattr(controller_class, 'authentication_required', True) else []
        methods = [method for method in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
                   if hasattr(controller_class, method.lower())]
        for path, parameters, present in resource_routes(controller_class, prefix):
            for method in methods:
                endpoint = endpoint_for(controller_class, method, parameters, present)
                router.add_api_route(path, endpoint, methods=[method], dependencies=dependencies,
                                     tags=[controller_class.name], response_class=APIJSONResponse,
                                     response_model=getattr(controller_class, 'response_model', None))
                if method == 'GET':
                    router.add_api_route(path, endpoint, methods=['HEAD'], dependencies=dependencies,
                                         include_in_schema=False, response_class=APIJSONResponse,
                                         response_model=getattr(controller_class, 'response_model', None))
                    router.add_api_route(path + '/', endpoint, methods=['HEAD'], dependencies=dependencies,
                                         include_in_schema=False, response_class=APIJSONResponse,
                                         response_model=getattr(controller_class, 'response_model', None))
                router.add_api_route(path + '/', endpoint, methods=[method], dependencies=dependencies,
                                     include_in_schema=False, response_class=APIJSONResponse,
                                     response_model=getattr(controller_class, 'response_model', None))

    @router.options(prefix + '/{path:path}', include_in_schema=False)
    def options():
        return Response(status_code=204)

    @router.api_route(prefix or '/', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'],
                      dependencies=[Depends(require_api_access)], include_in_schema=False)
    @router.api_route(prefix + '/{path:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'],
                      dependencies=[Depends(require_api_access)], include_in_schema=False)
    def missing(request: Request):
        # A matching path with an unsupported method must not become a page request.
        from starlette.routing import Match
        for route in router.routes:
            if route.endpoint in (options, missing):
                continue
            match, _ = route.matches(request.scope)
            if match == Match.PARTIAL:
                raise HTTPException(405, 'Method Not Allowed', headers={'Allow': ', '.join(sorted(route.methods))})
        raise HTTPException(404, 'Resource not found')

    return router


async def api_http_error(request: Request, exc: HTTPException):
    """Keep the API's public error envelope for native HTTP exceptions."""
    return JSONResponse({'error': exc.detail}, status_code=exc.status_code, headers=exc.headers,
                        media_type='application/json; charset=UTF-8')


async def api_unexpected_error(request: Request, exc: Exception):
    """Log unexpected failures while returning the existing public error envelope."""
    logging.getLogger(__name__).error(
        'Unhandled API error: %s %s', request.method, request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__))
    return JSONResponse({'error': 'Internal Server Error'}, status_code=500,
                        media_type='application/json; charset=UTF-8')
