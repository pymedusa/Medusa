# coding=utf-8
"""A file that can't be post-processed is not always a failed download."""
from __future__ import unicode_literals

import os

from medusa import app
from medusa.helper.exceptions import (
    EpisodePostProcessingFailedException,
    EpisodePostProcessingNotAnUpgradeException,
    EpisodePostProcessingUnidentifiedException,
)
from medusa.process_tv import PostProcessQueueItem, ProcessResult

from mock.mock import Mock

import pytest


@pytest.mark.parametrize('exception, failed_download', [
    # The episode in the library is at least as good: a duplicate, not a failure.
    (EpisodePostProcessingNotAnUpgradeException('File exists. Marking it unsafe to replace.'), False),
    # An extra in a season pack (NCOP, NCED, ...): there is no episode to fail.
    (EpisodePostProcessingUnidentifiedException('Not enough information to determine what episode this is'), False),
    # Anything else that makes the processing fail, still is a failed download.
    (EpisodePostProcessingFailedException('Unable to move the files to their new home'), True),
])
@pytest.mark.parametrize('single_resource', [False, True])
def test_only_a_failed_download_is_handled_as_one(create_file, monkeypatch, exception, failed_download, single_resource):
    path = create_file('downloads/release/show.name.s01e01.mkv')
    directory = os.path.dirname(path)
    resource = os.path.basename(path)
    processor = Mock(_output=[], **{'process.side_effect': exception})
    failed_processor = Mock(output='', **{'process.return_value': True})
    failed_processor_class = Mock(return_value=failed_processor)
    monkeypatch.setattr(app, 'USE_FAILED_DOWNLOADS', True)
    monkeypatch.setattr(app, 'DELETE_FAILED', False)
    monkeypatch.setattr(app, 'POSTPONE_IF_SYNC_FILES', False)
    monkeypatch.setattr(app, 'POSTPONE_IF_NO_SUBS', False)
    monkeypatch.setattr('medusa.process_tv.post_processor.PostProcessor', Mock(return_value=processor))
    monkeypatch.setattr('medusa.process_tv.failed_processor.FailedProcessor', failed_processor_class)
    monkeypatch.setattr(ProcessResult, 'already_postprocessed', Mock(return_value=False))
    monkeypatch.setattr(PostProcessQueueItem, 'update_resource', Mock())
    item = PostProcessQueueItem(
        path=directory, resource_name=resource, info_hash='test-hash',
        process_method='copy', process_single_resource=single_resource
    )

    result = item.process_path()

    # The file is not processed either way: it is reported as missed.
    assert result.result is False
    assert result.succeeded is False
    assert any(str(exception) in missed for missed in result.missed_files)
    # Only a real failure leads to marking the episodes as failed and searching them again.
    if failed_download:
        failed_processor_class.assert_called_once()
    else:
        failed_processor_class.assert_not_called()


def test_the_exceptions_are_post_processing_failures():
    """Callers that catch the failure keep catching them."""
    assert issubclass(EpisodePostProcessingNotAnUpgradeException, EpisodePostProcessingFailedException)
    assert issubclass(EpisodePostProcessingUnidentifiedException, EpisodePostProcessingFailedException)
