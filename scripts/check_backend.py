"""Run backend analyzers and reject findings absent from the reviewed baseline."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
BASELINES = ROOT / 'scripts' / 'quality-baselines'
SOURCES = ['medusa', 'scripts', 'tests', 'start.py', 'SickBeard.py', 'setup.py']


@dataclass(frozen=True)
class Finding:
    """Keep a readable identity that survives unrelated line insertions."""

    path: str
    rule: str
    message: str
    source: str


def finding(path, line, rule, message):
    """Identify diagnostics by source text, rather than moving line numbers."""
    path = Path(path).resolve()
    lines = path.read_text(encoding='utf-8-sig').splitlines()
    source = lines[line - 1].strip() if 0 < line <= len(lines) else ''
    return Finding(path.relative_to(ROOT).as_posix(), rule, message, source)


def run_json(module, arguments):
    """Treat analyzer/configuration failures as failures, never empty reports."""
    result = subprocess.run(
        [sys.executable, '-m', module, *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f'{module} failed ({result.returncode}):\n{result.stderr}\n{result.stdout}')
    if result.stderr:
        print(result.stderr, file=sys.stderr, end='')
    return json.loads(result.stdout)


def run_ruff():
    """Check first-party Python, including tests and developer scripts."""
    diagnostics = run_json('ruff', ['check', '--output-format', 'json', *SOURCES])
    return Counter(finding(item['filename'], item['location']['row'], item['code'] or 'syntax-error', item['message']) for item in diagnostics)


def run_pyright():
    """Use this interpreter's dependencies and the application's vendored imports."""
    report = run_json('pyright', ['--outputjson', '--pythonpath', sys.executable])
    if report['summary']['filesAnalyzed'] == 0:
        raise RuntimeError('pyright analyzed no files')
    return Counter(
        finding(item['file'], item['range']['start']['line'] + 1, item.get('rule', 'type-error'), item['message'])
        for item in report['generalDiagnostics']
        if item['severity'] in ('error', 'warning')
    )


def run_vulture():
    """Use Vulture's structured findings without importing application modules."""
    from vulture import Vulture
    from vulture.config import InputError, make_config

    try:
        config = make_config(['--config', str(ROOT / 'pyproject.toml')])
    except InputError as error:
        raise ValueError(error.message) from error
    analyzer = Vulture(ignore_names=config['ignore_names'], ignore_decorators=config['ignore_decorators'])
    analyzer.scavenge([str(ROOT / path) for path in config['paths']], exclude=config['exclude'])
    if analyzer.exit_code:
        raise RuntimeError(f'vulture could not analyze all sources (exit {analyzer.exit_code})')
    return Counter(
        finding(item.filename, item.first_lineno, f'{item.typ}:{item.confidence}', item.message)
        for item in analyzer.get_unused_code(min_confidence=config['min_confidence'])
    )


CHECKS = {'ruff': run_ruff, 'pyright': run_pyright, 'vulture': run_vulture}


def read_baseline(path, tool):
    """Require the pinned analyzer version used to record the baseline."""
    data = json.loads(path.read_text())
    if data['schema'] != 1 or data['tool'] != tool or data['version'] != version(tool):
        raise ValueError(f'{path}: baseline schema/tool/version mismatch; review before updating')
    result = Counter()
    for entry in data['findings']:
        count = entry['count']
        if not isinstance(count, int) or count < 1:
            raise ValueError(f'{path}: invalid finding count')
        result[Finding(**{key: value for key, value in entry.items() if key != 'count'})] += count
    return result


def write_baseline(path, tool, findings):
    """Record individual findings and multiplicities, never per-file allowances."""
    data = {
        'schema': 1,
        'tool': tool,
        'version': version(tool),
        'findings': [
            {**asdict(item), 'count': count}
            for item, count in sorted(findings.items(), key=lambda pair: (pair[0].path, pair[0].rule, pair[0].message, pair[0].source))
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def display(findings):
    """Print diagnostic text and source for review, including duplicates."""
    for item, count in findings.items():
        print(f'{item.path}: {item.rule}: {item.message} (x{count})\n    {item.source}')


def main(argv=None):
    """Run all checks by default; baseline updates must be explicitly requested."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tool', choices=sorted(CHECKS))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--report', action='store_true', help='Show all findings; exit nonzero if any exist')
    mode.add_argument('--update-baseline', action='store_true', help='Record current findings for review; never run in CI')
    mode.add_argument('--prune-baseline', action='store_true', help='Remove resolved findings without accepting new ones')
    args = parser.parse_args(argv)
    failed = False
    for tool in [args.tool] if args.tool else CHECKS:
        try:
            current = CHECKS[tool]()
            path = BASELINES / f'{tool}.json'
            if args.update_baseline:
                write_baseline(path, tool, current)
                print(f'{tool}: recorded {sum(current.values())} findings in {path.relative_to(ROOT)}; review the diff')
                continue
            if args.report:
                display(current)
                failed |= bool(current)
                continue
            baseline = read_baseline(path, tool)
            new = current - baseline
            resolved = baseline - current
            if args.prune_baseline:
                write_baseline(path, tool, baseline & current)
            display(new)
            print(f'{tool}: {sum(new.values())} new, {sum((current & baseline).values())} existing, {sum(resolved.values())} resolved findings')
            failed |= bool(new)
        except (ImportError, OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
            print(f'{tool}: {error}', file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
