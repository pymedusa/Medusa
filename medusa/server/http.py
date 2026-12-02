"""Application setup and compatibility bridge for legacy pages and API v1.

API v2 uses native APIRouter operations and does not enter this dispatcher.
Static assets are mounted as Starlette applications.
"""
import asyncio
import inspect
import ipaddress
import json
import logging
import re
import sys
import time
from functools import wraps
from http import HTTPStatus
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, HTTPException, Request

from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import Response

_MISSING = object()


class HTTPError(Exception):
    """HTTP failure with the status and message expected by API handlers."""

    def __init__(self, status_code, log_message=None, reason=None):
        self.status_code = status_code
        self.log_message = log_message
        self.reason = reason or HTTPStatus(status_code).phrase
        super().__init__(log_message or self.reason)


def url_concat(url, args):
    """Append encoded query parameters to a URL."""
    return url + ('&' if '?' in url else '?') + urlencode(args, doseq=True)


def authenticated(method):
    """Require a signed session before invoking a web controller."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        if not self.get_current_user():
            if self.request.method in ('GET', 'HEAD'):
                self.redirect(url_concat(self.settings['login_url'], {'next': self.request.uri}))
                return
            raise HTTPError(403)
        return method(self, *args, **kwargs)
    return wrapped


class RequestHandler:
    """Request-local state shared by the API and legacy page controllers."""

    def __init__(self, application, request, **kwargs):
        self.application = application
        self.settings = application.settings
        self.request = request
        self._headers = {}
        self._cookies = []
        self._status_code = 200
        self._write_buffer = []
        self._finished = False
        self._headers_written = False
        self.set_default_headers()
        self.initialize(**kwargs)

    def initialize(self, **kwargs):
        """Initialize route-specific handler options."""
        pass

    def set_default_headers(self):
        """Set response headers before dispatch."""
        pass

    def prepare(self):
        """Prepare request state before executing the HTTP method."""
        pass

    def get_current_user(self):
        """Return the authenticated user, if any."""
        return None

    @property
    def current_user(self):
        """Return the current authenticated user."""
        return self.get_current_user()

    def get_arguments(self, name, strip=True):
        """Decode all values of a query or form argument."""
        return [v.decode('utf-8').strip() if strip else v.decode('utf-8')
                for v in self.request.arguments.get(name, [])]

    def get_argument(self, name, default=_MISSING, strip=True):
        """Read the last argument value or its default."""
        values = self.get_arguments(name, strip)
        if values:
            return values[-1]
        if default is _MISSING:
            raise HTTPError(400, 'Missing argument: ' + name)
        return default

    def get_query_argument(self, name, default=_MISSING, strip=True):
        """Read an argument from the query string only."""
        values = self.request.query_arguments.get(name, [])
        if values:
            value = values[-1].decode('utf-8')
            return value.strip() if strip else value
        if default is _MISSING:
            raise HTTPError(400, 'Missing argument: ' + name)
        return default

    def set_header(self, name, value):
        """Set a response header using its case-insensitive name."""
        self._headers[name.lower()] = value.decode() if isinstance(value, bytes) else str(value)

    add_header = set_header

    def clear_header(self, name):
        """Remove a response header."""
        self._headers.pop(name.lower(), None)

    def set_status(self, status, reason=None):
        """Set the response status code."""
        self._status_code = status

    def get_status(self):
        """Return the response status code."""
        return self._status_code

    def write(self, chunk):
        """Append bytes, text or a JSON object to the response."""
        if isinstance(chunk, dict):
            self.set_header('Content-Type', 'application/json; charset=UTF-8')
            chunk = json.dumps(chunk)
        if isinstance(chunk, str):
            chunk = chunk.encode('utf-8')
        self._write_buffer.append(chunk)

    def finish(self, chunk=None):
        """Finish the response with optional content."""
        if chunk is not None:
            self.write(chunk)
        self._finished = True

    def redirect(self, url, permanent=False, status=None):
        """Return an HTTP redirect."""
        self.set_status(status or (301 if permanent else 302))
        self.set_header('Location', url)
        self.finish()

    def _session_connection(self):
        return SimpleNamespace(app=self.application, cookies=self.request.cookies)

    def _serializer(self):
        from medusa.server.security import session_signer
        return session_signer(self._session_connection())

    def get_secure_cookie(self, name, max_age_days=31):
        """Read the same signed session used by FastAPI dependencies."""
        from medusa.server.security import read_session
        return read_session(self._session_connection(), name, max_age_days)

    def set_secure_cookie(self, name, value, expires_days=30, **kwargs):
        """Issue a signed, HTTP-only session cookie."""
        value = value.decode() if isinstance(value, bytes) else value
        response = Response()
        response.set_cookie(name, self._serializer().dumps({'name': name, 'value': value}),
                            max_age=None if expires_days is None else int(expires_days * 86400),
                            httponly=True, secure=self.request.protocol == 'https', samesite='lax', **kwargs)
        self._cookies.extend(h for h in response.raw_headers if h[0] == b'set-cookie')

    def clear_cookie(self, name):
        """Expire a session cookie."""
        response = Response()
        response.delete_cookie(name)
        self._cookies.extend(h for h in response.raw_headers if h[0] == b'set-cookie')

    def write_error(self, status_code, **kwargs):
        """Write a public error response."""
        self.finish(HTTPStatus(status_code).phrase)

    def log_exception(self, typ, value, tb):
        """Log unexpected failures without exposing them to the client."""
        if not isinstance(value, HTTPError):
            logging.getLogger(__name__).error('Request failed', exc_info=(typ, value, tb))

    def _request_summary(self):
        return '{} {} ({})'.format(self.request.method, self.request.uri, self.request.remote_ip)

    def _unsupported(self, *args, **kwargs):
        raise HTTPError(405)

    get = post = put = patch = delete = options = _unsupported

    def head(self, *args, **kwargs):
        """Reuse GET handling while the transport suppresses the body."""
        return self.get(*args, **kwargs)


class RedirectHandler(RequestHandler):
    """Redirect a legacy route to its configured destination."""

    def initialize(self, url):
        """Initialize route-specific handler options."""
        self.url = url

    def get(self, *args, **kwargs):
        """Prepare the response for a GET request."""
        self.redirect(self.url, permanent=True)


class url:  # noqa: N801
    """Store an ordered regex route and its handler options."""

    def __init__(self, pattern, handler, kwargs=None, name=None):
        self.regex = re.compile(pattern)
        self.handler_class = handler
        self.kwargs = kwargs or {}
        self.name = name


class route:  # noqa: N801
    """Register legacy page controllers without mutating the route prefix."""

    _routes = []

    def __init__(self, pattern, name=None):
        self.pattern, self.name = pattern, name

    def __call__(self, handler):
        """Register the decorated handler class."""
        self._routes.append(url(self.pattern, handler, name=self.name))
        return handler

    @classmethod
    def get_routes(cls):
        """Return the registered page routes."""
        return cls._routes


class Application(FastAPI):
    """FastAPI application with an isolated fallback for legacy controllers."""

    def __init__(self, handlers=(), **settings):
        super().__init__(title='Medusa API', docs_url=None, redoc_url=None, openapi_url=None)
        from medusa.server.api.v2.routing import api_http_error, api_unexpected_error
        self.add_exception_handler(HTTPException, api_http_error)
        self.add_exception_handler(Exception, api_unexpected_error)
        from medusa.server.security import LoginRequired, login_required
        self.add_exception_handler(LoginRequired, login_required)
        self.add_middleware(ProxyHeadersMiddleware)
        self.add_middleware(ServerHeadersMiddleware)
        self.add_middleware(CORSMiddleware, allow_origins=['*'],
                            allow_methods=['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
                            allow_headers=['*'], expose_headers=['Link', 'X-Pagination-Count', 'X-Pagination-Page',
                                                                 'X-Pagination-Limit', 'X-Pagination-Total'])
        self.settings = settings
        self.handler_routes = []
        self.add_handlers('.*', handlers)
        if settings.get('gzip'):
            self.add_middleware(GZipMiddleware)

    def add_handlers(self, host, handlers):
        """Append routes, preserving the original registration precedence."""
        routes = [item if isinstance(item, url) else url(*item) for item in handlers]
        if routes and not self.handler_routes:
            self.add_api_route('/{path:path}', self.dispatch,
                               methods=['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
                               include_in_schema=False)
        self.handler_routes.extend(routes)
        return routes

    async def dispatch(self, request: Request):
        """Translate an ASGI request into a request-local domain handler."""
        body = await request.body()
        query = parse_qs(request.url.query, keep_blank_values=True)
        arguments = {k: list(v) for k, v in query.items()}
        if request.headers.get('content-type', '').split(';')[0] == 'application/x-www-form-urlencoded':
            for key, values in parse_qs(body.decode('utf-8'), keep_blank_values=True).items():
                arguments.setdefault(key, []).extend(values)
        started = time.monotonic()
        facade = SimpleNamespace(
            method=request.method, path=request.url.path, query=request.url.query,
            uri=request.url.path + ('?' + request.url.query if request.url.query else ''),
            headers=request.headers, body=body, cookies=request.cookies,
            protocol=request.url.scheme, host=request.headers.get('host', ''),
            remote_ip=request.client.host if request.client else '',
            arguments={k: [v.encode() for v in values] for k, values in arguments.items()},
            query_arguments={k: [v.encode() for v in values] for k, values in query.items()},
            request_time=lambda: time.monotonic() - started)
        for rule in self.handler_routes:
            match = rule.regex.fullmatch(request.url.path)
            if match:
                handler = rule.handler_class(self, facade, **rule.kwargs)
                args = () if rule.regex.groupindex else match.groups()
                kwargs = match.groupdict() if rule.regex.groupindex else {}
                try:
                    await asyncio.to_thread(handler.prepare)
                    if not handler._finished:
                        method = getattr(handler, request.method.lower(), handler._unsupported)
                        result = await asyncio.to_thread(method, *args, **kwargs)
                        if inspect.isawaitable(result):
                            result = await result
                        if not handler._finished and result is not None:
                            handler.finish(result)
                except Exception as error:
                    handler.log_exception(*sys.exc_info())
                    handler._write_buffer.clear()
                    handler.set_status(error.status_code if isinstance(error, HTTPError) else 500)
                    handler.write_error(handler.get_status(), exc_info=sys.exc_info())
                content = b''.join(handler._write_buffer)
                if handler.get_status() in (204, 304):
                    content = b''
                response = Response(content, status_code=handler.get_status(),
                                    headers=handler._headers, media_type='text/html')
                response.raw_headers.extend(handler._cookies)
                if request.method == 'HEAD':
                    response.body = b''
                return response
        return Response('Not Found', status_code=404)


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
    """Attach the server version consistently to native and legacy responses."""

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
