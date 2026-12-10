# Installed dependency patches

`requirements.txt` is the only runtime dependency list. `pyproject.toml` reads it
and `uv.lock` records its resolved environment. There are no `ext/` or `lib/`
import paths. Native media tools must be installed separately and available on
PATH (Docker and Nix supply them).

Install into a virtual environment, then apply the reviewed downstream changes:

```sh
PBR_VERSION=0.1.0 python -m pip install -r requirements.txt
python runscripts/apply_dependency_patches.py
python runscripts/apply_dependency_patches.py --check
```

The build variable supplies simpleanidb's version when building its pinned source
archive. uv reads the equivalent setting from `pyproject.toml`.

The runner uses [patch-package-py](https://github.com/nomyfan/patch-package-py)
(`p12y`) against installed packages. GNU `patch` must be on PATH. On Windows it
is included in Git for Windows under `Git\usr\bin`. On macOS, Homebrew's
`gpatch` package provides GNU patch; prepend `$(brew --prefix gpatch)/libexec/gnubin`
to PATH so the runner uses it. No package files are copied into this repo.

`manifest.json` records exact upstream and patched SHA-256 file contents. The
runner checks every package version and preimage before writing, accepts already
applied patches without rewriting them, and restores original files if applying
or verifying a patch fails. A package upgrade or locally modified dependency
fails explicitly; review and regenerate its patch instead of forcing it through.
Run the patch command after every install, reinstall, or source update. Do not
run it concurrently with another install or a running Medusa process.

## Preserved downstream changes

These patches preserve the relevant changes formerly maintained in the bundled
libraries. Package versions in filenames match the installation requirements.

| Package | Downstream behavior |
| --- | --- |
| adba | Validate refreshed AniDB XML before replacing the previous cache |
| boto | Use external six and replace removed imp/cgi APIs |
| future | Detect image content without the removed imghdr module |
| knowit | Keep unavailable optional media tools at debug logging level |
| pytrakt | Preserve identifier and collection payload handling |
| pytvmaze | Preserve Medusa's client/session and API extensions |
| rtorrent-python | Preserve Python 3 transport and torrent/group extensions |
| Send2Trash | Preserve Windows error propagation |
| simpleanidb | Preserve Medusa's AniDB client behavior and exceptions |
| tmdbsimple | Raise a requests exception when the session returns no response |
| ttl-cache | Preserve expiration, retained values, and refresh-failure handling |

GuessIt's expected-title rule remains in `medusa/name_parser/rules/expected_patch.py`
and is installed into GuessIt by application initialization. Its upstream Match
value guard no longer needs a downstream patch. Removed Python 2-only helpers
and the unused traktor client are not installed.

The installed package metadata required upgrading IMDbPY's `imdbpie` client,
KnowIt and TrakIt from their old bundled versions. Their requirements now resolve
with Medusa's attrs and Rebulk versions. `stevedore` is pinned to the API supported
by Subliminal. `trans` uses its pinned source archive because its PyPI release
uses a compression format unsupported by uv.

Tests additionally require `test_requirements.txt` and `--tests`. The patch under
`test/` replaces pytest-tornado's removed pkg_resources version parser with
packaging; it is not applied in production.

## Updating a patch

1. Install the exact dependency version into a disposable virtual environment.
2. Use `p12y patch PACKAGE` and `p12y commit PATH` to prepare and record edits;
   see `p12y --help` for the installed tool's commands. For dependencies pinned to
   a source archive, use that archive as the pristine baseline.
3. Store the resulting unified diff here as `DISTRIBUTION+VERSION.patch`, with
   paths relative to site-packages after stripping the `a/` or `b/` prefix.
4. Update `manifest.json` with SHA-256 digests of each touched file's exact
   pristine (`before`) and patched (`after`) bytes; use null for an added file's
   preimage. Preserve LF line endings and review the diff against upstream.
5. Install requirements in a fresh environment, apply and check the patches, and
   run the affected tests. Regenerate `uv.lock` using `uv lock` when pins change.

Nix consumes `uv.lock` and applies these same diffs while building each installed
package in the Nix store. It does not mutate the store at application startup.
