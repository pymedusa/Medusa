# coding=utf-8
"""Regression tests for report context containing undated log output."""

from medusa import app, logger
from medusa.issue_submitter import IssueSubmitter

from mock.mock import Mock

import pytest


@pytest.fixture
def context_log(tmp_path, monkeypatch):
    """Write real log files without changing the application's logging handlers."""
    path = tmp_path / 'application.log'
    monkeypatch.setattr(logger.instance, 'log_file', str(path))
    monkeypatch.setattr(app, 'LOG_NR', 2)
    return path


def log_line(time, message):
    """Build a timestamped log entry accepted by the production reader."""
    return '2023-12-28 21:{time} ERROR    MAIN :: [abcdef0] {message}\n'.format(time=time, message=message)


@pytest.mark.parametrize('rotated', [False, True])
@pytest.mark.parametrize('max_lines, expected', [
    (2, ['Previous error', 'Reported error']),
    (3, ['Earlier error', 'Previous error', 'Reported error']),
    (75, ['Earlier error', 'Previous error', 'Reported error']),
])
def test_context_skips_undated_output(context_log, rotated, max_lines, expected):
    """Undated startup output cannot crash context collection or appear in its time window."""
    earlier = ('Unformatted startup output\nAnother undated line\n'
               + log_line('09:20', 'Earlier error')
               + log_line('09:40', 'Previous error'))
    current = log_line('09:54', 'Reported error') + log_line('09:55', 'Later error')
    if rotated:
        context_log.with_name('application.log.1').write_text(earlier, encoding='utf-8')
        context_log.write_text(current, encoding='utf-8')
    else:
        context_log.write_text(earlier + current, encoding='utf-8')
    entries = list(logger.read_loglines())
    assert entries[-1].timestamp is None
    target = next(entry for entry in entries if entry.message == 'Reported error')

    context = list(target.get_context_loglines(max_lines=max_lines))

    assert [entry.message for entry in context] == expected
    assert all(entry.timestamp is not None for entry in context)


def test_context_preserves_time_boundary_and_traceback(context_log):
    """Keep the inclusive 45-second boundary and tracebacks attached to valid entries."""
    trace = 'Traceback (most recent call last):\n  File "example.py", line 1, in example\nValueError: example\n'
    context_log.write_text(
        'Unformatted startup output\n'
        + log_line('09:08', 'Too old')
        + log_line('09:09', 'At boundary')
        + log_line('09:54', 'Reported error') + trace,
        encoding='utf-8',
    )
    target = next(logger.read_loglines())

    context = list(target.get_context_loglines())

    assert [entry.message for entry in context] == ['At boundary', 'Reported error']
    assert context[-1].traceback_lines == tuple(trace.splitlines())


@pytest.mark.parametrize('has_context', [False, True])
def test_issue_gist_handles_undated_output(context_log, has_context):
    """Error reporting can build a gist, or omit an unnecessary one, without contacting GitHub."""
    earlier = log_line('09:40', 'Previous error') if has_context else ''
    target_line = log_line('09:54', 'Reported error')
    context_log.write_text('Unformatted startup output\n' + earlier + target_line, encoding='utf-8')
    target = next(logger.read_loglines())
    github = Mock()

    gist = IssueSubmitter.create_gist(github, target)

    if has_context:
        create_gist = github.get_user.return_value.create_gist
        assert gist is create_gist.return_value
        create_gist.assert_called_once()
        args = create_gist.call_args[0]
        assert args[0] is False
        assert args[1]['application.log']._identity == {'content': earlier.rstrip() + '\n' + target_line.rstrip()}
    else:
        assert gist is None
        github.get_user.assert_not_called()
