# coding=utf-8
"""Regression coverage for concurrent directory creation (#10547)."""

import errno
import os
from types import SimpleNamespace

from medusa import helpers, notifiers

from mock import Mock

import pytest


@pytest.fixture(params=['nt', 'posix'])
def filesystem(request, tmp_path, monkeypatch):
    """Exercise both creation paths without changing the host's global os module."""
    monkeypatch.chdir(tmp_path)
    filesystem = SimpleNamespace(name=request.param, path=os.path,
                                 mkdir=Mock(wraps=os.mkdir), makedirs=Mock(wraps=os.makedirs))
    monkeypatch.setattr(helpers, 'os', filesystem)
    monkeypatch.setattr(helpers, 'chmod_as_parent', Mock())
    monkeypatch.setattr(notifiers.synoindex_notifier, 'addFolder', Mock())
    monkeypatch.setattr(helpers, 'log', Mock())
    return filesystem


@pytest.mark.parametrize('race_at_parent', [False, True])
def test_concurrent_directory_creation_succeeds(filesystem, race_at_parent):
    """Another creator may win at the destination or an intermediate directory."""
    destination = os.path.join('downloads', 'series')
    competing_path = 'downloads' if race_at_parent else destination
    operation = os.makedirs if filesystem.name == 'nt' else os.mkdir

    def create_with_competitor(path, *args, **kwargs):
        if filesystem.name == 'nt' or os.path.normpath(path) == competing_path:
            os.makedirs(competing_path)
        return operation(path, *args, **kwargs)

    creator = filesystem.makedirs if filesystem.name == 'nt' else filesystem.mkdir
    creator.side_effect = create_with_competitor

    assert helpers.make_dirs(destination) is True
    assert os.path.isdir(destination)
    helpers.log.error.assert_not_called()
    changed = [call.args[0] for call in helpers.chmod_as_parent.call_args_list]
    notified = [os.path.normpath(call.args[0]) for call in notifiers.synoindex_notifier.addFolder.call_args_list]
    expected = ([destination] if race_at_parent else ['downloads']) if filesystem.name == 'posix' else []
    assert changed == notified == expected


def test_new_directories_keep_permissions_and_notifications(filesystem):
    """Directories created by Medusa still receive the existing setup steps."""
    destination = os.path.join('downloads', 'series')

    assert helpers.make_dirs(destination) is True
    assert os.path.isdir(destination)
    changed = [call.args[0] for call in helpers.chmod_as_parent.call_args_list]
    notified = [os.path.normpath(call.args[0]) for call in notifiers.synoindex_notifier.addFolder.call_args_list]
    expected = ['downloads', destination] if filesystem.name == 'posix' else []
    assert changed == notified == expected


def test_existing_directory_is_untouched(filesystem):
    """An existing directory needs no creation, permissions, or notification."""
    os.mkdir('downloads')

    assert helpers.make_dirs('downloads') is True
    filesystem.mkdir.assert_not_called()
    filesystem.makedirs.assert_not_called()
    helpers.chmod_as_parent.assert_not_called()
    notifiers.synoindex_notifier.addFolder.assert_not_called()


@pytest.mark.parametrize('concurrent', [False, True])
def test_file_conflict_still_fails(filesystem, concurrent):
    """Only existing directories are safe to accept; preserve conflicting files."""
    def create_file():
        with open('downloads', 'wb') as handle:
            handle.write(b'keep this file')

    if concurrent:
        operation = os.makedirs if filesystem.name == 'nt' else os.mkdir

        def create_with_conflict(path, *args, **kwargs):
            create_file()
            return operation(path, *args, **kwargs)

        creator = filesystem.makedirs if filesystem.name == 'nt' else filesystem.mkdir
        creator.side_effect = create_with_conflict
    else:
        create_file()

    assert helpers.make_dirs('downloads') is False
    with open('downloads', 'rb') as handle:
        assert handle.read() == b'keep this file'
    helpers.log.error.assert_called_once()
    helpers.chmod_as_parent.assert_not_called()
    notifiers.synoindex_notifier.addFolder.assert_not_called()


def test_permission_failure_is_not_ignored(filesystem):
    """Permission failures must still report failure without running setup steps."""
    creator = filesystem.makedirs if filesystem.name == 'nt' else filesystem.mkdir
    creator.side_effect = PermissionError(errno.EACCES, 'Permission denied')

    assert helpers.make_dirs('downloads') is False
    assert not os.path.exists('downloads')
    helpers.log.error.assert_called_once()
    helpers.chmod_as_parent.assert_not_called()
    notifiers.synoindex_notifier.addFolder.assert_not_called()
