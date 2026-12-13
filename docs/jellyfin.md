# Jellyfin library updates

In **Config > Notifications > Jellyfin**, enable library updates, enter the server
URL and an API key created in Jellyfin's **Dashboard > API Keys**, then select
**Test Jellyfin connection**. Settings save automatically. Emby has separate
settings and can remain enabled at the same time.

URLs may include HTTPS and a reverse-proxy base path, for example
`https://media.example.org/jellyfin`. A bare `host:8096` uses HTTP. Use the final
server URL: redirects are reported as errors. Keep API keys out of the URL.
HTTPS uses Medusa's certificate-verification and CA-bundle settings.

The test sends an authenticated `GET /System/Info` using
`Authorization: MediaBrowser Client="Medusa", Token="…"`. It does not send a
notification or start a scan. It reports the server version, rejected credentials
or permissions, unavailable endpoints, malformed responses, and connection/TLS
failures. It tests the current form values without falling back to saved keys.

After a file is successfully post-processed and its episode changes are saved,
Medusa requests `POST /Library/Refresh`. This scans all configured Jellyfin
libraries, including new series. It does not require TVDB IDs or identical mount
paths in Medusa and Jellyfin. Jellyfin must already have access to the destination
library through its own library configuration. An accepted scan request does not
mean the asynchronous scan has finished. A refresh failure is logged and does not
undo the imported file; later imports can request another scan.

Configuration is persisted independently in `config.ini`:

```ini
[Jellyfin]
use_jellyfin = 1
jellyfin_host = https://media.example.org/jellyfin
jellyfin_apikey = YOUR_API_KEY
```

The current API exposes these settings as `notifiers.jellyfin` with `enabled`,
`host`, and `apiKey` fields through `PATCH /api/v2/config/main`, and as `jellyfin`
through `GET /api/v2/config/notifiers`. The legacy notification form leaves these
settings untouched. Authenticated clients can also call:

- `POST /api/v2/notifications/jellyfin/test` with JSON `{"host":"…","apiKey":"…"}`:
  returns `success` and `message`, without changing settings.
- `POST /api/v2/notifications/jellyfin/update`: uses saved settings; returns 201
  when accepted, 400 when disabled, or 502 on failure.

## Compatibility verification

Checked on 2026-12-05 against Jellyfin's latest stable release,
[12.4](https://github.com/jellyfin/jellyfin/releases/tag/v12.4), reporting server
version **12.4.0**. The implementation was checked against that release's
[authentication parser](https://github.com/jellyfin/jellyfin/blob/v12.4/Jellyfin.Server.Implementations/Security/AuthorizationContext.cs),
[system controller](https://github.com/jellyfin/jellyfin/blob/v12.4/Jellyfin.Api/Controllers/SystemController.cs),
and [library controller](https://github.com/jellyfin/jellyfin/blob/v12.4/Jellyfin.Api/Controllers/LibraryController.cs).
It works with `EnableLegacyAuthorization` disabled; it does not depend on
`X-MediaBrowser-Token`, `/emby` routes, or the notifications plugin.

Live Docker checks used:

- `jellyfin/jellyfin:12.4`, digest
  `sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771`.
  Connection and refresh succeeded over HTTP and certificate-verified HTTPS
  behind Caddy at `/jellyfin`. Invalid keys were rejected. A generated one-second
  test video was discovered as an episode after a refresh. The former Emby
  connection test failed against this server with HTTP 404, reproducing the
  compatibility limitation.
- `emby/embyserver:latest`, server **4.10.3.0**, digest
  `sha256:b5c1a00316672f54d91fbc96b8e5376d6a06590ddf728fcb7dd59976bbf8bab5`.
  The existing test notification and both unfiltered and TVDB-specific library
  updates succeeded; an invalid key was rejected. Emby implementation and
  configuration remain unchanged.

These are Linux container checks, not a claim of testing every older server
version or native Windows/macOS installation. Ordinary automated tests mock only
HTTP transport and cover HTTPS/base paths, credentials, disabled settings,
unsupported endpoints, redirects, invalid JSON, connection failures, retry,
configuration persistence, and successful/failed post-processing.

## Repeat the live tests

Use disposable servers: these tests send Emby test notifications and start real
library scans. Start the pinned images, complete each setup wizard, and create
test API keys. Put Jellyfin behind an HTTPS reverse proxy with a `/jellyfin` path
that strips that prefix before forwarding to port 8096. Use a trusted certificate
or supply the test proxy's CA certificate. For example, Caddy can use:

```caddyfile
https://localhost {
    tls internal
    handle_path /jellyfin/* {
        reverse_proxy jellyfin:8096
    }
}
```

Create a private JSON file outside the repository:

```json
{
  "caBundle": "/path/to/test-ca.crt",
  "jellyfin": {
    "host": "http://127.0.0.1:8096",
    "httpsHost": "https://localhost:8443/jellyfin",
    "apiKey": "YOUR_JELLYFIN_TEST_KEY",
    "version": "12.4.0"
  },
  "emby": {
    "host": "127.0.0.1:8097",
    "apiKey": "YOUR_EMBY_TEST_KEY"
  }
}
```

With the repository test dependencies installed, run:

```sh
MEDUSA_MEDIA_SERVER_TEST_CONFIG=/path/to/private-settings.json \
  pytest tests/notifiers/test_media_servers_live.py -q
```

Without that environment variable the four live tests skip. They exercise real
notifier HTTP clients, including the post-processing completion path with
temporary files and isolated parsing/database dependencies. Remove the test
containers, their volumes, and the private settings file when finished.
