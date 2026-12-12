# Working on Medusa

Read `CONTRIBUTING.md` for branch, pull request, commit title, and style rules.
Use a working branch based on the latest upstream `develop`; target PRs at
`develop`. Keep fixes focused on the reported behavior and its affected callers.

## Understand the change

- Reproduce the reported failure before changing behavior. Distinguish a locally
  reproduced defect from an unverified explanation of a user's incident.
- Search for existing helpers and every caller of a changed contract. Check
  legacy API, current API, web, queue, and scheduler paths where applicable.
- Reuse shared parsing, identifier, filesystem, and exception conventions.
  Parse and validate once, then pass the validated result through the operation.
  Carry the selected configuration consistently into queued work.

## Review rules

Apply the relevant rules below to the changed behavior; unrelated changes do not
need tests for every category.

- **Filesystem and post-processing:** use platform-aware helpers. Consider
  Windows hidden attributes, equivalent paths, invalid filename encodings, and
  cross-device moves. Trace failure handling through recursive cleanup: failed
  copies or unprocessable files must not cause source files, unvisited downloads,
  or hidden backups to be deleted. Verify no-op operations avoid side effects.
- **Download clients:** scope task identifiers and history to the owning client,
  server, and account. Check current completion state before post-processing or
  seed actions. An accepted submission with missing tracking metadata must not
  become an automatic duplicate submission.
- **Database and caches:** use the complete entity identity, including indexer
  and series ID. For cached results, test reads after committed changes and
  rollbacks, and ensure older in-flight reads cannot overwrite invalidation.
  Check repeated reads and avoid expensive work for off-page results.
- **Dates and time:** cover the relevant timezone, daylight-saving transition,
  missing-date, and boundary cases. Avoid dependence on the test machine's
  locale, timezone, or current clock.
- **Errors and limits:** preserve exception and return-value contracts across
  callers. Include useful operation and entity context without credentials.
  Check zero, one, and boundary values for limits and selections.

## Tests that demonstrate behavior

- For bug fixes, add a focused regression that fails on the unfixed behavior for
  the intended reason and passes with the fix. If reproduction is unavailable,
  state that limitation rather than claiming it was verified.
- Keep the behavior under test real. Prefer existing show/episode fixtures,
  temporary files, and isolated databases; mock external services and failure
  boundaries. For a cross-device move, fail `os.rename` and exercise the real
  `shutil.move` fallback instead of replacing the entire move implementation.
- For API integrations, feed representative responses through the real client
  parser while mocking transport. Verify fixture shapes and identifiers against
  the dependency's response handling, not just the calling code's assumptions.
- Assert observable results: file contents and preservation, database state,
  returned values, and absence of unintended queue or client actions. Mock call
  assertions alone are insufficient when the defect concerns those results.
  Assert complete payload structure when grouping, identifiers, or duplicates
  matter; flattening nested results can hide malformed payloads.
- Cover the affected successful path as well as failure and no-op paths. Restore
  changed global settings and make platform-specific tests explicit.
- For stateful behavior, test relevant sequences: failure followed by retry,
  settings or permission changes, and repeated execution. Check intermediate
  state as well as the final result, including files left by partial failures.
- Treat coverage percentages as supporting evidence, not proof of correctness.
  High coverage does not validate fixture assumptions or untested interactions.

## Before handing off a PR

- Review the complete diff against `develop`, including surrounding callers.
  Check interactions with recently merged changes. After rebasing or merging
  changes that affect the patch, rerun the affected tests and lint checks.
- Use the commands and supported environments in `.github/workflows/`,
  `tox.ini`, and `themes-default/slim/package.json`. Run focused regressions,
  then the affected backend or frontend suite for behavioral changes, plus
  applicable lint/build checks and `git diff --check`. Documentation-only edits
  do not require application tests.
- Report what changed, the regression evidence, the commands and results, and
  any untested platforms or live integrations. Distinguish local checks from
  CI results; do not claim checks passed if they were not run.
- Add a new lint rule only for a precise, repeatable pattern with acceptable
  false positives. Use behavioral tests for lifecycle and state-dependent bugs.
