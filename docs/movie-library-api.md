# Movie management API and screens

Milestone [#12492](https://github.com/pymedusa/Medusa/issues/12492) exposes the
[movie foundation](movie-library.md) through Medusa's existing API authentication
and Vue application. This change is stacked above the foundation PR #12496.

Use **Movies** in the main navigation to open the library. **Add a movie** searches
TMDB by title and optional year. Select a specific result, choose an existing
absolute folder on the server, and set monitoring and allowed qualities before
adding it. A duplicate add returns HTTP 409 and leaves the existing preferences
unchanged. Title/year matches are never silently selected.

Open a movie to edit its preferences, view its poster, regional release evidence,
managed file quality, and observed download states, or refresh metadata. Refresh
does not overwrite unsaved preferences in the form. The confirmation for
**Remove from library** explicitly keeps files. Removal deletes the movie's DB
records in one transaction and refuses active/untracked downloads. File deletion
is not available in this milestone.

## Metadata configuration

The Movie metadata settings disclosure accepts a TMDB **API Read Access Token**.
The API never returns the saved credential. Saving a blank token explicitly clears
it. Configuration persists as `General.movie_tmdb_token` using the application's
existing encryption setting; loading uses its existing decryption and log
censorship helper. Failed writes restore the previous in-memory token. This is
independent of TV metadata credentials.

The API shares one metadata client across requests, including its bounded cache
and Retry-After cooldown. Credential changes close and invalidate that client
under the same lock used for metadata operations. Request-body logging is disabled
for the credential endpoint. No external request is made when configuration is
missing or input is invalid.

## Endpoints

All paths below are under `<web-root>/api/v2` and require the same API key, Basic,
or JWT authentication as other API v2 resources. JSON keys use camelCase.

| Method and path | Behavior |
| --- | --- |
| `GET /movies?page=1&limit=24` | `{results, total, page, limit}`; limit 1–100, page ≥1. Only the requested page's metadata/files/jobs are loaded. |
| `GET /movies/<uuid>` | Movie details, including metadata, preferences, optional managed file, observed downloads, and missing/downloaded state. |
| `GET /movies/search?title=...&year=...&page=1` | One page of movie metadata candidates. Year is optional; TMDB pages are 1–500. |
| `POST /movies` | `{tmdbId, settings}`; 201 plus Location on add, 409 for duplicate/conflicting identity. |
| `PATCH /movies/<uuid>` | Complete `{monitored, libraryRoot, quality}` preferences. No metadata or identity edits. |
| `POST /movies/<uuid>` | `{action: "refresh"}`; synchronous metadata refresh. Download/search/import actions are rejected. |
| `DELETE /movies/<uuid>` | 204 after removing library records. No file deletion parameters are accepted. |
| `GET /movies/config` | `{configured, roots, qualities}`; folder suggestions use existing root settings. No credential is returned. |
| `PATCH /movies/config` | `{accessToken: "..."}`; returns only `{configured}`. |

Example settings:

```json
{
  "monitored": false,
  "libraryRoot": "/media/movies",
  "quality": {"allowed": [256, 512], "cutoff": 512}
}
```

Folder validation checks existence and an absolute server path without creating
anything. Allowed qualities must be a nonempty list of known quality codes and
the optional cutoff must be included. Monitoring is persisted now; automation is
not active yet. Regional theatrical release dates do not imply download eligibility.

Errors retain the API's `{error: "..."}` envelope: 400 for invalid input, 401 for
authentication, 404 for missing movies, 409 for identity/state conflicts, 429 with
Retry-After for TMDB cooldown, 502 for metadata failures, and 503 when movie
metadata credentials have not been configured.

Posters use validated relative references on TMDB's fixed image host and never
share TV artwork storage. Missing posters and release dates have explicit fallbacks.
Movie pages use labelled native form controls, loading/error/status messages,
keyboard-operable selection, and an inline removal confirmation.

The next milestone is release parsing and provider search (#12493). Client
submissions, safe importing, filesystem deletion policies, and automatic monitoring
remain separate work; the UI does not report those operations as successful.
