# coding=utf-8
"""AnimeBytes release naming, download safety and cached swarm statistics."""
from datetime import datetime, timedelta, timezone

from medusa.providers.torrent.json.animebytes import AnimeBytes

import pytest


def response(edition='Episode 2', link='https://example.test/42', seeders=5, age=2):
    return {'Groups': [{'SeriesName': 'Example', 'GroupName': 'TV Series', 'EpCount': 12, 'Torrents': [{
        'Property': 'Web | MKV | h264 | 720p | AAC 2.0 | Softsubs (GROUP) | Freeleech',
        'EditionData': {'EditionTitle': edition}, 'Link': link,
        'Seeders': seeders, 'Leechers': 0, 'Size': 1024,
        'UploadTime': (datetime.now(timezone.utc) - timedelta(hours=age)).isoformat(),
    }]}]}


@pytest.mark.parametrize('edition,title', [
    ('Episode 2', 'Example.E02.Web.MKV.h264.720p.AAC2.0-GROUP'),
    ('Season 2', 'Example.S02.Web.MKV.h264.720p.AAC2.0-GROUP'),
    ('Episodes 2-4', 'Example.S01E02-E04.Web.MKV.h264.720p.AAC2.0-GROUP'),
    ('', 'Example.S01E01-E12.Web.MKV.h264.720p.AAC2.0-GROUP'),
])
def test_release_name_preserves_episode_range_and_tags(edition, title):
    results = AnimeBytes().parse(response(edition), 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == title
    assert results[0]['link'] == 'https://example.test/42'
    assert results[0]['size'] == 1024


@pytest.mark.parametrize('link', [None, ''])
def test_missing_download_link_is_never_returned(link):
    assert AnimeBytes().parse(response(link=link), 'RSS') == []


@pytest.mark.parametrize('age,expected', [(0.5, 1), (2, 0)])
def test_only_recent_zero_swarm_entries_get_cache_workaround(age, expected):
    provider = AnimeBytes()
    provider.minseed = 1
    results = provider.parse(response(seeders=0, age=age), 'RSS')
    assert len(results) == expected
    if results:
        assert results[0]['seeders'] == 1


def test_freeleech_only_drops_paid_release():
    provider = AnimeBytes()
    data = response()
    data['Groups'][0]['Torrents'][0]['Property'] = data['Groups'][0]['Torrents'][0]['Property'].replace(' | Freeleech', '')
    assert provider.parse(data, 'RSS') == []


@pytest.mark.parametrize('edition,series_name,count,expected', [
    ('Season 1-2 (1-24)', 'Example', 24, 'Example.1-24.Web.MKV.h264.720p.AAC2.0-GROUP'),
    ('Episode 3', 'Example Season 2', 12, 'Example Season 2.S02.E03.Web.MKV.h264.720p.AAC2.0-GROUP'),
    ('', 'Example', 0, 'Example.S01E01-Unknown.Web.MKV.h264.720p.AAC2.0-GROUP'),
])
def test_multiseason_explicit_season_and_ongoing_packs(edition, series_name, count, expected):
    data = response(edition)
    data['Groups'][0].update(SeriesName=series_name, EpCount=count)
    results = AnimeBytes().parse(data, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == expected


@pytest.mark.parametrize('edition,suffix', [('Episode 3', 'E03'), ('Episodes 2-4', 'E02-E04'), ('', 'E01-E12')])
def test_season_exception_omits_conflicting_season_number(edition, suffix, create_tvshow, monkeypatch):
    from medusa import scene_exceptions
    from medusa.scene_exceptions import TitleException

    series = create_tvshow(indexerid=42, name='Example')
    alias = 'Example Season Two'
    monkeypatch.setitem(scene_exceptions.exceptions_cache, (series.indexer, series.series_id),
                        {2: {TitleException(alias, 2, series.indexer, series.series_id, False)}})
    data = response(edition)
    data['Groups'][0]['SeriesName'] = alias
    results = AnimeBytes().parse(data, 'Episode', show=series)
    assert len(results) == 1
    assert results[0]['title'] == alias + '.' + suffix + '.Web.MKV.h264.720p.AAC2.0-GROUP'


@pytest.mark.parametrize('field,value', [
    ('Property', None), ('Property', 'Web | MKV | Freeleech'), ('Property', 'Web || h264 | 720p | AAC | Freeleech'),
    ('EditionData', None), ('EditionData', {'EditionTitle': 'Episode unknown'}),
    ('EditionData', {'EditionTitle': 'Episodes unknown'}), ('EditionData', {'EditionTitle': 'Season unknown'}),
    ('Seeders', 'invalid'),
])
def test_malformed_torrent_does_not_hide_following_valid_release(field, value):
    from copy import deepcopy

    data = response()
    rows = data['Groups'][0]['Torrents']
    bad = deepcopy(rows[0])
    bad[field] = value
    rows.insert(0, bad)
    results = AnimeBytes().parse(data, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == 'Example.E02.Web.MKV.h264.720p.AAC2.0-GROUP'


def test_unknown_publication_date_preserves_seeded_release():
    data = response()
    data['Groups'][0]['Torrents'][0]['UploadTime'] = 'not a date'
    results = AnimeBytes().parse(data, 'RSS')
    assert len(results) == 1
    assert results[0]['pubdate'] is None
    assert results[0]['seeders'] == 5


def test_empty_group_and_unhandled_special_do_not_hide_valid_group():
    from copy import deepcopy

    data = response()
    special = deepcopy(data['Groups'][0])
    special['GroupName'] = 'TV Special'
    special['Torrents'][0]['EditionData']['EditionTitle'] = ''
    data['Groups'][:0] = [{}, special]
    assert len(AnimeBytes().parse(data, 'RSS')) == 1


def test_paid_torrent_is_available_when_freeleech_filter_disabled():
    provider = AnimeBytes()
    provider.freeleech = False
    data = response()
    data['Groups'][0]['Torrents'][0]['Property'] = data['Groups'][0]['Torrents'][0]['Property'].replace(' | Freeleech', '')
    results = provider.parse(data, 'Episode')
    assert len(results) == 1
    assert results[0]['link'] == 'https://example.test/42'


@pytest.mark.parametrize('body', ['', 'not json', '{}', '[]', 'null', '{"Matches": 0}'])
def test_invalid_or_empty_api_response_does_not_escape_search(body, requests_mock):
    provider = AnimeBytes()
    endpoint = requests_mock.get(provider.urls['search'], text=body)
    assert provider.search({'RSS': ['']}) == []
    assert endpoint.call_count == 1


def test_api_error_stops_remaining_alias_requests(requests_mock):
    provider = AnimeBytes()
    endpoint = requests_mock.get(provider.urls['search'], json={'error': 'Invalid passkey'})
    assert provider.search({'Episode': ['Example', 'Alias']}) == []
    assert endpoint.call_count == 1


def test_search_then_rss_does_not_filter_rss_by_previous_title(requests_mock):
    provider = AnimeBytes()
    provider.username, provider.passkey = 'test-user', 'test-key'
    data = response()
    data['Matches'] = 1
    endpoint = requests_mock.get(provider.urls['search'], json=data)
    results = provider.search({'Episode': ['Example'], 'RSS': ['']})
    assert len(results) == 2
    first, second = endpoint.request_history
    assert first.qs['searchstr'] == ['example']
    assert 'searchstr' not in second.qs
    assert second.qs['username'] == ['test-user']
    assert second.qs['torrent_pass'] == ['test-key']
