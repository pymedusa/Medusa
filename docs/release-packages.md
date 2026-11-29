# Release packages

The **Release packages** workflow builds production frontend assets and packages
them with the Python source, vendored libraries, templates, fonts, images and
license files from the same commit. It produces:

- `medusa-vVERSION.tar.gz`
- `medusa-vVERSION.zip`
- `SHA256SUMS`
- `attestation.jsonl` (version-tag runs only)

Both archives contain a single `medusa-vVERSION/` directory. Its `release.json`
records the package version, application version and full source commit. These
are source distributions with prebuilt frontend assets, not standalone Python
executables. Python 3.10 or later and the normal runtime dependencies are still
required; Node and Yarn are not needed to run a package.

## Creating a release

1. Merge and test the release changes, including the version bump in
   `medusa/common.py` and the other existing version files.
2. Push a `vVERSION` tag pointing at that commit. The tag must match
   `medusa.common.VERSION`, for example `v1.0.28` for `1.0.28`.
3. Wait for **Release packages** to finish. It rebuilds both themes from scratch,
   creates the archives, generates GitHub artifact attestations and attaches all
   four files to a **draft** GitHub Release for that tag.
4. Review the draft, verify and test the downloads, edit the release notes, mark
   it as a prerelease if appropriate, and publish it.

Create the tag before publishing the release. This allows all assets to be
attached before publication, including when GitHub release immutability is
enabled. A failed workflow can be rerun while the release is still a draft;
uploads replace assets in that draft. The workflow refuses to change a published
release. Do not move published version tags.

Signing uses GitHub Actions OIDC and artifact attestations; no private signing
key or personal access token needs to be configured. Only the tag-triggered
release job has permission to attest and upload. PR and manual runs do not
create attestations or releases.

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

## Installation and update scope

Extract a verified archive into a new directory, create a Python virtual
environment, install `requirements.txt`, and run `python start.py`, as described
in the [source installation instructions](../README.md#from-source). Git is not
needed for these extracted packages. Use a separate data directory with
`python start.py --datadir=/path/to/medusa-data` when testing an installation.

This is the first packaging step. Generated assets remain committed for existing
Git installations. There is no migration or automatic attestation verification
in Medusa yet. An extracted package still uses the existing source updater,
which downloads branch source rather than these verified release assets. Disable
automatic updates and avoid the in-app Update action when testing this release
distribution; verify and install subsequent packages manually.
