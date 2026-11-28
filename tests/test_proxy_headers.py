"""Unix proxy handling must not broaden TCP forwarded-header trust."""
import pytest

from medusa.server.proxy import UnixSocketProxyHeadersMiddleware


@pytest.mark.anyio
@pytest.mark.parametrize('scope_type,client,scheme', [
    ('http', None, 'https'),
    ('websocket', None, 'wss'),
    ('http', ('203.0.113.1', 1234), 'http'),
])
async def test_forwarded_headers_only_for_unix_peers(scope_type, client, scheme):
    observed = {}

    async def endpoint(scope, receive, send):
        observed.update(scope)

    scope = {
        'type': scope_type, 'scheme': 'http', 'client': client,
        'headers': [(b'x-forwarded-proto', b'https'), (b'x-forwarded-for', b'198.51.100.1')],
    }
    await UnixSocketProxyHeadersMiddleware(endpoint)(scope, None, None)
    assert observed['scheme'] == scheme
    assert observed['client'] == (('198.51.100.1', 0) if client is None else client)
