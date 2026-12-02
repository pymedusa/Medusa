"""FastAPI routes for the v1 command API."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from medusa import app
from medusa.server.api.v1.core import ApiService


def require_v1_key(api_key: str):
    """Validate the path API key for both supported v1 URL forms."""
    if not app.API_KEY or not secrets.compare_digest(api_key.encode(), app.API_KEY.encode()):
        raise HTTPException(403, 'Wrong API key used')


def create_v1_router(prefix=''):
    """Expose the existing command protocol as native synchronous operations."""
    router = APIRouter(dependencies=[Depends(require_v1_key)], tags=['API v1'])

    @router.api_route(prefix + '/api/{api_key}', methods=['GET'], response_class=Response)
    @router.api_route(prefix + '/api/{api_key}/{path:path}', methods=['GET'], response_class=Response, include_in_schema=False)
    @router.api_route(prefix + '/api/v1/{api_key}', methods=['GET'], response_class=Response)
    @router.api_route(prefix + '/api/v1/{api_key}/{path:path}', methods=['GET'], response_class=Response, include_in_schema=False)
    def commands(request: Request):
        response = ApiService(request).execute()
        if request.method == 'HEAD':
            response.body = b''
        return response

    for path in ('/api/v1/{api_key}', '/api/v1/{api_key}/{path:path}', '/api/{api_key}', '/api/{api_key}/{path:path}'):
        router.add_api_route(prefix + path, commands, methods=['HEAD'], response_class=Response, include_in_schema=False)

    @router.api_route(prefix + '/api/{api_key}', methods=['POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'], include_in_schema=False)
    @router.api_route(prefix + '/api/{api_key}/{path:path}', methods=['POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'], include_in_schema=False)
    @router.api_route(prefix + '/api/v1/{api_key}', methods=['POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'], include_in_schema=False)
    @router.api_route(prefix + '/api/v1/{api_key}/{path:path}', methods=['POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'], include_in_schema=False)
    def unsupported():
        raise HTTPException(405, 'Method Not Allowed', headers={'Allow': 'GET, HEAD'})

    return router
