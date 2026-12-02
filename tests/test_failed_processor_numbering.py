# coding=utf-8
"""Regression tests for failed downloads with unresolved season numbering."""

import os

from medusa import app
from medusa.failed_processor import FailedProcessor
from medusa.helper.exceptions import FailedPostProcessingFailedException
from medusa.name_parser.parser import NameParser, ParseResult
from medusa.process_tv import ProcessResult

from mock.mock import Mock, call

import pytest


RELEASE = '[Group] Example Show - 12 [720p].mkv'


@pytest.fixture
def retry_queue(monkeypatch):
    """Observe retry scheduling without running a background search."""
    scheduler = Mock()
    monkeypatch.setattr(app, 'forced_search_queue_scheduler', scheduler)
    queue_item = Mock()
    monkeypatch.setattr('medusa.failed_processor.FailedQueueItem', queue_item)
    return scheduler.action.add_item, queue_item


@pytest.fixture
def unresolved_show(create_tvshow, monkeypatch):
    """Leave an anime-style release without a season mapping for a normal show."""
    show = create_tvshow(indexerid=123, name='Example Show', anime=0, scene=0)
    monkeypatch.setattr('medusa.name_parser.parser.helpers.get_show', Mock(return_value=show))
    monkeypatch.setattr('medusa.name_parser.parser.scene_exceptions.get_season_from_name', Mock(return_value=None))
    monkeypatch.setattr('medusa.scene_numbering.get_custom_numbering', Mock(return_value=None))
    monkeypatch.setattr('medusa.name_parser.parser.helpers.get_all_episodes_from_absolute_number',
                        Mock(return_value=(None, [])))
    return show


def test_unresolved_anime_style_release(unresolved_show, retry_queue):
    """The real parser can return episode numbers with no usable season."""
    parsed = NameParser().parse(RELEASE, use_cache=False, cache_result=False)
    assert parsed.series is unresolved_show
    assert parsed.season_number is None
    assert parsed.episode_numbers == [12]
    assert parsed.ab_episode_numbers == [12]
    processor = FailedProcessor('', RELEASE)

    with pytest.raises(FailedPostProcessingFailedException, match='Unable to determine a season'):
        processor.process()

    assert RELEASE.rpartition('.')[0] in processor.output
    assert 'Unable to determine a season' in processor.output
    retry_queue[0].assert_not_called()
    retry_queue[1].assert_not_called()


@pytest.mark.parametrize('episode_numbers', [[12], []])
def test_missing_season_never_looks_up_episodes(monkeypatch, retry_queue, episode_numbers):
    """Missing seasons must not construct invalid episodes or select the entire show."""
    series = Mock()
    parsed = ParseResult({}, season_number=None, episode_numbers=episode_numbers)
    parsed.series = series
    monkeypatch.setattr(NameParser, 'parse', Mock(return_value=parsed))

    with pytest.raises(FailedPostProcessingFailedException, match='Unable to determine a season'):
        FailedProcessor('', RELEASE).process()

    series.get_episode.assert_not_called()
    series.get_all_episodes.assert_not_called()
    retry_queue[0].assert_not_called()
    retry_queue[1].assert_not_called()


@pytest.mark.parametrize('direct_file', [False, True])
@pytest.mark.parametrize('delete_failed', [False, True])
def test_unresolved_release_preserves_download(
        create_file, unresolved_show, retry_queue, monkeypatch, direct_file, delete_failed):
    """Existing failure handling keeps the download and reports the numbering problem."""
    path = create_file('downloads/release/' + RELEASE, lines=[b'failed download'])
    sibling = create_file('downloads/release/another-episode.mkv', lines=[b'other download'])
    target = path if direct_file else os.path.dirname(path)
    monkeypatch.setattr(app, 'USE_FAILED_DOWNLOADS', True)
    monkeypatch.setattr(app, 'DELETE_FAILED', delete_failed)
    result = ProcessResult(target)
    delete_folder = Mock(wraps=result.delete_folder)
    monkeypatch.setattr(result, 'delete_folder', delete_folder)

    result.process_failed(target, resource_name=RELEASE)

    assert os.path.isfile(path)
    assert os.path.isfile(sibling)
    delete_folder.assert_not_called()
    retry_queue[0].assert_not_called()
    retry_queue[1].assert_not_called()
    assert 'Failed Download Processing failed:' in result.output
    assert 'Unable to determine a season' in result.output
    assert RELEASE.rpartition('.')[0] in result.output
    assert 'Failed Download Processing succeeded:' not in result.output


@pytest.mark.parametrize('season, numbers', [
    (1, [2]),
    (1, [2, 3]),
    (1, []),
    (0, [1]),
    (1, [0]),
    (0, []),
])
def test_valid_numbering_queues_expected_episodes(monkeypatch, retry_queue, season, numbers):
    """Known seasons still support single episodes, multi-episodes, packs and specials."""
    series = Mock()
    episodes = [Mock(series=series, season=season, episode=number) for number in (numbers or [1, 2])]
    series.get_episode.side_effect = episodes
    series.get_all_episodes.return_value = episodes
    parsed = ParseResult({}, season_number=season, episode_numbers=numbers)
    parsed.series = series
    monkeypatch.setattr(NameParser, 'parse', Mock(return_value=parsed))

    assert FailedProcessor('', 'Example.Show.nzb').process() is True

    if numbers:
        assert series.get_episode.call_args_list == [call(season, number) for number in numbers]
        series.get_all_episodes.assert_not_called()
    else:
        series.get_episode.assert_not_called()
        series.get_all_episodes.assert_called_once_with(season)
    retry_queue[1].assert_called_once_with(series, episodes)
    retry_queue[0].assert_called_once_with(retry_queue[1].return_value)


def test_supplied_episodes_bypass_release_parsing(monkeypatch, retry_queue):
    """Download-handler episode metadata remains sufficient to schedule a retry."""
    series = Mock()
    episodes = [Mock(series=series, season=1, episode=12)]
    parse = Mock()
    monkeypatch.setattr(NameParser, 'parse', parse)

    assert FailedProcessor('', RELEASE, episodes=episodes).process() is True

    parse.assert_not_called()
    retry_queue[1].assert_called_once_with(series, episodes)
    retry_queue[0].assert_called_once_with(retry_queue[1].return_value)
