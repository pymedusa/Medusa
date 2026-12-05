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
    expected_warning = (
        f'Skipping file {os.path.join(str(processing.root), bad)!r}: its path or release name cannot be encoded as UTF-8. '
        'Rename the affected file or directory using valid Unicode and retry.'
    )
    assert result.missed_files == [expected_warning]
    assert expected_warning in result.output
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


def test_processor_output_escapes_undecodable_sidecar_name(processing):
    """Keep sidecar diagnostics encodable in both queue updates and plain text."""
    processing.factory.return_value._output = ['Found subtitle: bad\udcff.srt']
    result = ProcessResult(str(processing.root))
    result.process_media(str(processing.root), ['Example.S01E02.mkv'])

    assert 'Found subtitle: bad\\udcff.srt' in result.output_lines
    result.output.encode('utf-8')


@pytest.fixture
def invalid_video(processing):
    """Create a filename SQLite cannot encode on filesystems that support one."""
    directory = processing.root / 'release'
    directory.mkdir()
    name = 'Example.S01E01.\udcff.mkv' if os.name == 'nt' else os.fsdecode(b'Example.S01E01.\xff.mkv')
    video = directory / name
    try:
        video.write_bytes(b'original video')
    except OSError as error:
        if error.errno == errno.EILSEQ:
            pytest.skip('This filesystem rejects the test filename')
        raise
    return video


@pytest.mark.parametrize('force', [False, True])
@pytest.mark.parametrize('selection', ['directory', 'file', 'resource'])
@pytest.mark.parametrize('delete_on', [False, True])
def test_real_invalid_filename_survives_cleanup(processing, invalid_video, force, selection, delete_on):
    """Keep the original bytes with manual cleanup and failed-download deletion enabled."""
    directory = invalid_video.parent
    good = directory / 'Example.S01E02.mkv'
    good.write_bytes(b'other video')
    sidecar = directory / 'notes.txt'
    sidecar.write_bytes(b'notes')
    update = Mock()
    item = PostProcessQueueItem(
        path=str(invalid_video if selection == 'file' else directory),
        resource_name=invalid_video.name if selection == 'resource' else None,
        process_method='move', force=force, proc_type='manual', delete_on=delete_on,
        process_single_resource=True, info_hash='example-hash',
    )
    item.update_resource = update

    result = item.process_path()

    assert invalid_video.read_bytes() == b'original video'
    assert good.read_bytes() == b'other video'
    assert sidecar.read_bytes() == b'notes'
    processing.failed.assert_not_called()
    update.assert_not_called()
    assert result.succeeded is False
    assert result.postpone_any is True
    assert len(result.missed_files) == 1
    assert processing.factory.call_count == (1 if selection == 'directory' else 0)
    result.output.encode('utf-8')


@pytest.mark.parametrize('failed_download', [False, True], ids=['manual-cleanup', 'failed-download'])
def test_cleanup_preserves_unvisited_video(processing, invalid_video, failed_download):
    """A valid file can trigger recursive deletion before a nested video is visited."""
    directory = invalid_video.parent
    nested = directory / 'nested'
    nested.mkdir()
    video = invalid_video.rename(nested / invalid_video.name)
    (directory / 'Example.S01E02.mkv').touch()
    processing.factory.return_value.process.return_value = not failed_download
    processing.failed.return_value.output = ''

    result = ProcessResult(str(directory), process_method='copy')
    result.process(proc_type='manual', delete_on=not failed_download)

    assert video.read_bytes() == b'original video'
    assert sum(repr(str(video)) in message for message in result.missed_files) == 1
    if failed_download:
        # A failed valid release still schedules a retry; unrelated bad names only block deletion.
        processing.failed.assert_called_once()
        processing.failed.return_value.process.assert_called_once_with()
    else:
        processing.failed.assert_not_called()
    assert result.postpone_any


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


@pytest.mark.parametrize('delete_failed', [False, True])
def test_failed_search_schedules_despite_unrelated_invalid_name(
        processing, invalid_video, delete_failed, monkeypatch):
    """Known failed downloads still queue a retry when cleanup must keep a bad sidecar."""
    directory = invalid_video.parent
    release = 'Example.Show.S01E01'
    (directory / 'notes.txt').write_bytes(b'ok')
    bad_notes = directory / ('notes.\udcff.txt' if os.name == 'nt' else os.fsdecode(b'notes.\xff.txt'))
    try:
        bad_notes.write_bytes(b'notes')
    except OSError as error:
        if error.errno == errno.EILSEQ:
            pytest.skip('This filesystem rejects the test filename')
        raise
    episodes = [Mock()]
    failed_instance = Mock(output='queued retry', process=Mock(return_value=True))
    processing.failed.return_value = failed_instance
    delete_folder = Mock(return_value=True)
    monkeypatch.setattr(app, 'DELETE_FAILED', delete_failed)
    result = ProcessResult(str(directory), episodes=episodes)
    monkeypatch.setattr(result, 'delete_folder', delete_folder)

    result.process_failed(str(directory), resource_name=release)

    processing.failed.assert_called_once_with(str(directory), release, episodes)
    failed_instance.process.assert_called_once_with()
    assert result.postpone_any is False
    assert 'Failed Download Processing succeeded:' in result.output
    assert invalid_video.read_bytes() == b'original video'
    assert bad_notes.read_bytes() == b'notes'
    delete_folder.assert_not_called()
