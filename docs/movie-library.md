# Movie library foundation

This implements the service and storage foundation for [#12491](https://github.com/pymedusa/Medusa/issues/12491),
the first milestone of [#3741](https://github.com/pymedusa/Medusa/issues/3741).
The subsequent API/UI milestone builds on these services; see
[Movie management API and screens](movie-library-api.md). Searches for downloadable
releases, scheduled tasks, client submissions, and filesystem imports remain future work.

## Identity and storage

`medusa.movies` is independent of `Series`, `Episode`, TV indexers, and TV status
codes. A movie has a stable internal UUID, a mandatory TMDB **movie** ID, and an
optional canonical IMDb title ID. Title and year are descriptive, never identity:
remakes and unrelated films with the same title must remain separate candidates.

Database version **44.20** adds `movies`, `movie_files`, `movie_downloads`, and
`movie_history`. The normal startup migration chain creates a versioned backup
before the upgrade. All new DDL and the version change share one transaction.
An interrupted migration can be retried; existing TV tables and their rows are
untouched. Follow the existing versioned-backup restoration procedure when
downgrading; this change does not add a reverse migration.

Movie records contain metadata (title, original title, year, aliases, overview,
poster reference, regional releases), library root, monitored state, and a quality
profile. An empty profile/root means unconfigured. Movies default to unmonitored.
Quality preference order is lowest to highest, with an optional cutoff drawn from
that list; values reuse `medusa.common.Quality`, without TV composite statuses.
Later automation must require a configured root and nonempty quality policy.

`MovieRepository.add` deduplicates by external identity inside a transaction.
Duplicate adds preserve existing preferences and return the existing record.
Contradictory TMDB/IMDb mappings raise `MovieIdentityConflict`, including when
each ID already belongs to a different movie. `refresh` changes only metadata
and retains a known IMDb ID if the response omits it. It rejects identity changes
and an outdated `metadata_revision` with `db.StaleRecordError`. A caller may
explicitly retry a stale refresh after reading the current record.

Repositories share the DBConnection lock and use `BEGIN IMMEDIATE` for atomic
read/modify/write operations. They have no in-memory library cache. Changes and
their history events commit or roll back together. Reference ownership is checked
inside these transactions; the repository does not change SQLite's global foreign
key setting, which is shared with TV code. Raw SQL writers must not bypass these
checks. Reads always return committed snapshots.

## Metadata service

Construct `MovieMetadataClient(access_token=..., language='en-US')`, then
`MovieLibrary(MovieRepository(), client)` after the normal database migration.
Call `client.close()` when its owner shuts down.

The credential is TMDB's **API Read Access Token**, supplied via the Authorization
header, not the v3 API key. Empty configuration fails before any request. This
service accepts explicit dependency injection without mutating TV `tmdbsimple`
globals. The movie API supplies the persisted credential through Medusa's existing
configuration handling and returns a configuration error when it is missing.
Do not store credentials in movie records, history, cache
keys, or client identity keys.

The client reuses `IndexerSession` for timeout, TLS, proxy, and user-agent behavior.
Redirects are disabled. Its bounded, process-local metadata cache holds at most
256 successful, validated responses, for 300 seconds by default. Reads do not
extend the TTL. Keys include the movie namespace, endpoint, language, and query
parameters. Each client owns its session/cache; movie requests cannot replace TV
metadata. A lock serializes requests and forced refreshes so an older request
cannot repopulate the cache after refresh. Failures are not cached; failed forced
refreshes evict the older entry. No disk or HTTP adapter cache is added.

Service operations:

| Operation | Contract |
| --- | --- |
| `library.search(title, year=None, page=1)` | One page of `MovieMetadata` candidates; never auto-select a title match. |
| `library.add(tmdb_id=..., imdb_id=..., **settings)` | Resolve selected ID(s), confirm their agreement, then persist. At least one ID is required. |
| `library.refresh(movie_id)` | Force metadata lookup outside the DB lock, then save with the captured metadata revision. |
| `repository.get(movie_id)` / `list()` | Read persisted library snapshots without network requests. |
| `repository.update_settings(...)` | Update monitored/root/quality preferences without overwriting metadata. |

IMDb resolution uses only TMDB `movie_results`, rejects ambiguity, and confirms
the IMDb ID in movie details. Empty movie results, even when TV results exist,
raise `MovieNotFound`. HTTP authentication, transport, server, and malformed-response
failures raise `MovieMetadataError` with no response body or credentials included.
HTTP 429 raises `MovieRateLimited(retry_after)` and defers subsequent network calls
on that client until the delay expires. Numeric and HTTP-date Retry-After values
are supported; missing/invalid headers use 60 seconds. There is no immediate
retry loop. Valid cache hits remain available during cooldown.

Unknown release dates remain unknown. Release evidence preserves country,
calendar date, and TMDB release type: premiere, limited theatrical, theatrical,
digital, physical, or TV. A theatrical date does **not** authorize automatic
downloads. The automation milestone must implement region/availability policy.

## Contracts for the remaining milestones

Use `movie:<internal UUID>` for cache/queue entity keys. Future artwork storage
must use a dedicated `movies/<internal UUID>/...` subtree, not the existing TV
image cache API with a numeric TMDB ID. This milestone stores poster references
only; it does not download or write artwork.

The next milestones should use these boundaries:

| Boundary | Required inputs and behavior |
| --- | --- |
| Library API and UI (#12492) | Serialize the domain explicitly, paginate library reads, expose metadata candidates and validated preferences, configure credentials, and keep TV routes compatible. |
| Release search (#12493) | A movie UUID and preferences produce candidates carrying provider identity, stable release ID/URL, protocol, title/year evidence, parsed quality, and rejection reasons. Never accept a same-title result without movie matching. |
| Client submission (#12494) | Persist a submission intent before remote work; retain a stable movie download UUID. The owning client key must identify client configuration **including server and account** without embedding secrets. A remote job ID alone is not globally unique. |
| Import (#12494) | Consume the movie UUID, tracked job identity, selected root, and a verified completed file. Resolve/canonicalize filesystem paths, enforce containment and space checks, validate the media, and stage replacement before recording success. Commit a managed file only after filesystem work succeeds. |
| Automation (#12495) | Apply monitored/availability/quality policies to missing or upgrade-eligible movies; reconcile uncertain submissions, retry failures deliberately, and stop upgrades at the configured cutoff. |

`MovieFile` records one managed file per movie. `set_file` preserves the managed
record UUID when replacing it and atomically rejects a path already assigned to
another movie. It records **verified** importer output; it neither checks media
nor moves/deletes files. Canonical path equivalence across platforms belongs to
the importer and must be enforced before calling it.

`MovieDownload` currently records submission observations only. Supported states
are `submitted`, `submission_unknown`, `downloading`, `completed`, `failed`, and
`imported`; a missing job ID requires `submission_unknown`. The future client
integration must add the persisted intent/reconciliation and conditional state
transition APIs before making submissions. An accepted request without a usable
job ID must never trigger blind resubmission. Repeated observations with the same
client/job return the existing record; this is not a state-update API.

Movie availability is derived from its managed file and metadata, independently
of monitoring. Download lifecycle will normally follow submitted → downloading →
completed → imported, with explicit failure and reconciliation paths. There is
no scheduler or state transition engine in this foundation.

Share `DBConnection`, `IndexerSession`, primitive quality codes, and standalone
path/media helpers where they do not require episode objects. Keep TV parsers,
post-processing orchestration, queue objects, history, and artwork APIs out of
the movie domain. Search/client/import adapters should translate their inputs
at these boundaries rather than manufacture episodes.

## Validation and references

Run `pytest tests/test_movie_library.py tests/test_movie_metadata.py` for real
SQLite migration/rollback, identity, persistence, refresh concurrency, and mocked
TMDB transport coverage. HTTP fixtures follow these upstream contracts:

- [TMDB application authentication](https://developer.themoviedb.org/docs/authentication-application)
- [Movie search](https://developer.themoviedb.org/reference/search-movie)
- [Movie details](https://developer.themoviedb.org/reference/movie-details)
- [Find by external ID](https://developer.themoviedb.org/reference/find-by-id)
- [Movie release dates](https://developer.themoviedb.org/reference/movie-release-dates)

Live TMDB access and download clients are not exercised by these tests.
