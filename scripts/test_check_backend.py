"""Regression tests for the analyzer gate, independent of application startup."""

from collections import Counter
import json
import subprocess

import pytest

import check_backend as quality


def test_baseline_rejects_replacement_and_duplicate_findings(tmp_path):
    old = quality.Finding('example.py', 'F821', 'Undefined name `old`', 'old()')
    new = quality.Finding('example.py', 'F821', 'Undefined name `new`', 'new()')
    path = tmp_path / 'baseline.json'
    quality.write_baseline(path, 'ruff', Counter({old: 1}))
    baseline = quality.read_baseline(path, 'ruff')
    assert Counter({new: 1}) - baseline == Counter({new: 1})
    assert Counter({old: 2}) - baseline == Counter({old: 1})


def test_line_insertions_do_not_hide_or_create_findings(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, 'ROOT', tmp_path)
    path = tmp_path / 'example.py'
    path.write_text('missing()\n')
    before = quality.finding(path, 1, 'F821', 'Undefined name')
    path.write_text('# unrelated comment\nmissing()\n')
    assert quality.finding(path, 2, 'F821', 'Undefined name') == before


@pytest.mark.parametrize(
    'result',
    [
        subprocess.CompletedProcess([], 2, '[]', 'invalid configuration'),
        subprocess.CompletedProcess([], 0, 'not JSON', ''),
    ],
)
def test_analyzer_failure_cannot_pass_as_empty_report(monkeypatch, result):
    monkeypatch.setattr(subprocess, 'run', lambda *args, **kwargs: result)
    with pytest.raises((RuntimeError, ValueError)):
        quality.run_json('ruff', [])


def test_version_mismatch_fails(tmp_path):
    path = tmp_path / 'baseline.json'
    quality.write_baseline(path, 'ruff', Counter())
    data = json.loads(path.read_text())
    data['version'] = 'different'
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='version mismatch'):
        quality.read_baseline(path, 'ruff')


def test_pruning_never_accepts_new_findings(tmp_path, monkeypatch):
    old = quality.Finding('example.py', 'F821', 'Old', 'old()')
    new = quality.Finding('example.py', 'F821', 'New', 'new()')
    monkeypatch.setattr(quality, 'BASELINES', tmp_path)
    monkeypatch.setattr(quality, 'CHECKS', {'ruff': lambda: Counter({new: 1})})
    path = tmp_path / 'ruff.json'
    quality.write_baseline(path, 'ruff', Counter({old: 1}))
    assert quality.main(['--prune-baseline']) == 1
    assert quality.read_baseline(path, 'ruff') == Counter()


def test_ruff_detects_new_bug(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, 'ROOT', tmp_path)
    monkeypatch.setattr(quality, 'SOURCES', ['example.py'])
    (tmp_path / 'example.py').write_text('print(undefined_variable)\n')
    findings = quality.run_ruff()
    assert any(item.rule == 'F821' for item in findings)


def test_pyright_detects_new_type_error(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, 'ROOT', tmp_path)
    (tmp_path / 'pyrightconfig.json').write_text(json.dumps({'include': ['example.py'], 'typeCheckingMode': 'basic'}))
    (tmp_path / 'example.py').write_text('count: int = "wrong type"\n')
    findings = quality.run_pyright()
    assert any(item.rule == 'reportAssignmentType' for item in findings)


def test_pyright_rejects_empty_analysis(monkeypatch):
    monkeypatch.setattr(quality, 'run_json', lambda *args: {'summary': {'filesAnalyzed': 0}, 'generalDiagnostics': []})
    with pytest.raises(RuntimeError, match='no files'):
        quality.run_pyright()


@pytest.mark.parametrize(
    'source',
    [
        'def example():\n    return 1\n    print("unreachable")\n',
        'def example(unused_parameter):\n    return 1\n',
    ],
)
def test_vulture_detects_dead_code(tmp_path, monkeypatch, source):
    monkeypatch.setattr(quality, 'ROOT', tmp_path)
    (tmp_path / 'pyproject.toml').write_text('[tool.vulture]\npaths = ["example.py"]\nmin_confidence = 100\n')
    (tmp_path / 'example.py').write_text(source)
    assert quality.run_vulture()


def test_vulture_syntax_error_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(quality, 'ROOT', tmp_path)
    (tmp_path / 'pyproject.toml').write_text('[tool.vulture]\npaths = ["example.py"]\n')
    (tmp_path / 'example.py').write_text('def invalid syntax\n')
    with pytest.raises(RuntimeError, match='could not analyze'):
        quality.run_vulture()
