# coding=utf-8
"""Opt-in, read-only MCP endpoint hosted by the Medusa web server."""

import hmac
import json

from medusa import app
from medusa.common import VERSION

from tornado.web import HTTPError, RequestHandler

PROTOCOL_VERSION = '2025-11-25'
TOOLS = [
    {
        'name': 'library_summary',
        'description': 'Count shows in the Medusa library, including paused shows.',
        'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'annotations': {'readOnlyHint': True, 'openWorldHint': False},
    },
    {
        'name': 'list_shows',
        'description': 'List library shows, optionally filtering by title. Offset pagination is best-effort while the library changes.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'maxLength': 200},
                'offset': {'type': 'integer', 'minimum': 0, 'default': 0},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 25},
            },
            'additionalProperties': False,
        },
        'annotations': {'readOnlyHint': True, 'openWorldHint': False},
    },
]


def call_tool(name, arguments):
    """Read a bounded public view of the in-memory library."""
    if not isinstance(arguments, dict):
        raise ValueError('arguments must be an object')
    shows = list(app.showList)
    if name == 'library_summary':
        if arguments:
            raise ValueError('library_summary takes no arguments')
        return {'shows': len(shows), 'paused': sum(bool(show.paused) for show in shows)}
    if name != 'list_shows':
        raise ValueError('Unknown tool')
    if set(arguments) - {'query', 'offset', 'limit'}:
        raise ValueError('Unknown argument')
    query = arguments.get('query', '')
    offset = arguments.get('offset', 0)
    limit = arguments.get('limit', 25)
    if not isinstance(query, str) or len(query) > 200:
        raise ValueError('query must be a string of at most 200 characters')
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('offset must be nonnegative and limit must be between 1 and 100')
    shows = sorted((show for show in shows if query.casefold() in show.name.casefold()),
                   key=lambda show: (show.name.casefold(), show.indexer, show.series_id))
    return {
        'total': len(shows),
        'nextOffset': offset + limit if offset + limit < len(shows) else None,
        'shows': [
            {'indexer': show.indexer, 'id': show.series_id, 'name': show.name,
             'status': show.status, 'network': show.network, 'paused': bool(show.paused)}
            for show in shows[offset:offset + limit]
        ],
    }


class MCPHandler(RequestHandler):
    """Serve stateless MCP JSON responses; no SSE or session storage is needed."""

    def set_default_headers(self):
        """Prevent caching even when Tornado resets headers for an error."""
        self.set_header('Cache-Control', 'no-store')

    def write_error(self, status_code, **kwargs):
        """Keep HTTP errors generic even when the web server uses debug mode."""
        if status_code == 401:
            self.set_header('WWW-Authenticate', 'Bearer')
        if status_code == 405:
            self.set_header('Allow', 'POST')
        self.finish({'error': self._reason})

    def prepare(self):
        """Require explicit opt-in, same-origin requests, and an API key."""
        if not app.MCP_ENABLED:
            raise HTTPError(404)
        origin = self.request.headers.get('Origin')
        if origin is not None and origin != '{}://{}'.format(self.request.protocol, self.request.host):
            raise HTTPError(403)
        authorization = self.request.headers.get('Authorization', '').split(' ', 1)
        if (not app.API_KEY or len(authorization) != 2 or authorization[0].lower() != 'bearer'
                or not hmac.compare_digest(authorization[1].encode('utf-8'), app.API_KEY.encode('utf-8'))):
            self.set_header('WWW-Authenticate', 'Bearer')
            raise HTTPError(401)
        version = self.request.headers.get('MCP-Protocol-Version')
        if version is not None and version != PROTOCOL_VERSION:
            raise HTTPError(400, reason='Unsupported MCP protocol version')

    def get(self):
        """Indicate that server-initiated SSE streams are not supported."""
        self.set_header('Allow', 'POST')
        raise HTTPError(405)

    def post(self):
        """Dispatch a single JSON-RPC request or accept a notification."""
        if len(self.request.body) > 65536:
            raise HTTPError(413)
        if self.request.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            raise HTTPError(415)
        accept = self.request.headers.get('Accept', '')
        if 'application/json' not in accept or 'text/event-stream' not in accept:
            raise HTTPError(406)
        try:
            message = json.loads(self.request.body)
        except (ValueError, UnicodeDecodeError):
            self._error(None, -32700, 'Parse error')
            return
        if (not isinstance(message, dict) or message.get('jsonrpc') != '2.0'
                or not isinstance(message.get('method'), str)
                or ('id' in message and type(message['id']) not in (str, int))):
            self._error(None, -32600, 'Invalid request')
            return
        request_id = message.get('id')
        params = message.get('params', {})
        if not isinstance(params, dict):
            if 'id' not in message:
                raise HTTPError(400)
            self._error(request_id, -32602, 'params must be an object')
            return
        if 'id' not in message:
            self.set_status(202)
            self.finish()
            return
        method = message['method']
        if method == 'initialize':
            if (not isinstance(params.get('protocolVersion'), str)
                    or not isinstance(params.get('capabilities'), dict)
                    or not isinstance(params.get('clientInfo'), dict)):
                self._error(request_id, -32602, 'Invalid initialization parameters')
                return
            result = {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'medusa', 'version': VERSION}}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': TOOLS}
        elif method == 'tools/call':
            try:
                data = call_tool(params.get('name'), params.get('arguments', {}))
            except ValueError as error:
                self._error(request_id, -32602, str(error))
                return
            result = {'content': [{'type': 'text', 'text': json.dumps(data)}], 'structuredContent': data, 'isError': False}
        else:
            self._error(request_id, -32601, 'Method not found')
            return
        self.finish({'jsonrpc': '2.0', 'id': request_id, 'result': result})

    def _error(self, request_id, code, message):
        self.finish({'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}})
