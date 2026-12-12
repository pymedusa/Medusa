"""Verify TMDB's date-based changes through the bundled tmdbsimple client."""
from datetime import datetime, timezone

from medusa.indexers.base import NO_SERIES_CHANGES
from medusa.indexers.exceptions import IndexerException
from medusa.indexers.tmdb import api

import pytest

from requests import Session


BASE = 'https://api.themoviedb.org/3'
SINCE = int(datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc).timestamp())


@pytest.fixture
def tmdb(monkeypatch, requests_mock):
    monkeypatch.setattr(api.time, 'time', lambda: SINCE + 3600)
    monkeypatch.setattr(api, 'TMDB_API_KEY', 'test')
    monkeypatch.setattr(api.tmdb, 'API_KEY', 'test')
    monkeypatch.setattr(api.tmdb, 'REQUESTS_SESSION', None)
    requests_mock.get(BASE + '/configuration', json={'images': {}})
    return api.Tmdb(session=Session())


def test_change_windows_use_utc_and_include_today(tmdb):
    assert list(tmdb._change_windows(SINCE, 0)) == []
    assert list(tmdb._change_windows(SINCE, 1)) == [('2026-10-25', '2026-10-26')]
    assert list(tmdb._change_windows(SINCE - 14 * 86400, 3)) == [
        ('2026-10-11', '2026-10-25'), ('2026-10-25', '2026-10-26'),
    ]


def test_changes_list_follows_pages_and_deduplicates_ids(tmdb, requests_mock):
    path = BASE + '/tv/changes'
    requests_mock.get(path + '?page=1', json={'total_pages': 2, 'results': [{'id': 42}]})
    requests_mock.get(path + '?page=2', json={'total_pages': 2, 'results': [{'id': 42}, {'id': 99}]})

    assert sorted(tmdb.get_last_updated_series(SINCE)) == [42, 99]


def test_only_new_items_across_pages_count(tmdb, requests_mock):
    old = {'time': '2026-10-25 00:30:00 UTC', 'value': {'season_number': 1}}
    new = {'time': '2026-10-25 00:30:01 UTC', 'value': {'season_number': 0}}
    path = BASE + '/tv/2710/changes'
    requests_mock.get(path + '?page=1', json={'total_pages': 2, 'changes': [{'key': 'season', 'items': [old]}]})
    requests_mock.get(path + '?page=2', json={'total_pages': 2, 'changes': [{'key': 'season', 'items': [new, new]}]})
    requests_mock.get(BASE + '/tv/4589/changes', json={'changes': []})

    assert tmdb.get_last_updated_seasons([2710, 4589], SINCE) == {2710: [0], 4589: NO_SERIES_CHANGES}


@pytest.mark.parametrize('payload', [{}, {'changes': None}, {'changes': [{'key': 'images', 'items': [{}]}]}])
def test_invalid_details_do_not_become_a_full_update(tmdb, requests_mock, payload):
    requests_mock.get(BASE + '/tv/2710/changes', json=payload)
    with pytest.raises(IndexerException, match='2710'):
        tmdb.get_last_updated_seasons([2710], SINCE)
