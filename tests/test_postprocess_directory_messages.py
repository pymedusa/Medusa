# coding=utf-8
"""Regression tests for post-processing directory validation messages."""
from __future__ import unicode_literals

import logging
from types import SimpleNamespace

from medusa import app, process_tv
from medusa.logger.adapters.style import CustomBraceAdapter

from mock.mock import Mock

import pytest


@pytest.fixture
def runner(monkeypatch, caplog):
    """Isolate directory validation from processing and application log settings."""
    processor = process_tv.PostProcessorRunner()
    monkeypatch.setattr(app, 'post_processor_scheduler', SimpleNamespace(action=processor))
    monkeypatch.setattr(process_tv, 'log', CustomBraceAdapter(logging.getLogger('test.postprocess_directory')))
    caplog.set_level(logging.WARNING, logger='test.postprocess_directory')
    result = Mock(failed=False, output='Processing finished')
    result.process.return_value = result.output
    factory = Mock(return_value=result)
    monkeypatch.setattr(process_tv, 'ProcessResult', factory)
    return processor, factory


@pytest.mark.parametrize('directory', ['', None])
def test_missing_configuration_explains_settings(runner, monkeypatch, caplog, directory):
    """Scheduled scans without a configured directory should explain both options."""
    processor, factory = runner
    monkeypatch.setattr(app, '_TV_DOWNLOAD_DIR', directory)

    message = processor.run()

    assert 'no post-processing directory configured' in message
    assert 'Config > Post-Processing' in message
    assert 'disable Scheduled Post-Processor' in message
    assert caplog.records[-1].getMessage() == message
    assert caplog.records[-1].levelno == logging.WARNING
    factory.assert_not_called()
    assert processor.amActive is False


@pytest.mark.parametrize('directory', ['', None])
def test_empty_explicit_path_does_not_give_scheduling_advice(runner, monkeypatch, caplog, tmp_path, directory):
    """An explicit empty path must not fall back to a valid configured directory."""
    processor, factory = runner
    monkeypatch.setattr(app, '_TV_DOWNLOAD_DIR', str(tmp_path))

    message = processor.run(path=directory)

    assert 'Provide an existing directory' in message
    assert 'Scheduled' not in message
    assert caplog.records[-1].getMessage() == message
    factory.assert_not_called()


@pytest.mark.parametrize('explicit', [False, True])
@pytest.mark.parametrize('path_kind', ['missing', 'file'])
def test_unavailable_directory_reports_the_path(runner, monkeypatch, caplog, tmp_path, explicit, path_kind):
    """Invalid configured or explicit paths should not be mistaken for empty settings."""
    processor, factory = runner
    path = tmp_path / 'downloads'
    if path_kind == 'file':
        path.write_text('not a directory')
    monkeypatch.setattr(app, '_TV_DOWNLOAD_DIR', str(path))

    message = processor.run(**({'path': str(path)} if explicit else {}))

    assert str(path) in message
    assert 'does not exist or is unavailable' in message
    assert 'accessible to Medusa' in message
    assert 'disable Scheduled' not in message
    assert caplog.records[-1].getMessage() == message
    factory.assert_not_called()


@pytest.mark.parametrize('explicit', [False, True])
def test_valid_directory_still_processes(runner, monkeypatch, caplog, tmp_path, explicit):
    """Both entry styles retain normal processing and argument forwarding."""
    processor, factory = runner
    monkeypatch.setattr(app, '_TV_DOWNLOAD_DIR', str(tmp_path))
    options = {'path': str(tmp_path)} if explicit else {}

    assert processor.run(force=True, process_method='copy', **options) == 'Processing finished'

    factory.assert_called_once_with(str(tmp_path), 'copy', failed=False)
    factory.return_value.process.assert_called_once_with(force=True)
    assert processor.amActive is False
    assert not caplog.records


def test_relative_directory_message_includes_path(runner, monkeypatch, caplog, tmp_path):
    """A rejected relative directory should identify the path to correct."""
    processor, factory = runner
    (tmp_path / 'downloads').mkdir()
    monkeypatch.chdir(tmp_path)

    message = processor.run(path='downloads')

    assert 'absolute directory path: downloads' in message
    assert caplog.records[-1].getMessage() == message
    factory.assert_not_called()
