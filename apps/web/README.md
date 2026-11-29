# Medusa web interface

React and TypeScript render the existing Medusa interface. FastAPI serves the production build from `static/web`; both themes retain their existing images and fonts. Keep public paths, query parameters, settings hash tabs, and layout compatible when changing components.

From the repository root, with Node and pnpm versions in `mise.toml`:

```sh
pnpm install --frozen-lockfile
pnpm build
pnpm check
```

Run Medusa normally with `python start.py`. Production assets are committed so source and packaged installations do not require Node. Rebuild and commit `static/web` whenever frontend code changes.

For frontend development, run Medusa on port 8081, then `pnpm dev`. TanStack Devtools appear only in this development server, with Query, Router, and Form panels. The live DB collection is inspectable through its `shows` query; the installed DB release has no dedicated published inspector. Production builds exclude the devtools component and its panels. The Vite server proxies API, authentication, legacy web actions, images, and WebSocket requests to Medusa. Use the production build to check installations with `web_root` configured.

The application uses TanStack Router for original URLs such as `/home/displayShow?showslug=tvdb123`, Query for server state, DB for the live show collection, Form for editable forms, and Table for tabular results. Each component lives in its own file. Browser sessions obtain an API token in memory; the existing signed-cookie authentication and API contracts remain unchanged. WebSocket updates invalidate cached data, including the DB collection.

Hey API generates the internal TypeScript client in `src/generated` from the checked-in FastAPI `openapi.json`. It includes request/response/error types, Fetch SDK functions, and TanStack Query options and named query-key factories for the documented API v2 operations. No separate npm package or running server is needed. Regenerate from the repository root after changing backend contracts:

```sh
# Use the Python environment with Medusa's requirements installed.
python scripts/export_openapi.py --output apps/web/openapi.json
pnpm --filter @medusa/web generate:api
pnpm check
```

Commit the schema, generated sources, and rebuilt `static/web` together. CI re-exports the schema and regenerates the client to detect drift. Do not hand-edit generated files. The version-specific `.pnpmfile.cjs` hook gives Hey API its required TypeScript 6 JavaScript compiler API; application type-checking still uses TypeScript 7.

`src/lib/generated-client-config.ts` configures the generated client before its first request. It shares the existing in-memory session token, handles `web_root`, sends Bearer credentials only in the authorization header, and preserves `ApiError` status/message and documented error fields. SDK results retain response headers for pagination. The footer's `useStatistics` hook now uses generated options; the other existing hooks still use the handwritten transport and can migrate separately.

Use the generated options with native TanStack hooks, keeping named parameters in the options object:

```tsx
import { useMutation, useQuery } from "@tanstack/react-query";
import { getSeriesListOptions, updateSeriesMutation } from "./generated/@tanstack/react-query.gen";

const shows = useQuery(getSeriesListOptions({ query: { page: 1, limit: 100, paused: true } }));
const update = useMutation(updateSeriesMutation());
// In an event handler:
update.mutate({ path: { series_slug: "tvdb123" }, body: { config: { paused: true } } });
```

Keep invalidation, optimistic updates, and pagination policy in application hooks. Generated queries use their own object keys; invalidate them with their generated key factories (for example, `getSeriesListQueryKey()`), not handwritten string prefixes. Infinite-query helpers are deliberately disabled because pagination contracts vary by resource. Dynamic provider payloads and field projections retain their documented broad types; do not replace them with guessed shapes.

Checks include Oxfmt, Oxlint with React Doctor, TypeScript, Vitest, a component-file check, and the production build. The lint configuration omits identity-allocation hints for inline JSX props and SSR-only rules for this client application; correctness, hooks, query, and accessibility rules remain enabled.

`pnpm --filter @medusa/web test:coverage` runs the unit suite with V8 coverage and verifies that tests execute every exported React component. This gate is also part of `pnpm check`; importing a component without rendering it does not satisfy the check. The HTML report is in `apps/web/coverage`. Component execution coverage does not imply complete branch coverage; tests should assert meaningful behavior and interactions.

Run browser tests against an empty local Medusa instance:

```sh
pnpm --filter @medusa/web exec playwright install chromium
pnpm --filter @medusa/web test:e2e
```

`MEDUSA_TEST_URL` selects the test instance (default `http://127.0.0.1:8081`). To also test prefix handling and the light theme, run a second instance on 8082 with `web_root = /medusa` and `[GUI] theme_name = light`, then set `MEDUSA_PREFIX_TEST_URL=http://127.0.0.1:8082`. Tests use read-only requests or mocked writes. Capture matched desktop/tablet/phone evidence with `node scripts/capture.mjs` from this directory after both instances are running.

TanStack DB is pinned to `1.0.0-rc.1.6`; review its migration notes when updating that prerelease dependency.

To serve development behind an HTTPS reverse proxy, set `MEDUSA_DEV_ORIGIN` to its external origin and use a fixed port, for example `MEDUSA_DEV_ORIGIN=https://host.example:5241 pnpm --filter @medusa/web dev --port 5242 --strictPort`. Proxy that origin to `http://127.0.0.1:5242`; Vite permits only the configured hostname and uses the external secure WebSocket endpoint for HMR. Query/Router/Form panels use the in-page event bus, with no separate devtools server port required.
