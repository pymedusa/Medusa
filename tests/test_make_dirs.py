# coding=utf-8
"""Regression coverage for concurrent directory creation (#10547)."""

import errno
import os
from types import SimpleNamespace

from medusa import helpers, notifiers

from mock import DEFAULT, Mock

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


@pytest.fixture
def creator(filesystem):
    """Return the wrapped OS call used by this platform."""
    return filesystem.makedirs if filesystem.name == 'nt' else filesystem.mkdir


def assert_directory_setup(expected):
    """Check that permissions and indexing both cover exactly the new directories."""
    for action in (helpers.chmod_as_parent, notifiers.synoindex_notifier.addFolder):
        assert [call.args[0] for call in action.call_args_list] == expected


@pytest.mark.parametrize('race_at_parent', [False, True])
def test_concurrent_directory_creation_succeeds(filesystem, creator, race_at_parent, tmp_path):
    """Another creator may win at the destination or an intermediate directory."""
    parent = str(tmp_path / 'downloads')
    destination = os.path.join(parent, 'series')
    competing_path = parent if race_at_parent else destination

    def create_with_competitor(path, *args, **kwargs):
        if filesystem.name == 'nt' or os.path.normpath(path) == competing_path:
            os.makedirs(competing_path)
        return DEFAULT

    creator.side_effect = create_with_competitor

    assert helpers.make_dirs(destination) is True
    assert os.path.isdir(destination)
    helpers.log.error.assert_not_called()
    created_by_medusa = destination if race_at_parent else parent
    assert_directory_setup([created_by_medusa] if filesystem.name == 'posix' else [])


def test_new_directories_keep_permissions_and_notifications(filesystem, tmp_path):
    """Directories created by Medusa still receive the existing setup steps."""
    parent = str(tmp_path / 'downloads')
    destination = os.path.join(parent, 'series')

    assert helpers.make_dirs(destination) is True
    assert os.path.isdir(destination)
    assert_directory_setup([parent, destination] if filesystem.name == 'posix' else [])


def test_existing_directory_is_untouched(filesystem):
    """An existing directory needs no creation, permissions, or notification."""
    os.mkdir('downloads')

    assert helpers.make_dirs('downloads') is True
    filesystem.mkdir.assert_not_called()
    filesystem.makedirs.assert_not_called()
    assert_directory_setup([])


@pytest.mark.parametrize('concurrent', [False, True])
@pytest.mark.parametrize('destination', ['downloads', os.path.join('downloads', 'series')])
def test_file_conflict_still_fails(creator, concurrent, destination, tmp_path):
    """A file blocking the destination or a parent must survive the failed creation."""
    conflict = tmp_path / 'downloads'

    if concurrent:
        def create_with_conflict(path, *args, **kwargs):
            conflict.write_bytes(b'keep this file')
            return DEFAULT

        creator.side_effect = create_with_conflict
    else:
        conflict.write_bytes(b'keep this file')

    assert helpers.make_dirs(destination) is False
    assert conflict.read_bytes() == b'keep this file'
    helpers.log.error.assert_called_once()
    assert_directory_setup([])


def test_permission_failure_is_not_ignored(creator):
    """Permission failures must still report failure without running setup steps."""
    creator.side_effect = PermissionError(errno.EACCES, 'Permission denied')

    assert helpers.make_dirs('downloads') is False
    assert not os.path.exists('downloads')
    helpers.log.error.assert_called_once()
    assert_directory_setup([])


@pytest.mark.parametrize('filesystem', ['posix'], indirect=True)
def test_setup_error_after_creation(filesystem):
    """A FileExistsError from permission setup must still fail the operation."""
    helpers.chmod_as_parent.side_effect = FileExistsError(errno.EEXIST, 'Already exists')

    assert helpers.make_dirs('downloads') is False
    assert os.path.isdir('downloads')
    helpers.log.error.assert_called_once()
    notifiers.synoindex_notifier.addFolder.assert_not_called()


@pytest.mark.parametrize('filesystem', ['posix'], indirect=True)
def test_relative_directory_has_a_parent_for_chmod(filesystem):
    """Permission inheritance needs the parent path even for a single relative name."""
    assert helpers.make_dirs('downloads')
    child, = helpers.chmod_as_parent.call_args.args
    assert os.path.samefile(os.path.dirname(child), '.')
