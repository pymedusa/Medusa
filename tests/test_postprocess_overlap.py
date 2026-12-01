# coding=utf-8
"""Regression tests for concurrent post-processing entry points."""
from __future__ import unicode_literals

import threading
from concurrent.futures import ThreadPoolExecutor

from medusa import app, process_tv

from mock.mock import Mock

import pytest


class ObservedLock:
    """Expose blocking acquisition attempts while retaining real lock behavior."""

    def __init__(self):
        """Create a real lock and an event for blocking callers."""
        self.lock = threading.Lock()
        self.waiting = threading.Event()

    def acquire(self, blocking=True):
        """Signal a blocking attempt before acquiring the real lock."""
        if blocking:
            self.waiting.set()
        return self.lock.acquire(blocking=blocking)

    def release(self):
        """Release the real lock."""
        self.lock.release()

    def __enter__(self):
        """Acquire the lock as a queued processor would."""
        self.acquire()

    def __exit__(self, *args):
        """Release the lock even when processing raises."""
        self.release()


@pytest.fixture
def processing_lock(monkeypatch):
    """Isolate the shared lock and avoid application download-directory fallback."""
    lock = ObservedLock()
    monkeypatch.setattr(process_tv, '_post_process_lock', lock)
    monkeypatch.setattr(app, 'TV_DOWNLOAD_DIR', '')
    yield lock
    assert not lock.lock.locked()


@pytest.mark.parametrize('first_entry', ['queued', 'synchronous'])
def test_queued_job_waits_and_rechecks_moved_file(tmp_path, monkeypatch, processing_lock, first_entry):
    """A waiting job must resolve its source after the active processor moves it."""
    source = tmp_path / 'episode.mkv'
    destination = tmp_path / 'processed.mkv'
    source.write_bytes(b'episode content')
    entered = threading.Event()
    release = threading.Event()
    calls = []
    original_process = process_tv.ProcessResult.process

    def process(result, **kwargs):
        calls.append(result.input_path)
        if len(calls) == 1:
            entered.set()
            assert release.wait(5), 'Active processor was not released'
            process_tv.helpers.move_file(str(source), str(destination))
            return result.output
        return original_process(result, **kwargs)

    monkeypatch.setattr(process_tv.ProcessResult, 'process', process)
    failed_handler = Mock()
    monkeypatch.setattr(process_tv.ProcessResult, 'process_failed', failed_handler)
    history_update = Mock()
    monkeypatch.setattr(process_tv.PostProcessQueueItem, 'update_resource', history_update)
    first = process_tv.PostProcessQueueItem(path=str(source), process_method='move')
    runner = process_tv.PostProcessorRunner()
    waiting = process_tv.PostProcessQueueItem(
        path=str(source), process_method='move', process_single_resource=True, info_hash='download-id'
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        active = executor.submit(first.process_path) if first_entry == 'queued' else executor.submit(
            runner.run, path=str(tmp_path), process_method='move')
        try:
            assert entered.wait(5), 'First processor did not start'
            processing_lock.waiting.clear()
            pending = executor.submit(waiting.process_path)
            assert processing_lock.waiting.wait(5), 'Queued processor did not attempt to acquire the lock'
            assert len(calls) == 1
            assert not pending.done()
        finally:
            release.set()
        active.result(timeout=5)
        result = pending.result(timeout=5)

    assert calls[1] is None
    assert result.skipped is True
    assert result.failed is False
    assert destination.read_bytes() == b'episode content'
    assert not source.exists()
    assert runner.amActive is False
    failed_handler.assert_not_called()
    history_update.assert_not_called()


@pytest.mark.parametrize('first_entry', ['queued', 'synchronous'])
def test_synchronous_request_declines_while_processing(tmp_path, monkeypatch, processing_lock, first_entry):
    """Manual or scheduled scans must not overlap either processing entry point."""
    entered = threading.Event()
    release = threading.Event()

    def process(**kwargs):
        entered.set()
        assert release.wait(5), 'Active processor was not released'

    process_mock = Mock(side_effect=process)
    monkeypatch.setattr(process_tv.ProcessResult, 'process', process_mock)
    item = process_tv.PostProcessQueueItem(path=str(tmp_path), process_method='move')
    runner = process_tv.PostProcessorRunner()
    other_runner = process_tv.PostProcessorRunner()

    with ThreadPoolExecutor(max_workers=1) as executor:
        active = executor.submit(item.process_path) if first_entry == 'queued' else executor.submit(
            runner.run, path=str(tmp_path), process_method='move')
        try:
            assert entered.wait(5), 'First processor did not start'
            assert other_runner.run(path=str(tmp_path)) == 'Post-processor is already running.'
            assert process_mock.call_count == 1
            assert other_runner.amActive is False
            assert runner.amActive is (first_entry == 'synchronous')
        finally:
            release.set()
        active.result(timeout=5)

    assert runner.amActive is False
    other_runner.run(path=str(tmp_path))
    assert process_mock.call_count == 2


@pytest.mark.parametrize('entry', ['queued', 'synchronous'])
@pytest.mark.parametrize('stage', ['processing', 'failed_download'])
def test_processing_lock_is_released_after_failure(tmp_path, monkeypatch, processing_lock, entry, stage):
    """Errors in processing or failed-download handling must not block later jobs."""
    process = Mock(side_effect=RuntimeError('processing failed') if stage == 'processing' else None)
    failed_handler = Mock(side_effect=RuntimeError('failed-download handling failed'))
    monkeypatch.setattr(process_tv.ProcessResult, 'process', process)
    monkeypatch.setattr(process_tv.ProcessResult, 'process_failed', failed_handler)
    item = process_tv.PostProcessQueueItem(
        path=str(tmp_path), process_method='move', process_single_resource=True, failed=True)
    runner = process_tv.PostProcessorRunner()

    with pytest.raises(RuntimeError):
        if entry == 'queued':
            item.process_path()
        else:
            runner.run(path=str(tmp_path), failed=True)

    assert not processing_lock.lock.locked()
    assert runner.amActive is False
    process.side_effect = None
    runner.run(path=str(tmp_path))
    assert process.call_count == 2
