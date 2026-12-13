"""Cleanup reuses traversal and leaves concurrent additions intact."""
import errno
import os
from unittest.mock import Mock

from medusa import helpers, notifiers
import pytest


@pytest.fixture
def notify(monkeypatch):
    notification = Mock()
    monkeypatch.setattr(notifiers.synoindex_notifier, 'deleteFolder', notification)
    return notification


def test_cleanup_nested_empty_folders_preserves_files_and_kept_directory(tmp_path, monkeypatch, notify):
    (tmp_path / 'empty' / 'nested').mkdir(parents=True)
    (tmp_path / 'kept').mkdir()
    (tmp_path / 'media').mkdir()
    (tmp_path / 'media' / 'episode.mkv').touch()
    monkeypatch.setattr(helpers.os, 'listdir', Mock(side_effect=AssertionError('Redundant directory listing')))
    helpers.delete_empty_folders(str(tmp_path), str(tmp_path / 'kept'))
    assert not (tmp_path / 'empty').exists()
    assert (tmp_path / 'kept').is_dir()
    assert (tmp_path / 'media' / 'episode.mkv').exists()
    assert tmp_path.is_dir()
    assert notify.call_count == 2


def test_file_arriving_before_removal_is_preserved(tmp_path, monkeypatch, notify):
    folder = tmp_path / 'season'
    folder.mkdir()
    remove = os.rmdir
    def arriving(path):
        (folder / 'new.mkv').touch()
        remove(path)
    monkeypatch.setattr(helpers.os, 'rmdir', arriving)
    helpers.delete_empty_folders(str(tmp_path))
    assert (folder / 'new.mkv').exists()
    notify.assert_not_called()


@pytest.mark.parametrize('error', [errno.EACCES, errno.EIO, errno.ESTALE])
def test_failed_removal_does_not_notify(tmp_path, monkeypatch, notify, error):
    folder = tmp_path / 'season'
    folder.mkdir()
    monkeypatch.setattr(helpers.os, 'rmdir', Mock(side_effect=OSError(error, 'unavailable')))
    helpers.delete_empty_folders(str(tmp_path))
    assert folder.is_dir()
    notify.assert_not_called()
