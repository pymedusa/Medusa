"""Current RSS and the resident-memory peak are separate measurements."""
from types import SimpleNamespace
from unittest.mock import Mock, mock_open

from medusa import helpers

import pytest


@pytest.fixture
def linux_without_psutil(monkeypatch):
    """Exercise the dependency-free Linux current-memory path."""
    monkeypatch.setattr(helpers, 'Process', None)
    monkeypatch.setattr(helpers.platform, 'system', lambda: 'Linux')
    # Windows has no sysconf; this fixture emulates Linux on every CI host.
    monkeypatch.setattr(helpers.os, 'sysconf', lambda key: 4096, raising=False)


def test_current_and_peak_are_distinct(linux_without_psutil, monkeypatch):
    """Read resident pages for current RSS without substituting ru_maxrss."""
    proc = mock_open(read_data='900000 32768 100 0 0 0 0\n')
    peak = Mock(return_value=SimpleNamespace(ru_maxrss=614400))
    monkeypatch.setattr(helpers, 'open', proc, raising=False)
    monkeypatch.setattr(helpers, 'resource', SimpleNamespace(getrusage=peak, RUSAGE_SELF=0))
    assert helpers.memory_usage(pretty=False) == 128 * 1024 ** 2
    assert helpers.memory_usage() == '128.00 MB'
    peak.assert_not_called()
    proc.assert_called_with('/proc/self/statm')
    assert helpers.peak_memory_usage(pretty=False) == 600 * 1024 ** 2
    assert helpers.peak_memory_usage() == '600.00 MB'
    peak.assert_called_with(0)


@pytest.mark.parametrize('page_size', [4096, 8192, 65536])
def test_proc_uses_host_page_size(linux_without_psutil, monkeypatch, page_size):
    """Convert resident pages to bytes using the OS page size, not fixed KiB."""
    monkeypatch.setattr(helpers, 'open', mock_open(read_data='123456 7\n'), raising=False)
    sysconf = Mock(return_value=page_size)
    monkeypatch.setattr(helpers.os, 'sysconf', sysconf)
    assert helpers.memory_usage(pretty=False) == 7 * page_size
    sysconf.assert_called_once_with('SC_PAGE_SIZE')


@pytest.mark.parametrize('contents', ['', '999', '999 invalid', '999 -1'])
def test_malformed_proc_is_unavailable(linux_without_psutil, monkeypatch, contents):
    """Return an unavailable measurement when proc data cannot be interpreted."""
    monkeypatch.setattr(helpers, 'open', mock_open(read_data=contents), raising=False)
    assert helpers.memory_usage() == ''
    assert helpers.memory_usage(pretty=False) == ''


def test_missing_proc_never_falls_back_to_peak(linux_without_psutil, monkeypatch):
    """Do not turn read failures into misleading high-water-mark readings."""
    monkeypatch.setattr(helpers, 'open', Mock(side_effect=PermissionError('proc denied')), raising=False)
    peak = Mock(return_value=SimpleNamespace(ru_maxrss=614400))
    monkeypatch.setattr(helpers, 'resource', SimpleNamespace(getrusage=peak, RUSAGE_SELF=0))
    assert helpers.memory_usage(pretty=False) == ''
    peak.assert_not_called()


@pytest.mark.parametrize('page_size', [0, -1])
def test_invalid_page_size_is_unavailable(linux_without_psutil, monkeypatch, page_size):
    """Reject unsupported page-size values instead of reporting invalid bytes."""
    monkeypatch.setattr(helpers, 'open', mock_open(read_data='100 10'), raising=False)
    monkeypatch.setattr(helpers.os, 'sysconf', lambda key: page_size)
    assert helpers.memory_usage(pretty=False) == ''


def test_sysconf_failure_is_unavailable(linux_without_psutil, monkeypatch):
    """An unsupported sysconf key should not break the system-information API."""
    monkeypatch.setattr(helpers, 'open', mock_open(read_data='100 10'), raising=False)
    monkeypatch.setattr(helpers.os, 'sysconf', Mock(side_effect=ValueError('unknown key')))
    assert helpers.memory_usage() == ''


def test_optional_psutil_reports_current_memory(monkeypatch):
    """Preserve current RSS from psutil and leave proc untouched when it works."""
    process = Mock(return_value=SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=96 * 1024 ** 2)))
    monkeypatch.setattr(helpers, 'Process', process)
    proc = Mock(side_effect=AssertionError('psutil already returned current RSS'))
    monkeypatch.setattr(helpers, 'open', proc, raising=False)
    assert helpers.memory_usage() == '96.00 MB'
    assert helpers.memory_usage(pretty=False) == 96 * 1024 ** 2
    process.assert_called_with(helpers.os.getpid())
    proc.assert_not_called()


def test_psutil_failure_uses_proc(linux_without_psutil, monkeypatch):
    """A failed optional process probe still permits dependency-free Linux RSS."""
    class ProcessError(Exception):
        """Represent the optional library's own error hierarchy."""

    monkeypatch.setattr(helpers, 'PsutilError', ProcessError)
    monkeypatch.setattr(helpers, 'Process', Mock(side_effect=ProcessError('denied')))
    monkeypatch.setattr(helpers, 'open', mock_open(read_data='100 10'), raising=False)
    assert helpers.memory_usage(pretty=False) == 40960


def test_unsupported_current_memory_is_empty(monkeypatch):
    """A platform lacking psutil must not report its resource peak as current."""
    monkeypatch.setattr(helpers, 'Process', None)
    monkeypatch.setattr(helpers.platform, 'system', lambda: 'Darwin')
    peak = Mock(return_value=SimpleNamespace(ru_maxrss=600 * 1024 ** 2))
    monkeypatch.setattr(helpers, 'resource', SimpleNamespace(getrusage=peak, RUSAGE_SELF=0))
    assert helpers.memory_usage() == ''
    peak.assert_not_called()
    assert helpers.peak_memory_usage() == '600.00 MB'


@pytest.mark.parametrize(('system', 'reported', 'expected'), [
    ('Linux', 32768, 32 * 1024 ** 2),
    ('FreeBSD', 32768, 32 * 1024 ** 2),
    ('Darwin', 32 * 1024 ** 2, 32 * 1024 ** 2),
])
def test_peak_platform_units(monkeypatch, system, reported, expected):
    """Account for Darwin's byte units and Unix KiB when formatting peak RSS."""
    monkeypatch.setattr(helpers.platform, 'system', lambda: system)
    monkeypatch.setattr(helpers, 'resource', SimpleNamespace(
        getrusage=lambda who: SimpleNamespace(ru_maxrss=reported), RUSAGE_SELF=0))
    assert helpers.peak_memory_usage(pretty=False) == expected
    assert helpers.peak_memory_usage() == '32.00 MB'


def test_peak_is_optional_and_failures_are_unavailable(monkeypatch):
    """Missing or inaccessible resource statistics do not break config/system."""
    monkeypatch.setattr(helpers, 'resource', None)
    assert helpers.peak_memory_usage() == ''
    monkeypatch.setattr(helpers, 'resource', SimpleNamespace(
        getrusage=Mock(side_effect=OSError('unavailable')), RUSAGE_SELF=0))
    assert helpers.peak_memory_usage(pretty=False) == ''
