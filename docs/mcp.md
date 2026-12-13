# Built-in MCP server (draft)

Medusa includes an opt-in, read-only Model Context Protocol endpoint in its existing
web server. No extra process, port, or dependency is needed.

## Enable and connect

1. Stop Medusa and set `mcp_enabled = 1` in the `[General]` section of `config.ini`.
2. Restart Medusa. Set `mcp_enabled = 0` and restart to disable it again.
3. Configure your MCP client for Streamable HTTP at
   `http://localhost:8081/mcp`, or `<Medusa URL including web root>/mcp`.
4. Set the client's `Authorization` header to `Bearer <Medusa API key>`. Use the
   existing API key from Medusa's web interface configuration. Keep it private:
   this is the same key that authorizes the broader Medusa API.

Clients must support manually configured HTTP headers; automatic OAuth discovery
is not provided. Use HTTPS when connecting over a network. Browser requests must
have the same Origin as the endpoint. Behind a reverse proxy, preserve the public
Host and configure Medusa's existing trusted proxy settings for the public scheme.
Cross-origin browser clients are not supported.

## Tools

| Tool | Arguments | Result |
| --- | --- | --- |
| `library_summary` | None | Total and paused show counts |
| `list_shows` | Optional `query`, `offset` (default 0), `limit` (default 25, maximum 100) | Matching count, show metadata, and `nextOffset` |

Title filtering is case-insensitive. Shows are sorted by title, indexer, and ID.
Pagination is best-effort if the library changes between calls. Results omit local
paths, credentials, and configuration. All tools read the loaded library only;
they do not search providers, queue downloads, or modify shows.

## Transport

The initial implementation supports protocol version `2025-11-25` using the
[MCP Streamable HTTP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).
Clients initialize with their protocol version, capabilities, and client info,
then send `notifications/initialized`. Subsequent requests should include
`MCP-Protocol-Version: 2025-11-25`. Unsupported explicit versions return HTTP 400.

POST requests use `Content-Type: application/json` and
`Accept: application/json, text/event-stream`. Responses are JSON; notifications
receive an empty HTTP 202. Requests are limited to 64 KiB at the handler. The
existing HTTP server's transport body limit still applies before handler dispatch.
GET and DELETE return HTTP 405: there are no SSE streams or persistent sessions.
JSON-RPC batches, legacy HTTP+SSE, resources, prompts, and write tools are not
implemented. The server advertises only tools.
