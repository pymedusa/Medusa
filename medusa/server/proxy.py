"""Forwarded headers from permission-protected local Unix socket proxies."""
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware


class UnixSocketProxyHeadersMiddleware:
    """Trust local socket peers without widening trust for TCP connections.

    Uvicorn supplies no client address for Unix domain sockets. TCP proxy trust
    remains configured on Uvicorn itself; this wrapper only handles Unix peers.
    """

    def __init__(self, app):
        self.app = app
        self.local_proxy = ProxyHeadersMiddleware(app, trusted_hosts='*')

    async def __call__(self, scope, receive, send):
        if scope['type'] in ('http', 'websocket') and scope.get('client') is None:
            await self.local_proxy(scope, receive, send)
        else:
            await self.app(scope, receive, send)
