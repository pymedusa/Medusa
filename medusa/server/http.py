"""FastAPI application factory and ASGI middleware."""
import ipaddress

from fastapi import FastAPI, HTTPException

from medusa.server.api.v2.routing import api_http_error, api_unexpected_error
from medusa.server.security import LoginRequired, login_required

from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware


def create_application(**settings):
    """Create the native application shared by all HTTP and WebSocket routers."""
    application = FastAPI(title='Medusa API', docs_url=None, redoc_url=None, openapi_url=None)
    application.state.settings = settings
    application.add_exception_handler(HTTPException, api_http_error)
    application.add_exception_handler(Exception, api_unexpected_error)
    application.add_exception_handler(LoginRequired, login_required)
    application.add_middleware(ProxyHeadersMiddleware)
    application.add_middleware(ServerHeadersMiddleware)
    application.add_middleware(CORSMiddleware, allow_origins=['*'], allow_headers=['*'],
                               allow_methods=['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
                               expose_headers=['Link', 'X-Pagination-Count', 'X-Pagination-Page',
                                               'X-Pagination-Limit', 'X-Pagination-Total'])
    if settings.get('gzip'):
        application.add_middleware(GZipMiddleware)
    return application


class ProxyHeadersMiddleware:
    """Apply the configured trusted-proxy policy before constructing requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        """Validate forwarded addresses and schemes for HTTP and WebSockets."""
        from medusa import app
        if scope['type'] in ('http', 'websocket') and app.HANDLE_REVERSE_PROXY:
            from starlette.datastructures import Headers
            headers = Headers(scope=scope)
            forwarded = headers.get('x-real-ip') or headers.get('x-forwarded-for', '').split(',')[-1].strip()
            scope = dict(scope)
            try:
                ipaddress.ip_address(forwarded)
            except ValueError:
                pass
            else:
                scope['client'] = (forwarded, 0)
            scheme = headers.get('x-scheme') or headers.get('x-forwarded-proto', '').split(',')[-1].strip()
            if scheme in ('http', 'https'):
                scope['scheme'] = {'http': 'ws', 'https': 'wss'}[scheme] if scope['type'] == 'websocket' else scheme
        await self.app(scope, receive, send)


class ServerHeadersMiddleware:
    """Attach the server version consistently to all responses."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        """Add the public version header without buffering response bodies."""
        async def send_headers(message):
            from medusa import app
            if message['type'] == 'http.response.start' and app.APP_VERSION:
                message = dict(message)
                message['headers'] = list(message['headers']) + [(b'x-medusa-server', app.APP_VERSION.encode())]
            await send(message)
        await self.app(scope, receive, send_headers)
