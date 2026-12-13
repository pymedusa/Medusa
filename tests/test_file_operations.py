# coding=utf-8
"""Regression tests for file-copy failures during post-processing."""
from __future__ import unicode_literals

import errno
import os
import shutil
import stat

from medusa import helpers
from medusa.helper.exceptions import EpisodePostProcessingFailedException
from medusa.post_processor import PostProcessor

from mock.mock import Mock

import pytest


@pytest.mark.parametrize('error', [
    OSError(errno.EBADF, 'Bad file descriptor'),
    OSError(errno.ENOSPC, 'No space left on device'),
    shutil.SpecialFileError('Cannot copy a special file'),
    shutil.Error('Copy failed'),
])
def test_copy_failure_propagates(tmp_path, monkeypatch, error):
    """A failed copy must not look successful or attempt to copy permissions."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'complete episode')
    monkeypatch.setattr(shutil, 'copyfile', Mock(side_effect=error))
    copymode = Mock()
    monkeypatch.setattr(shutil, 'copymode', copymode)

    with pytest.raises(type(error)) as raised:
        helpers.copy_file(str(source), str(destination))

    assert raised.value is error
    assert source.read_bytes() == b'complete episode'
    copymode.assert_not_called()


@pytest.mark.parametrize('method', ['copy', 'move'])
def test_partial_copy_stops_post_processing(tmp_path, monkeypatch, method):
    """A partial copy must fail post-processing and preserve the original file."""
    source = tmp_path / 'source.mkv'
    destination_dir = tmp_path / 'library'
    destination_dir.mkdir()
    destination = destination_dir / source.name
    source.write_bytes(b'complete episode')

    def fail_after_partial_copy(src, dst, **kwargs):
        with open(src, 'rb') as source_file, open(dst, 'wb') as destination_file:
            destination_file.write(source_file.read(4))
        raise OSError(errno.EBADF, 'Bad file descriptor')

    if method == 'move':
        monkeypatch.setattr(os, 'rename', Mock(side_effect=OSError(errno.EXDEV, 'Cross-device link')))
    monkeypatch.setattr(shutil, 'copyfile', fail_after_partial_copy)
    chmod = Mock()
    monkeypatch.setattr(helpers, 'chmod_as_parent', chmod)
    processor = PostProcessor(str(source), process_method=method)

    with pytest.raises(EpisodePostProcessingFailedException, match='Unable to {0}'.format(method)):
        processor.post_process_action(str(source), str(destination_dir), None)

    assert source.read_bytes() == b'complete episode'
    assert destination.read_bytes() == b'comp'
    chmod.assert_not_called()


def test_move_completes_when_destination_refuses_timestamps(tmp_path, monkeypatch):
    """A full cross-device copy whose timestamps are refused still finishes the move."""
    source = tmp_path / 'source.mkv'
    destination_dir = tmp_path / 'library'
    destination_dir.mkdir()
    destination = destination_dir / source.name
    source.write_bytes(b'complete episode')
    monkeypatch.setattr(os, 'rename', Mock(side_effect=OSError(errno.EXDEV, 'Cross-device link')))
    real_utime = os.utime
    refused = []

    def refuse_destination(path, *args, **kwargs):
        if os.fspath(path) == os.fspath(destination):
            refused.append(path)
            raise PermissionError(errno.EPERM, 'Operation not permitted')
        return real_utime(path, *args, **kwargs)

    monkeypatch.setattr(os, 'utime', refuse_destination)
    chmod = Mock()
    monkeypatch.setattr(helpers, 'chmod_as_parent', chmod)
    processor = PostProcessor(str(source), process_method='move')

    processor.post_process_action(str(source), str(destination_dir), None)

    assert refused
    assert not source.exists()
    assert destination.read_bytes() == b'complete episode'
    chmod.assert_called_once_with(os.fspath(destination))


@pytest.mark.parametrize('method', ['copy', 'move'])
def test_successful_copy_and_fallback_move(tmp_path, monkeypatch, method):
    """Successful copies retain contents and permissions before a move deletes its source."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'complete episode')
    source.chmod(0o640)
    source_mode = stat.S_IMODE(source.stat().st_mode)
    if method == 'move':
        monkeypatch.setattr(os, 'rename', Mock(side_effect=OSError(errno.EXDEV, 'Cross-device link')))
        helpers.move_file(str(source), str(destination))
    else:
        helpers.copy_file(str(source), str(destination))

    assert destination.read_bytes() == b'complete episode'
    assert source.exists() is (method == 'copy')
    assert stat.S_IMODE(destination.stat().st_mode) == source_mode


def test_copymode_failure_remains_nonfatal(tmp_path, monkeypatch):
    """Failure to copy mode bits does not invalidate successfully copied contents."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'complete episode')
    monkeypatch.setattr(shutil, 'copymode', Mock(side_effect=OSError(errno.EPERM, 'Operation not permitted')))

    helpers.copy_file(os.fspath(source), os.fspath(destination))

    assert destination.read_bytes() == source.read_bytes()
