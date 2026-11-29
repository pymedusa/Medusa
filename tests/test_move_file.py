# coding=utf-8
"""Regression tests for safe file moves."""
from __future__ import unicode_literals

import errno

from medusa import helpers

from mock.mock import Mock

import pytest


@pytest.mark.parametrize('cross_device', [False, True])
def test_move_preserves_contents_and_sets_group(tmp_path, monkeypatch, cross_device):
    """The standard-library move handles both renames and cross-device copies."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'episode content')
    if cross_device:
        monkeypatch.setattr(helpers.os, 'rename', Mock(side_effect=OSError(errno.EXDEV, 'Cross-device link')))
    fix_group = Mock()
    monkeypatch.setattr(helpers, 'fix_set_group_id', fix_group)

    helpers.move_file(str(source), str(destination))

    assert not source.exists()
    assert destination.read_bytes() == b'episode content'
    fix_group.assert_called_once_with(str(destination))


@pytest.mark.parametrize('error_number', [errno.ENOSPC, errno.EIO, errno.EACCES])
def test_failed_cross_device_copy_preserves_source(tmp_path, monkeypatch, error_number):
    """A failed copy must propagate and must never delete the original file."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'irreplaceable episode content')
    monkeypatch.setattr(helpers.os, 'rename', Mock(side_effect=OSError(errno.EXDEV, 'Cross-device link')))
    error = OSError(error_number, 'Copy failed')
    copy = Mock(side_effect=error)
    monkeypatch.setattr(helpers.shutil, 'copyfile', copy)
    fix_group = Mock()
    monkeypatch.setattr(helpers, 'fix_set_group_id', fix_group)

    with pytest.raises(OSError) as raised:
        helpers.move_file(str(source), str(destination))

    assert raised.value is error
    assert source.read_bytes() == b'irreplaceable episode content'
    assert not destination.exists()
    assert copy.call_count == 1
    fix_group.assert_not_called()


def test_missing_source_preserves_existing_destination(tmp_path, monkeypatch):
    """Another processor removing the source must not cause a second copy attempt."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    destination.write_bytes(b'already processed')
    fallback = Mock()
    monkeypatch.setattr(helpers, 'copy_file', fallback)

    with pytest.raises(FileNotFoundError):
        helpers.move_file(str(source), str(destination))

    assert destination.read_bytes() == b'already processed'
    fallback.assert_not_called()


def test_source_disappearing_after_copy_does_not_retry(tmp_path, monkeypatch):
    """Keep the copied destination when another process removes the source mid-move."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'episode content')
    monkeypatch.setattr(helpers.os, 'rename', Mock(side_effect=OSError(errno.EXDEV, 'Cross-device link')))
    original_copy = helpers.shutil.copyfile

    def copy_then_remove(src, dst, **kwargs):
        result = original_copy(src, dst, **kwargs)
        source.unlink()
        return result

    monkeypatch.setattr(helpers.shutil, 'copyfile', copy_then_remove)
    fallback = Mock()
    monkeypatch.setattr(helpers, 'copy_file', fallback)

    with pytest.raises(FileNotFoundError):
        helpers.move_file(str(source), str(destination))

    assert destination.read_bytes() == b'episode content'
    fallback.assert_not_called()


def test_group_error_after_move_does_not_retry(tmp_path, monkeypatch):
    """Permission adjustment failures must not restart an already completed move."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'episode content')
    error = OSError(errno.EACCES, 'Group update failed')
    monkeypatch.setattr(helpers, 'fix_set_group_id', Mock(side_effect=error))
    fallback = Mock()
    monkeypatch.setattr(helpers, 'copy_file', fallback)

    with pytest.raises(OSError) as raised:
        helpers.move_file(str(source), str(destination))

    assert raised.value is error
    assert not source.exists()
    assert destination.read_bytes() == b'episode content'
    fallback.assert_not_called()
