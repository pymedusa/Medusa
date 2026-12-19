# Release packages

The **Release packages** workflow builds production frontend assets and packages
them with the Python source, vendored libraries, templates, fonts, images and
license files from the same commit. It produces:

- `medusa-vVERSION.tar.gz`
- `medusa-vVERSION.zip`
- `SHA256SUMS`
- `attestation.jsonl` (published stable and nightly builds)

Both archives contain a single `medusa/` directory. Its `release.json`
records the channel, package version, application version, full source commit,
Python/database compatibility and a checksum inventory of managed files. These
are source distributions with prebuilt frontend assets, not standalone Python
executables. Python 3.10 or later is the only prerequisite for starting
Medusa. The package includes its Python libraries and prebuilt themes.
No pip, virtual environment, Git, GitHub CLI, Node or Yarn setup is required.

## Creating a release

1. Merge and test the release changes, including the version bump in
   `medusa/common.py` and the other existing version files.
2. Push a `vVERSION` tag pointing at that commit. The tag must match
   `medusa.common.VERSION`, for example `v1.0.28` for `1.0.28`.
3. Wait for **Release packages** to finish. It rebuilds both themes from scratch,
   tests both archives on Linux, macOS and Windows, generates and verifies
   GitHub artifact attestations, and attaches all
   four files to a **draft** GitHub Release for that tag.
4. Review the draft, verify and test the downloads, edit the release notes, mark
   it as a prerelease if appropriate, and publish it.

Create the tag before publishing the release. This allows all assets to be
attached before publication, including when GitHub release immutability is
enabled. A failed workflow can be rerun while the release is still a draft;
uploads replace assets in that draft. The workflow refuses to change a published
release. Do not move published version tags.

Signing uses GitHub Actions OIDC and artifact attestations; no private signing
key or personal access token needs to be configured. Only the release job for
version tags and nightly dispatches on `develop` has permission to attest and
upload. PR and ordinary manual preview runs do not create attestations or releases.

## Stable and nightly channels

Select **Stable** or **Nightly** in General settings under **Release channel**.
Both choices work without GitHub credentials. The manifest and API use
`stable` and `nightly`. For compatibility, the package updater accepts
`master` for stable and `develop` or `latest` for nightly. Git installations
continue to use actual branch names.

Stable follows GitHub's latest published full release. Nightly follows the
newest complete dated prerelease, even without an application version bump.

At 02:17 UTC each day, the scheduler dispatches a packaging run on `develop`.
It resolves the previous nightly tag to its full source commit and skips the
build when `develop` is unchanged, even on a later date. A published nightly
for the selected version/date is never overwritten; further changes wait for
the next night.
New commits produce a dated prerelease such as `v1.0.29-nightly.20261210`,
with matching archive names (`medusa-v1.0.29-nightly.20261210.tar.gz` and `.zip`).
The date is the UTC date when the run selects its build, and is passed unchanged
through packaging and publication even if the run crosses midnight.
A retry can replace draft assets only when the draft and any existing nightly
tag point to the build commit. If `develop` has advanced, rerun the original
failed job or wait for the next dated nightly. API errors stop discovery.
It uploads and attests all files before publishing. These prereleases do not
replace the stable release marked Latest on GitHub. Existing published release
assets are never overwritten.

GitHub schedules run from the default branch: the workflow must also reach
`master` before the nightly schedule starts. It dispatches the build on `develop`
so the artifact attestation identifies the actual source branch and commit.
Maintainers can retry a nightly with
`gh workflow run release-packages.yml --ref develop -f nightly=true`.
Normal manual runs remain unsigned previews. GitHub may delay scheduled runs.

A normal update retains the installed package's channel even if a saved Git
branch setting differs. Only an explicit channel switch selects the other channel.

Switching channels installs the selected channel's package in place. Returning
to stable may install an older application version, but it is blocked if that
release cannot read or migrate the current database. Backups do not make a
database downgrade safe automatically.

## Version naming

Stable tags and release titles are `vX.Y.Z`. Nightly tags and titles are
`vX.Y.Z-nightly.YYYYMMDD`; both kinds of archive use the `medusa-` prefix.
The package manifest retains the full source commit. For nightly updates, Medusa
resolves the release tag to its commit and checks that the manifest agrees. It does not rely on GitHub's `target_commitish`
field, which can contain a branch name.

`X.Y.Z` is the upcoming stable version. After publishing a stable release,
advance the development version in `medusa/common.py` and `pyproject.toml`
(and refresh the project version in `uv.lock`) before the next nightly.
For example, after `v1.0.28`, development toward `1.0.29` produces
`v1.0.29-nightly.20261210`, followed eventually by stable `v1.0.29`.
The release workflow does not choose or increment the next version itself.
Before enabling the first nightly schedule, set the intended upcoming version.

## Verifying a download

Use a recent GitHub CLI to verify the actual archive before extracting it:

```bash
gh attestation verify medusa-vVERSION.tar.gz \
  --repo pymedusa/Medusa \
  --signer-workflow pymedusa/Medusa/.github/workflows/release-packages.yml \
  --source-ref refs/tags/vVERSION
```

Replace `vVERSION` with the release tag. Use the `.zip` filename to verify that
archive instead. Verification checks the archive digest and the signed build
provenance, including the expected repository, workflow and tag. A Verified
badge on a Git commit or tag does not verify a downloaded archive.

For nightly builds, use `--source-ref refs/heads/develop` and
`--source-digest FULL_COMMIT_SHA` with the nightly archive filename.

`SHA256SUMS` is also attested. Checksums alone detect corruption; they do not
establish who built a download. The attached `attestation.jsonl` preserves the
attestation bundle for verification with `gh attestation verify --bundle`;
see GitHub's [offline verification instructions](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/verify-attestations-offline)
for the additional trust material needed offline.

## Testing packages before a release

PRs that change frontend sources or packaging run a clean build and upload
`release-packages` as a workflow artifact. Maintainers can also run the workflow
manually on a selected branch once it is available on the default branch. These
archives use `preview-COMMIT` names and are unsigned test builds.

For a local build, use a clean disposable checkout with Python 3.12, Node 24 and
Yarn 1.22.22:

```bash
yarn --cwd themes-default/slim install --frozen-lockfile --ignore-scripts --non-interactive
rm -rf themes themes-default/slim/dist
yarn --cwd themes-default/slim build
python3 .github/scripts/package-release.py --version preview-local
```

The packager exports committed source with `git archive`, replaces the exported
themes with the fresh build, and copies original static images without running
optional native image optimizers. Untracked local configuration, dependencies
and Git metadata are not included. Results are written to `dist/release/`.

To run the same smoke test as CI, run
`python -IS .github/scripts/smoke-release.py dist/release` with Python 3.12
on a directory containing one archive pair. It disables external Python
packages, extracts the ZIP, starts Medusa on
loopback, checks the web page and its JavaScript,
and simulates an older installation with an obsolete managed file. It then
forces a replacement failure, checks the restored files, restarts, retries
from the tarball and restarts again. It compares the configuration and database
before and after each attempt. This tests the installer with a simulated
previous version. Live signing and verification run only for release builds.

## Installation and updates

Extract the verified archive into a new directory. From the extracted
`medusa` directory run the following command.

```bash
python start.py
```

When testing, keep your existing data separate with
`python start.py --datadir=/path/to/medusa-data`.

Medusa checks the downloaded tarball against the SHA-256 digest that
[GitHub reports for the release asset](https://docs.github.com/en/rest/releases/assets).
This detects corrupted or substituted downloads as long as the API metadata
is trustworthy. The updater does not independently verify who built the
archive. The release workflow still signs and verifies the archives, and
you can [verify the attestation manually](#verifying-a-download).

A configured GitHub token may be used for release discovery. GitHub rate
limits still apply. Optional integrations can require tools such as FFmpeg.

Use the existing Check for Updates and Update controls, or enable automatic
updates. Medusa identifies package installations by `release.json`.

1. Selects a release only when exactly one matching tarball is uploaded
   with a valid `sha256:` digest.
2. Computes SHA-256 while downloading and rejects a mismatch before
   extraction. Nightly updates also check the source commit against the tag.
3. Checks archive paths, file checksums, Python version
   and database compatibility. Medusa creates the normal configuration and
   database backup before replacing files.
4. Replaces only files owned by the package, removes obsolete owned files, and
   restores replaced files if installation fails. Configuration, databases,
   logs, caches and unowned files are preserved. File collisions and symlinks
   abort the update instead of overwriting unrelated data.
5. Prompts for restart after a manual update, or restarts after an automatic one.

When switching package channels, the web UI previews database compatibility
before asking you to approve a migration. The preview download is discarded.
The installation request downloads and verifies the package again and checks
its channel, tag, commit and SHA-256 against the preview before backup. If the
release changed, select the channel again to review the new version.

API clients switching package channels must include the `preview` object from
`home/getDBcompare?branch=<channel>` in the `CHECKOUT_BRANCH` request. Git
and source branch switches keep their existing request format. A failed
`CHECKFORUPDATE` or `NEED_UPDATE` lookup returns HTTP 503 so clients can
distinguish it from a successful check that found no update.

Only one update can run at a time. An incomplete rollback retains its recovery
files under `.medusa-update-*` and blocks further updates until recovery. A
process or power interruption during replacement also requires inspecting that
recovery directory; the entire directory tree is not switched atomically.
Unchanged files stay in place. If a Windows update would replace or remove
a DLL, stop Medusa and install the verified release in a fresh directory
using your existing data directory.

Docker installs can check for available versions, but in-place updates and
branch switches are rejected in the backend, including direct API calls. Pull
the desired Docker image and recreate the container to update or change channels.

Generated assets remain committed for existing Git installations. Git checkouts
continue to use their existing Git updater; unpacked legacy source archives
without `release.json` retain their existing updater. This does not migrate
those installations to release packages automatically.

Git and legacy source updates check the target commit's minimum and maximum
database versions before backup and installation. If either limit is missing
or invalid, the update stops without changing the installation.
Legacy source updates stage the download and roll back failed file replacements.
Without a package inventory, these updates can replace local edits at paths in
the incoming source archive. They leave files absent from the archive in place.
Keep custom files and a separate backup outside the installation directory.

Git updates fetch the current branch from the selected Git remote. A custom
`git_remote_url` in `config.ini` overrides that remote for discovery and fetching.
The default URL saved by older versions leaves the named remote in effect.
Medusa leaves Git fetch URLs, push URLs and branch tracking settings unchanged,
including in linked worktrees. When switching branches, Medusa checks the selected
branch's database limits and checks out that exact commit. It stops if you have
tracked edits or switching would discard commits on the destination branch.
If a post-checkout hook fails, Medusa reports success with a warning only
when the selected branch and commit are installed and tracked files are clean.
Git updates stop if the index or incoming tree conflicts with your configuration
file, databases, backup directory or a separate data directory inside the checkout.
Medusa checks intermediate symlinks as well as their destinations before cleanup.
When the local branch is ahead with no incoming commits, Medusa shows a
warning and leaves the branch in place even if Git reset is enabled.
Scheduled Git updates only fast-forward a clean checkout. They skip tracked edits
and local commits, even when Git reset is enabled, and leave untracked files in
place. Save local changes before running a manual Git update. Manual updates can
still clean source folders and reset the checkout when configured to do so.
If a source folder contains configured data, configuration, backups, logs or
cache files, manual updates also use fast-forward only. A conflict stops the
update so you can move the affected files before retrying.

## Recovery

If an update fails, stop Medusa and keep a copy of the entire installation
and any separate data directory before making repairs. When rollback succeeds,
restart the existing version and review the log before retrying.

A cleanup warning after a successful update means that temporary files remain.
Once Medusa has stopped and no update is running, you can remove leftover
`.medusa-cleanup-*` and `.medusa-stage-*` directories. They do not block updates.

If a `.medusa-update-*` directory remains, keep its `journal.json` and `files/`
directory. Do not start a partially replaced installation or delete recovery
files. Extract a verified copy of the previous version into a fresh directory,
use a compatible Python version, and point it at a copy of the saved data.
If the newer application migrated the database, restore the matching pre-update
configuration and database backup first. Confirm startup and library contents
before changing the service path. Automatic rollback covers file replacement
errors only. It does not undo a database migration or a failed restart.
