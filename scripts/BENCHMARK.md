# Library performance benchmark

Run from the repository root:

```sh
.venv/bin/python scripts/benchmark_library.py
```

Open `http://127.0.0.1:8083/home/`. This serves the production React bundle using
the real FastAPI handlers and SQLite schema. The isolated data directory is
`/tmp/medusa-benchmark-1000`; the regular application's library is not read or
modified. Existing unmarked directories are rejected.

The fixture contains 1,000 synthetic shows, all paused, with 20 skipped episodes
each. No application schedulers or event worker start; outbound connections are
blocked. The helper restricts HTTP actions to reads and layout preferences.
Posters are local copies of the existing placeholder JPEG, not real artwork.

With the library in Poster layout, evaluate the complete contents of
`apps/web/scripts/benchmark-library.mjs` in the browser console or browser
automation's evaluate tool. The expression returns JSON and also saves it as
`window.medusaBenchmarkResult`. It checks the full library count separately from
mounted cards/rows, and works with either synthetic or real show names. The
filter trial uses the first mounted show title and records its matching count.
Stop the backend with Ctrl-C; the same command loads the saved SQLite library
on subsequent starts. It does not decode the catalogue or rebuild episode rows.
`--shows`, `--episodes-per-show`, `--data-dir`, and `--port` are available.

Use `--reseed` to deliberately rebuild a completed benchmark after changing its
source or requested size. Startup refuses mismatched, incomplete or unsafe saved
libraries rather than silently overwriting them. `--seed-only` initializes or
validates the library and exits without serving it.

A small `benchmark-library-state.json` file stores the source identity and network
time zones. Older completed benchmarks gain this file on first reuse; that one
upgrade reads real-show fixtures one at a time to recover the time zones. Later
starts need only SQLite and the saved state. Every start still verifies paused
shows, skipped episodes and inactive workers. Benchmark startup preserves the
fixture's source show statuses and skipped future episodes.

## Observed baseline — 2026-11-28

Chrome 156 on Linux, production build, localhost, no CPU/network throttling.
Desktop viewport: 1280 × 800; narrow viewport: 390 × 844; device pixel ratio: 2.
Both use the same desktop CPU; the narrow viewport is **not a phone hardware
benchmark**. The normal development URL includes Vite/devtools overhead and was
not used for these timings.

Each interaction measures event dispatch until the expected React DOM update
and two animation frames. Filter, restore, and sort values are medians of five
trials; layout switches are single observations. These are diagnostic samples,
not statistically controlled release thresholds or a comparison with Vue.

| Operation | Desktop | Narrow viewport |
| --- | ---: | ---: |
| Filter 1,000 shows to 11 matches (`099`) | 28.3 ms | 27.6 ms |
| Clear filter / restore 1,000 posters | 287.9 ms | 226.7 ms |
| Reverse poster sort | 131.3 ms | 131.9 ms |
| Sort the Simple table by show title | 231.6 ms | 300.8 ms |
| Switch Poster → Simple table (one trial) | 485.3 ms | 564.0 ms |
| Switch Simple table → Poster (one trial) | 230.9 ms | 208.1 ms |

The 120-frame scrolling sample had no long tasks or frame intervals over 34 ms.
Median frame interval was 16.7 ms in both viewports; p95 was 33.4 ms desktop and
16.8 ms narrow. This does not establish smoothness on slower physical phones.

The initial desktop navigation's first contentful paint was 160 ms; the last
buffered largest-contentful-paint entry was 1,364 ms. FCP measures the app shell,
not readiness of the full library. The first series request returned 1,539,085
decoded bytes in 416 ms under initial concurrent loading, followed by an empty
second page in 87 ms. These are single observations with a running backend,
not cold-process startup timings.

The poster page had 10,173 DOM elements and the Simple table had 24,243. The
browser reported approximately 35 MB JS heap (coarse Chromium estimate); the
isolated backend was about 166 MiB RSS after use. Neither number is comparable
to the normal empty-library process because this fixture omits background
workers and adds 1,000 in-memory Series objects.

At this size, filtering and sampled scrolling are responsive. Restoring the
full list and switching layouts cause noticeable pauses. The next useful
optimization is rendering fewer offscreen cards/rows while preserving the
existing layout, keyboard navigation, and scroll behavior. API list projection
could also reduce the 1.54 MB response; the current collection fetches complete
series records and probes another page at exactly 1,000 records.

Raw JSON from this run is saved alongside the fixture as
`ui-performance-desktop.json` and `ui-performance-phone-viewport.json`.

## Optional real show fixture

Fetch a reviewed TVmaze fixture separately, before starting the offline server:

```sh
.venv/bin/python scripts/benchmark_fixture.py
.venv/bin/python scripts/benchmark_library.py \
  --fixture /tmp/medusa-benchmark-1000/fixtures/the-simpsons/fixture.json
```

The fetch helper defaults to **The Simpsons**, verifies its exact name and TVDB
identity (71663), and saves metadata plus actual poster and banner JPEGs outside
the checkout. It uses TVmaze's documented single-search, episodes with
`specials=1`, and images endpoints. The JSON records the source URLs, fetch time,
[TVmaze attribution and metadata license](https://www.tvmaze.com/api), original
metadata, and artwork checksums. No downloaded metadata or artwork is committed.
`--name`, `--tvdb-id`, and `--output` can explicitly select another show; a missing
real banner causes the fetch to fail rather than stretching a poster.

The fixture adds one real show **alongside** the synthetic shows. It uses native
TVmaze identity (`tvmaze83` for The Simpsons) and source episode IDs, retaining
external TVDB/IMDb identities. TVmaze's unnumbered specials occupy season zero,
ordered by source ID; regular seasons retain their source episode numbers. The
show is paused, its default episode status is skipped, and **every episode,
including future episodes and specials, is skipped**. The server still blocks
outbound connections, schedulers, download queues, and write endpoints.

Stop the running benchmark before starting the command above. Continue passing
`--fixture` on subsequent restarts; omitting it refuses to overwrite the real
show. The existing directory lock prevents concurrent reseeding. The library
report records the added show slug and episode count. At the time of this fetch,
TVmaze supplied 814 episodes, including three specials (20,814 total episodes
across 1,001 shows). These counts may change on future explicit fetches. Baseline
performance measurements above describe the original synthetic-only fixture.

Run the fixture and read-only guard checks with:

```sh
.venv/bin/python -m unittest discover -s scripts -p 'test_benchmark_*.py'
```

## Varied artwork and decoding stress test

After creating the marked benchmark directory, optionally replace the synthetic
posters with varied artwork:

```sh
.venv/bin/python scripts/benchmark_artwork.py
```

This downloads 1,000 distinct, unmodified TVmaze medium thumbnails into the
synthetic shows' local cache paths. It does not download TV episodes or change
their statuses. Source attribution, checksums, dimensions and byte counts are
recorded in `artwork-manifest.json` outside the repository. The seeder preserves
these cached images. Use fresh browser caches when comparing image workloads.

The 2026-11-28 sample contains 1,000 unique 210 × 295 JPEGs, totaling 18,940,743
bytes (18.06 MiB), versus the previous copies of a 2,149-byte placeholder. The
Simpsons fixture additionally has a 2025 × 3000 poster and a 758 × 140 banner.
These thumbnails are representative of small grid images, not 1,000 full-size
posters; original-resolution artwork can cost considerably more to decode.

On the 1280 × 800 local Chromium page, native lazy loading initially loaded 45
of 1,001 posters. With varied artwork and the extra show, the pre-TanStack-table
interaction sample had median filtering 32.1 ms, restoring posters 270.3 ms,
poster sorting 149.7 ms, and table sorting 265.6 ms. Its 120-frame scrolling
sample had no long tasks or frame intervals above 34 ms. This is a diagnostic
sample, not a controlled estimate of the image-only performance difference.

The historical image stress run changed every poster in that document to eager
loading and awaited decoding. In that run,
85 images had already loaded through earlier scrolling/interactions; the
remaining images plus decoding completed in 6,145.6 ms locally. All 1,001 decoded
successfully. There was one frame interval above 34 ms (66.7 ms maximum), and no
recorded main-thread long tasks during that interval.

The sum of width × height × 4 for these decoded images is 272,100,000 bytes
(259.5 MiB). This is an RGBA pixel-count estimate, **not measured browser/GPU
resident memory**. Reloading the document restores normal lazy loading. Raw
measurements are `ui-images-eager.json` and
`ui-performance-real-artwork-before-tables.json` in the benchmark directory.

## Live development preview

Keep the offline backend running on 8083, then start a separate Vite frontend:

```sh
MEDUSA_BACKEND_URL=http://127.0.0.1:8083 \
MEDUSA_DEV_ORIGIN=https://lake.tail3275e2.ts.net:5243 \
pnpm --filter @medusa/web dev --port 5244 --strictPort --bypass-lock
```

`--bypass-lock` permits this intentional second Vite process alongside the main
library's dev server. Only port 5244 proxies to the benchmark; the default
backend remains 8081. Tailscale HTTPS port 5243 now proxies to 5244. Both the
local preview and HTTPS URL use HMR with the protocol/host/port of their browser
URL, and include development-only TanStack tools. The write guard remains on
the benchmark backend. Production performance measurements must continue to
use 8083 directly, because Vite and devtools add development overhead.

## TanStack table baseline with artwork

After the data-table migration, a production run with the same 1,001 shows and
real artwork measured median filter 23.8 ms, restore-posters 240.5 ms, reverse
poster sort 136.7 ms, and Simple table sort 248.6 ms (five trials each). Switching
to the unpaginated library table took 506 ms in one observation. The 120-frame
scroll sample had no long tasks or frame intervals over 34 ms. The library
table still renders all rows: adopting TanStack Table alone does not virtualize
the DOM. Results are in `ui-performance-tanstack-artwork.json`.

The original show-detail implementation supported configurable pagination,
enabled by default (`SHOW_USE_PAGINATION = True`), with a default 50-episode
page. The restored TanStack episode table honors that setting. The Simpsons
has 811 regular episodes across 17 pages at that size, plus three specials in
their separate table. All 814 episode records remain loaded and skipped; page
selection limits rendered rows, not the fixture data. Season navigation selects
the page containing the requested season before scrolling to its anchor.

## Real catalogue matching the artwork

To replace the numbered synthetic shows with the actual shows pictured in the
artwork manifest, stage a separate catalogue while the current server stays up:

```sh
.venv/bin/python scripts/benchmark_catalogue.py \
  --source-dir /tmp/medusa-benchmark-1000 \
  --data-dir /tmp/medusa-benchmark-real-1000
```

The source must be a marked isolated benchmark with a completed
`artwork-manifest.json` (created by `benchmark_artwork.py`). The helper verifies
and reuses each poster, fetches the matching TVmaze show metadata and full episode
list including specials, and downloads genuine banner images where available.
A show without a TVmaze banner retains the application's normal missing-image
fallback: a poster is never relabeled or stretched into a banner.

Metadata requests are limited to two per second with transient-error/rate-limit
backoff. The fetch resumes from verified per-show JSON files and writes
`catalogue.json` atomically; an incomplete catalogue cannot be imported. Raw
metadata, source URLs, attribution, timestamps, artwork and checksums remain
outside Git. The 1,000 source IDs already include The Simpsons, so the resulting
library contains **1,000 distinct real shows**, not 1,001. Each keeps its native
TVmaze identity, title, network, plot, year and external IDs. There are no invented
episodes. Unnumbered TVmaze specials use the same season-zero mapping described
above.

When fetching finishes, stop the previous isolated server and start:

```sh
.venv/bin/python scripts/benchmark_library.py \
  --data-dir /tmp/medusa-benchmark-real-1000 \
  --catalogue /tmp/medusa-benchmark-real-1000/catalogue.json \
  --port 8083
```

`--catalogue` imports only the real catalogue; synthetic `--shows` and
`--episodes-per-show` values do not add any records. The helper verifies that its
destination is the staged catalogue directory. The original synthetic directory
is preserved as a backup. Layout, theme and pagination preferences are copied
from that isolated source; the normal installation is never used. Every real
show remains paused, every real episode is skipped, and all network, scheduler,
queue and HTTP action guards remain active. Use the same command for subsequent
restarts. The previous 1,000-synthetic-show timings are not measurements of this
larger real-episode dataset.

## Homepage layout switching and viewport rendering

`apps/web/scripts/benchmark-layouts.mjs` measures three cycles of Poster → Banner
→ Small Poster → Simple → Poster, at the top of the page. Each sample runs from
event dispatch until the target layout has rendered plus two animation frames,
with a 250 ms pause between switches. Image decoding is not included. Keep the
same dataset, viewport and dev/production mode for before/after comparisons.

Before viewport rendering, the **development** preview at 1280 × 800 with 1,001
shows measured median switches of 768 ms to Banner, 711 ms to Small Poster,
581 ms to Simple, and 332 ms to Poster (three trials per destination). Table
layouts mounted about 25,354 DOM elements; Poster mounted 10,265. The raw sample
is `ui-layout-dev-before.json` in the original benchmark directory. These dev
measurements include Vite/devtools overhead and cannot be directly compared to
the production measurements above.

With windowing enabled, `benchmark-images.mjs` measures only mounted images
(the viewport plus overscan), and reports both catalogue size and mounted image
count. It does not claim to decode the entire catalogue. The historical eager
1,001-image sample above deliberately tested a different, much larger workload.

With TanStack Virtual on the **same 1,001-show dev fixture**, the corresponding
medians were **71 ms Banner, 76 ms Small Poster, 74 ms Simple, and 49 ms Poster**.
The top-of-page document contained 627 elements for image tables, 711 for Simple,
and 459 for Poster. These are three-trial diagnostic samples, not hard latency
guarantees; image decoding is still excluded. The raw after sample is
`ui-layout-dev-windowed.json`. First-card and first-row positions, widths, heights
and backgrounds matched the pre-windowing measurements in all four layouts.

Groups above 100 shows render nearby rows using TanStack Virtual and window
scrolling; smaller groups render normally. Table sorting/filtering still uses
TanStack Table over all records. There is no new library pagination. Each table
reports the full row count and actual row indices; poster articles carry their
position in the full set. Browser checks cover all layouts reaching the last
show, filtering/restoring, table sorting, responsive poster sizes, and native Tab
navigation across a rendered boundary.

The completed real catalogue contains **1,000 shows and 164,054 real episodes**,
with 1,000 matching posters and 409 genuine banners. All shows are paused and all
episodes skipped; missing banners display the show's full title. Source episode
IDs were checked against SQLite. The old synthetic directory remains available
for reproducible comparisons. Import-only metadata is released before serving
so it does not remain in the benchmark process alongside the application data.

A follow-up dev sample after switching to the actual 1,000-show catalogue measured
medians of 55 ms Banner, 44 ms Small Poster, 74 ms Simple, and 33 ms Poster. This
uses different titles, metadata and banner availability, so the controlled
comparison remains the old-fixture before/after pair above. Its raw sample is
`ui-layout-dev-windowed.json` in the real catalogue directory. The mounted-image
check decoded all 20 already-loaded posters successfully; that warm-cache check
is not a full-catalogue download benchmark.

Validation: 71 frontend unit tests, 32 browser checks, eight benchmark helper
checks, strict lint, formatting, typecheck, one-component-per-file checks, and
production build passed. Three prefix-only browser checks were skipped because
no prefixed backend was running. A menu-badge contrast failure found by the full
browser run was corrected and all three affected accessibility checks passed on
rerun. The live HTTPS preview still serves Vite HMR and development tools.

### Additional genuine banners from TheTVDB

TVmaze does not carry banners for every show. The real catalogue can fill those
specific gaps from TheTVDB without enabling network access in the application:

```sh
.venv/bin/python scripts/benchmark_banners.py \
  --data-dir /tmp/medusa-benchmark-real-1000
```

This helper only considers shows without a banner. It follows each show's
existing external TVDB ID to a public page, verifies that page's series ID, and
accepts only links explicitly identified by that page as series banners. It does
not guess image filenames, use credentials, scrape authenticated pages, download
episodes, or invoke application jobs. Existing TVmaze artwork stays unchanged.

Two bounded workers share limits of one request per second for the website and
one per second for the artwork CDN, including redirects. Transient failures back
off and respect `Retry-After`. Artwork is limited to 2 MiB per response and must
be a genuine JPEG with a wide banner aspect ratio. Original bytes are preserved;
posters/backgrounds are never cropped or stretched into banners. At most three
source gallery candidates are tried per show.

Verified images and updated per-show records are published atomically, so the
running server can serve them immediately. A browser refresh clears previously
failed image state. No backend restart is required. Each new record includes its
provider, external ID, public source page, actual image URL, dimensions, checksum,
fetch time and source-rights notice. Attribution/evidence and the resumable
`banner-enrichment-report.json` remain inside the isolated data directory, outside
Git. `catalogue.json` records the resulting total. Rerunning skips existing banners
and completed empty galleries; `--retry-missing` explicitly rechecks empty ones.

## Banner layout and show-page regressions

Banner, Small Poster, and Simple views use TanStack Table with explicit column
sizes and a fixed table layout. TanStack Virtual still limits mounted rows;
scrolling new next/previous episode values into view cannot redistribute column
widths. Banner mode keeps the table at its declared total width, with a 350px
banner inside a 362px column including cell padding/borders. Narrow screens
scroll the table horizontally rather than shrinking banners inside empty wide
cells. Network logos use a 54 × 27px box with `object-fit: contain` in every view.

When genuine banner artwork is unavailable, the library uses the original wide
Medusa banner placeholder with a readable show name. It does not substitute a
portrait poster. Missing banners on show-detail pages leave no empty box.
The summary panel restores the original 10px inset, background and compact,
unstriped metadata rows. Missing, malformed, duplicate and unknown show slugs
return an actual HTTP 404 for direct show-document requests, and TanStack Router
renders the not-found page during client navigation; API 500s remain errors.

Validation after these fixes: 86 frontend unit tests, 61 browser tests, strict
lint, formatting, typecheck, the single-component-file check, and production
build pass. Three prefix-only browser checks were skipped (no prefixed runtime).
The backend suite passed 1,675 tests with one expected failure; prefix/auth and
404 semantics are also covered by its focused tests. The offline benchmark's
extra action restrictions intentionally continue to return 403 for its blocked
manual-search/rename document paths. The 404 browser checks for those paths use
the normal application's production/dev servers.

#### Verified banner coverage — 2026-11-28

The completed enrichment provides **990 genuine banners for 1,000 real shows**:
409 existing TVmaze banners were retained and 581 matching TheTVDB banners were
added. All 1,000 poster checksums and all 990 banner checksums/dimensions passed
validation. Each TVDB banner's native TVmaze filename, external TVDB identity and
verified source-gallery link were checked. A final resume classified known 404
lookups from their recorded evidence without requesting those pages repeatedly;
no transient fetch failures remain.

Ten shows remain without verified banners from these sources:

| Reason | Shows |
| --- | --- |
| No external TVDB ID in the source metadata (5) | The Daily Show with Jon Stewart; Spartacus: Gods of the Arena; Justice League Unlimited; Hitler the Junkie; Naked and Afraid: Uncensored |
| Supplied TVDB ID resolves to a missing page, HTTP 404 (3) | Mr. Selfridge; Switched at Birth; The Nine Lives of Chloe King |
| Verified TVDB page has no series-banner gallery images (2) | Hair Jacked; My Crazy Love |

No replacement identities or artwork were guessed for these gaps. The complete
outside-Git audit is `banner-coverage-validation.json` in the real benchmark data
directory; per-show source evidence is in `banner-enrichment/`. Validation also
confirmed that every source episode ID still matches SQLite, all 1,000 shows are
paused with default skipped status, all 164,054 episodes are skipped with no
media files, and all scheduler/job queues remain disabled/empty. The live cache
was updated without restarting the server; refresh an existing browser page to
retry previously missing images.
