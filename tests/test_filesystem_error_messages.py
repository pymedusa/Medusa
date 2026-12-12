# coding=utf-8
"""Regression tests for file-operation diagnostics."""
from __future__ import unicode_literals

import errno
import logging

from medusa import exception_handler, helpers
from medusa.logger.adapters.style import BraceAdapter
from medusa.metadata import generic

from mock.mock import Mock

import pytest


@pytest.fixture(autouse=True)
def isolated_logger(monkeypatch, caplog):
    """Capture logs independently of the application's logging configuration."""
    logger = logging.getLogger('test.filesystem_errors')
    monkeypatch.setattr(helpers, 'log', BraceAdapter(logger))
    monkeypatch.setattr(generic, 'log', BraceAdapter(logger))
    monkeypatch.setattr(exception_handler, 'logger', logger)
    caplog.set_level(logging.WARNING, logger=logger.name)


@pytest.mark.parametrize('error_number,level', [
    (errno.EIO, logging.ERROR),
    (errno.EACCES, logging.ERROR),
    (errno.ENOSPC, logging.WARNING),
])
def test_copy_failure_includes_both_paths(monkeypatch, caplog, error_number, level):
    """Copy errors retain their severity and do not continue to copy permissions."""
    source = '/source/El joven Sheldon.mkv'
    destination = '/destination/El joven Sheldon.mkv'
    error = OSError(error_number, 'original error details')
    copy = Mock(side_effect=error)
    mode = Mock()
    monkeypatch.setattr(helpers.shutil, 'copyfile', copy)
    monkeypatch.setattr(helpers.shutil, 'copymode', mode)

    with pytest.raises(OSError) as raised:
        helpers.copy_file(source, destination)

    assert raised.value is error
    copy.assert_called_once_with(source, destination)
    mode.assert_not_called()
    assert source in caplog.text
    assert destination in caplog.text
    assert 'original error details' in caplog.text
    assert repr(error) in caplog.text
    assert caplog.records[-1].levelno == level
    assert ('Check the underlying storage or mount and system logs.' in caplog.text) == (error_number == errno.EIO)


def test_successful_copy_still_copies_contents(tmp_path, caplog):
    """Diagnostics must not change successful copying."""
    source = tmp_path / 'source.mkv'
    destination = tmp_path / 'destination.mkv'
    source.write_bytes(b'episode data')

    assert helpers.copy_file(str(source), str(destination)) is None

    assert destination.read_bytes() == source.read_bytes()
    assert not caplog.records


@pytest.mark.parametrize('operation', ['read', 'write'])
@pytest.mark.parametrize('error_number', [errno.EIO, errno.EACCES, errno.ENOENT])
def test_metadata_update_reports_failed_operation(monkeypatch, caplog, tmp_path, operation, error_number):
    """A failed metadata read must not be described as a failed write."""
    path = tmp_path / 'tvshow.nfo'
    path.write_text('<tvshow><id>123</id></tvshow>')
    metadata = generic.GenericMetadata(show_metadata=True)
    monkeypatch.setattr(metadata, '_has_show_metadata', Mock(return_value=True))
    monkeypatch.setattr(metadata, 'get_show_file_path', Mock(return_value=str(path)))
    tree = Mock(wraps=generic.etree.ElementTree(file=str(path)))
    error = OSError(error_number, 'original error details')
    if operation == 'read':
        monkeypatch.setattr(generic.io, 'open', Mock(side_effect=error))
    else:
        tree.write.side_effect = error
    monkeypatch.setattr(generic.etree, 'ElementTree', Mock(return_value=tree))
    chmod = Mock()
    monkeypatch.setattr(helpers, 'chmod_as_parent', chmod)

    assert metadata.update_show_indexer_metadata(Mock(indexerid=456)) is None

    assert str(path) in caplog.text
    assert '{0} metadata file'.format(operation) in caplog.text
    if operation == 'read':
        tree.write.assert_not_called()
    else:
        tree.write.assert_called_once_with(str(path), encoding='UTF-8')
    chmod.assert_not_called()
    assert ('Check the underlying storage or mount and system logs.' in caplog.text) == (error_number == errno.EIO)
    if error_number == errno.EIO:
        assert 'original error details' in caplog.text
        assert caplog.records[-1].exc_info[1] is error
    assert caplog.records[-1].levelno == (logging.WARNING if error_number == errno.EACCES else logging.ERROR)


@pytest.mark.parametrize('kind', ['show', 'ep'])
@pytest.mark.parametrize('failure_point', ['write', 'close'])
def test_metadata_creation_io_error_remains_unsuccessful(monkeypatch, caplog, tmp_path, kind, failure_point):
    """Write and close failures retain the original exception and return False."""
    metadata = generic.GenericMetadata()
    path = str(tmp_path / 'episode.nfo')
    data = Mock()
    file_handle = Mock()
    error = OSError(errno.EIO, 'original error details')
    target = data.write if failure_point == 'write' else file_handle.close
    target.side_effect = error
    monkeypatch.setattr(metadata, '_{0}_data'.format(kind), Mock(return_value=data))
    path_method = 'get_show_file_path' if kind == 'show' else 'get_episode_file_path'
    monkeypatch.setattr(metadata, path_method, Mock(return_value=path))
    monkeypatch.setattr(generic.io, 'open', Mock(return_value=file_handle))
    chmod = Mock()
    monkeypatch.setattr(helpers, 'chmod_as_parent', chmod)

    assert getattr(metadata, 'write_{0}_file'.format(kind))(Mock()) is False

    assert path in caplog.text
    assert 'Unable to write file' in caplog.text
    assert 'Check the underlying storage or mount and system logs.' in caplog.text
    assert 'original error details' in caplog.text
    assert caplog.records[-1].exc_info[1] is error
    chmod.assert_not_called()
