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
`window.medusaBenchmarkResult`. It verifies the 1,000 synthetic titles before
interacting. Stop the backend with Ctrl-C; the same command can reuse its marked
directory. `--shows`, `--episodes-per-show`, `--data-dir`, and `--port` are available.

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
