# coding=utf-8
"""Keep unencodable filenames from aborting post-processing or being deleted."""

import errno
import os
import sqlite3
from types import SimpleNamespace

from medusa import app
from medusa.process_tv import PostProcessQueueItem, ProcessResult

from mock.mock import Mock

import pytest


@pytest.fixture
def processing(tmp_path, monkeypatch):
    """Use SQLite's real parameter encoding and isolate episode and download handling."""
    connection = sqlite3.connect(':memory:')
    connection.execute('CREATE TABLE history (showid, season, episode, indexer_id, action, resource, date)')
    select = Mock(side_effect=lambda query, args: connection.execute(query, args).fetchall())
    monkeypatch.setattr('medusa.process_tv.db.DBConnection', Mock(return_value=SimpleNamespace(select=select)))
    processor = Mock(process=Mock(return_value=True), _output=[])
    factory = Mock(return_value=processor)
    failed = Mock()
    monkeypatch.setattr('medusa.process_tv.post_processor.PostProcessor', factory)
    monkeypatch.setattr('medusa.process_tv.failed_processor.FailedProcessor', failed)
    for setting, value in {
        'USE_FAILED_DOWNLOADS': True, 'DELETE_FAILED': True, 'NO_DELETE': False,
        'POSTPONE_IF_NO_SUBS': False, 'POSTPONE_IF_SYNC_FILES': False,
        'USE_TORRENTS': False, 'KODI_LIBRARY_CLEAN_PENDING': False,
        'TV_DOWNLOAD_DIR': str(tmp_path),
    }.items():
        monkeypatch.setattr(app, setting, value)
    yield SimpleNamespace(root=tmp_path, factory=factory, failed=failed, select=select)
    connection.close()


@pytest.mark.parametrize('force', [False, True])
@pytest.mark.parametrize('bad_first', [False, True])
@pytest.mark.parametrize('single_resource', [False, True])
def test_invalid_filename_preserves_batch_progress(processing, force, bad_first, single_resource):
    """A bad filename cannot reach SQLite or stop another video, even when forced."""
    bad = 'Example.S01E01.\udcff.mkv'
    good = 'Example.S01E02.Été.日本語.mkv'
    videos = [bad, good] if bad_first else [good, bad]
    result = ProcessResult(str(processing.root), process_method='move', process_single_resource=single_resource)

    result.process_media(str(processing.root), videos, force=force)

    processing.factory.assert_called_once_with(os.path.join(str(processing.root), good), None, 'move', None)
    processing.failed.assert_not_called()
    assert processing.select.call_count == (0 if force else 1)
    assert result.succeeded is False
    assert result.postpone_any is True
    assert len(result.missed_files) == 1
    assert 'UTF-8' in result.output
    assert '\\udcff' in result.output
    result.output.encode('utf-8')


@pytest.mark.parametrize('invalid_part', ['directory', 'resource'])
def test_invalid_directory_or_resource_is_also_skipped(processing, invalid_part):
    """Check all path text used later by the processor, not just the video basename."""
    root = str(processing.root)
    result = ProcessResult(root)
    if invalid_part == 'directory':
        root = os.path.join(root, 'bad\udcff')
    else:
        result.resource_name = 'bad\udcff'

    result.process_media(root, ['Example.S01E01.mkv'])

    processing.factory.assert_not_called()
    processing.select.assert_not_called()
    assert result.succeeded is False
    assert 'UTF-8' in result.output
    result.output.encode('utf-8')


@pytest.mark.skipif(os.name == 'nt', reason='Windows filenames do not preserve raw undecodable bytes')
@pytest.mark.parametrize('force', [False, True])
@pytest.mark.parametrize('selection', ['directory', 'file', 'resource'])
@pytest.mark.parametrize('delete_on', [False, True])
def test_real_invalid_filename_survives_cleanup(processing, force, selection, delete_on):
    """Keep the original bytes with manual cleanup and failed-download deletion enabled."""
    directory = processing.root / 'release'
    directory.mkdir()
    bad_bytes = os.fsencode(str(directory)) + b'/Example.S01E01.\xff.mkv'
    try:
        stream = open(bad_bytes, 'wb')
    except OSError as error:
        if error.errno == errno.EILSEQ:
            pytest.skip('This filesystem rejects non-UTF-8 filenames')
        raise
    with stream:
        stream.write(b'original video')
    good = directory / 'Example.S01E02.mkv'
    good.write_bytes(b'other video')
    sidecar = directory / 'notes.txt'
    sidecar.write_bytes(b'notes')
    bad = os.fsdecode(bad_bytes)
    update = Mock()
    item = PostProcessQueueItem(
        path=bad if selection == 'file' else str(directory),
        resource_name=os.path.basename(bad) if selection == 'resource' else None,
        process_method='move', force=force, proc_type='manual', delete_on=delete_on,
        process_single_resource=True, info_hash='example-hash',
    )
    item.update_resource = update

    result = item.process_path()

    with open(bad_bytes, 'rb') as stream:
        assert stream.read() == b'original video'
    assert good.read_bytes() == b'other video'
    assert sidecar.read_bytes() == b'notes'
    processing.failed.assert_not_called()
    update.assert_not_called()
    assert result.succeeded is False
    assert result.postpone_any is True
    assert len(result.missed_files) == 1
    assert processing.factory.call_count == (1 if selection == 'directory' else 0)
    result.output.encode('utf-8')


@pytest.mark.parametrize('force', [False, True])
def test_valid_unicode_keeps_normal_success_and_cleanup(processing, force):
    """Valid Unicode filenames still reach the processor and allow requested cleanup."""
    directory = processing.root / 'release'
    directory.mkdir()
    video = directory / 'Example.S01E01.Été.日本語.mkv'
    video.write_bytes(b'video')
    item = PostProcessQueueItem(
        path=str(video), process_method='move', force=force,
        proc_type='manual', delete_on=True, process_single_resource=True,
    )

    result = item.process_path()

    processing.factory.assert_called_once_with(str(video), None, 'move', False)
    processing.failed.assert_not_called()
    assert result.succeeded is True
    assert result.postpone_any is False
    assert not directory.exists()
    assert processing.select.call_count == (0 if force else 1)
    result.output.encode('utf-8')
