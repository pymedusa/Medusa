# Contributing

## A Guide to Contributing to Medusa
So you think you can contribute to Medusa? We gladly have you on board! There are some pointers we'd like you give you before you start hacking into the code first. Contributions are always welcome. But if they're not using our guidelines, we can't allow that new cool feature or critical bugfix. The developers of this project have agreed on following some rules, that should improve the overall quality.

## Fork-and-pull Git workflow
In general, we follow the "fork-and-pull" Git workflow.
1. Fork the repo on GitHub
1. Clone the project to your own machine
1. Push your work back up to your fork
1. Commit changes to your own branch
1. Submit a Pull request so that we can review your changes.

**Be sure to rebase on top of the latest from "upstream" before making a pull request!**

It is always possible to request a topic branch, with one if the team members. They will create one for you, which can be used instead of your local fork. The rest of the workflow will be exactly the same, with the benifit of having more users to test your code.

## A multilingual application
Medusa makes use of python, javascript, css, and html (Mako templated) code. As you might understand it is important that we follow the guidelines for each of these languages. To help you get started we provide you with some basic guidelines per language.

## Python Style guidelines
We follow the PEP8 styleguide. Please visit the official https://www.python.org/dev/peps/pep-0008/ styleguide.

Additionally we follow these rules:

### Logging
After making a change to the logger module, we are able to make use of lazy logging throughout the Medusa codebase. For more on this topic please refer to: https://docs.python.org/2/library/logging.html as a starting point.

Please use the following example for when adding logs.
```python
# At the top of the module
import logging
from medusa.logger.adapters.style import BraceAdapter

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

# For each log line
log.info('{param1} {param2}', {'param1': 'nice', 'param2': 'catch'})
```
### String formatting
When you want to format a string and it's not for the purpose of a log message,
please use the str.format() method. The following formats are allowed:
```python
'Did not find any results for show {0} on provider {1}'.format(show, provider)
# or
'Did not find any results for show {show} on provider {provider}'.format(show=show, provider=provider)
```

## Backend quality checks

Use Python 3.11 and Node.js 24 for the quality checks (the application's supported
Python versions are unchanged). `tox -e quality` creates an isolated environment with
the pinned tools in `lint_requirements.txt` and runtime dependencies from `uv.lock`.
Run it before submitting backend changes. For an existing development environment,
install the tools with `python -m pip install -r lint_requirements.txt` and run
`python scripts/check_backend.py`; differing dependency versions can affect Pyright
diagnostics, so use the isolated tox environment to reproduce CI exactly.
The same check runs in the Backend quality workflow for PRs to `develop` and `master`.
These are development dependencies only; they are not loaded by the application.

Ruff checks first-party backend code, scripts and tests for correctness, common bugs,
FastAPI mistakes, async mistakes and performance patterns. Vendored `ext`/`lib` code
and frontend assets are excluded. Existing Flake8 checks remain available.
`python -m ruff format <file>` provides optional formatting with the project's
single-quote style and 160-character line limit; this does not bulk-format legacy files.

Pyright checks application code and developer scripts in `basic` mode, targeting the
application's Python 3.10 minimum. It resolves installed dependencies from the running
Python interpreter and vendored imports from `ext` and `lib`, without reporting on
third-party sources. The baseline is maintained on Linux/Python 3.11, matching CI.
Run `python scripts/check_backend.py --tool pyright --report` for the full type report.

Vulture scans application code, scripts and tests without executing them. The gate
uses its 100% confidence findings; dynamic route registration, plugin hooks and pytest
fixtures make lower-confidence unused-code reports unsuitable for automatic deletion.
Run `python scripts/check_backend.py --tool vulture --report` for the gated report,
or `python -m vulture --min-confidence 60` for a broader manual audit. Even a 100%
unused-parameter finding may be required by a callback's signature; review before changing it.

The repository has existing analyzer findings. Individual findings are recorded in
`scripts/quality-baselines/`; the CI gate rejects new findings, including extra copies
of an existing finding. A passing gate means **no new findings**, not a clean codebase.
Entries match the file, rule, message and source line, so unrelated line insertions
do not invalidate the baseline. Replacing an issue with an identical issue on the same
source text in the same file is indistinguishable; the raw report remains available.

- `python scripts/check_backend.py --tool ruff --report` shows all findings and exits
  nonzero when any exist.
- `python scripts/check_backend.py --prune-baseline` removes resolved entries without
  accepting new findings.
- `python scripts/check_backend.py --tool ruff --update-baseline` explicitly records a
  new baseline. Only use it after reviewing findings or a pinned tool upgrade; commit
  and review its diff. CI never updates baselines or ignores analyzer failures.

## Frontend development

The frontend uses React, TypeScript and TanStack in `apps/web`. See its [development guide](apps/web/README.md) for installation, build and test commands. Use the pinned pnpm version, keep one component per file, preserve existing visual layouts and URL contracts, and commit rebuilt `static/web` assets with changes. Run `pnpm check` and the browser regression tests before submitting frontend changes. Use Conventional Commits for focused changes.
