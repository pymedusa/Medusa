# coding=utf-8
"""Regression tests for Trakt recommendation fetch failures."""

from types import SimpleNamespace

from medusa import app, generic_update_queue
from medusa.helpers import trakt as trakt_helpers
from medusa.show.recommendations import trakt

from mock.mock import Mock

import pytest

from requests.exceptions import ConnectionError, ReadTimeout

from trakt.errors import ForbiddenException


@pytest.fixture
def recommendations(monkeypatch):
    """Keep network, cache, and database work isolated from the fetch lifecycle."""
    monkeypatch.setattr(app, 'TRAKT_BLACKLIST_NAME', 'blocked')
    provider = trakt.TraktPopular.__new__(trakt.TraktPopular)
    provider.get_removed_from_medusa = Mock(return_value=[7])
    saved = [Mock(), Mock()]
    provider._create_recommended_show = Mock(side_effect=saved)
    user = Mock()
    user.get_list.return_value = []
    monkeypatch.setattr(trakt, 'get_trakt_user', Mock(return_value=user))
    collection = Mock(return_value=[Mock(tvdb=1), Mock(tvdb=2)])
    monkeypatch.setattr(trakt_helpers.tv, 'popular_shows', collection)
    monkeypatch.setattr(trakt.missing_posters, 'clean', Mock())
    monkeypatch.setattr(trakt, 'log', Mock())
    return SimpleNamespace(provider=provider, user=user, collection=collection, saved=saved)


@pytest.mark.parametrize('stage', ['removed', 'blacklist', 'collection', 'details'])
@pytest.mark.parametrize('error_type', [ReadTimeout, ConnectionError])
def test_network_failure_preserves_original_error(recommendations, stage, error_type):
    """Failures before or during processing must not turn into unbound-local errors."""
    job = recommendations
    error = error_type('Trakt is unavailable')
    if stage == 'removed':
        job.provider.get_removed_from_medusa.side_effect = error
    elif stage == 'blacklist':
        job.user.get_list.side_effect = error
    elif stage == 'collection':
        job.collection.side_effect = error
    else:
        job.provider._create_recommended_show.side_effect = [job.saved[0], error]

    with pytest.raises(error_type) as caught:
        job.provider.fetch_popular_shows('popular')

    assert caught.value is error
    trakt.log.warning.assert_called_once()
    trakt.log.exception.assert_not_called()
    if stage == 'details':
        job.saved[0].save_to_db.assert_called_once_with()
    else:
        job.saved[0].save_to_db.assert_not_called()
    job.saved[1].save_to_db.assert_not_called()


def test_collection_authorization_error_is_not_swallowed(recommendations):
    """Keep authentication failures distinguishable from an empty recommendation list."""
    error = ForbiddenException()
    recommendations.collection.side_effect = error

    with pytest.raises(ForbiddenException) as caught:
        recommendations.provider.fetch_popular_shows('popular')

    assert caught.value is error
    trakt.log.exception.assert_not_called()


def test_unexpected_error_retains_traceback(recommendations):
    """Programming or data errors must remain visible rather than returning partial success."""
    error = ValueError('Invalid show data')
    recommendations.provider._create_recommended_show.side_effect = error

    with pytest.raises(ValueError) as caught:
        recommendations.provider.fetch_popular_shows('popular')

    assert caught.value is error
    trakt.log.exception.assert_called_once()


@pytest.mark.parametrize('blacklist_name', ['', 'blocked'])
def test_successful_fetch_preserves_results(recommendations, monkeypatch, blacklist_name):
    """Successful fetches still save shows and return the existing result tuple."""
    monkeypatch.setattr(app, 'TRAKT_BLACKLIST_NAME', blacklist_name)
    job = recommendations

    result = job.provider.fetch_popular_shows('popular')

    assert result == (bool(blacklist_name), job.saved, [7])
    for show in job.saved:
        show.save_to_db.assert_called_once_with()
    trakt.log.warning.assert_not_called()
    trakt.log.exception.assert_not_called()


def test_queue_handles_timeout_and_stops_remaining_trakt_lists(recommendations, monkeypatch):
    """The existing queue boundary handles a failed refresh without another crash."""
    monkeypatch.setattr(app, 'USE_TRAKT', True)
    monkeypatch.setattr(app, 'CACHE_RECOMMENDED_TRAKT_LISTS', ['popular', 'trending'])
    monkeypatch.setattr(generic_update_queue, 'TraktPopular', Mock(return_value=recommendations.provider))
    log = Mock()
    monkeypatch.setattr(generic_update_queue, 'log', log)
    error = ReadTimeout('Trakt is unavailable')
    recommendations.provider.get_removed_from_medusa.side_effect = error
    item = generic_update_queue.RecommendedShowQueueItem(
        generic_update_queue.GenericQueueActions.UPDATE_RECOMMENDED_LIST_TRAKT)

    item._get_trakt_shows()

    recommendations.provider.get_removed_from_medusa.assert_called_once_with()
    assert log.warning.call_args[0][1] == {'trakt_list': 'popular', 'error': error}
