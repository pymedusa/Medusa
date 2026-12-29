# coding=utf-8
"""Regression tests for Torznab search parameter construction."""
from __future__ import unicode_literals

from types import SimpleNamespace
from unittest.mock import Mock

from medusa.indexers.config import INDEXER_TVDBV2
from medusa.providers.torrent.torznab.torznab import TorznabProvider

RESULT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:torznab="http://torznab.com/schemas/2015/feed">
  <channel>
    <item>
      <title>Example.Show.S01E02.720p.HDTV.x264-GRP</title>
      <enclosure url="magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567" length="0" type="application/x-bittorrent" />
      <torznab:attr name="size" value="734003200" />
      <torznab:attr name="seeders" value="5" />
      <torznab:attr name="peers" value="7" />
      <pubDate>Tue, 01 Dec 2026 12:00:00 +0000</pubDate>
    </item>
  </channel>
</rss>"""
EMPTY_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:torznab="http://torznab.com/schemas/2015/feed">
  <channel></channel>
</rss>"""


def make_provider(caps, aliases=('Example Show',)):
    provider = TorznabProvider(
        'Test',
        url='http://indexer.example/',
        api_key='key',
        cat_ids=['5000'],
        cap_tv_search=list(caps),
    )
    provider.series = Mock()
    provider.session = Mock()
    series = SimpleNamespace(
        name='Example Show',
        air_by_date=False,
        sports=False,
        is_anime=False,
        get_all_possible_names=lambda season=-1: set(aliases),
    )
    episode = SimpleNamespace(
        series=series,
        scene_season=1,
        scene_episode=2,
        airdate=None,
    )
    return provider, episode


def test_query_tvsearch_uses_show_name_and_season_episode():
    provider, episode = make_provider(['q', 'season', 'ep'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    results = provider.search(
        {'Episode': ['Example Show S01E02']}, ep_obj=episode
    )

    assert [result['title'] for result in results] == [
        'Example.Show.S01E02.720p.HDTV.x264-GRP'
    ]
    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'tvsearch'
    assert params['q'] == 'Example Show'
    assert params['season'] == 1
    assert params['ep'] == 2
    assert 'tvdbid' not in params


def test_query_tvsearch_falls_back_to_text_search_without_results():
    provider, episode = make_provider(['q', 'season', 'ep'])
    provider.session.get.side_effect = [
        Mock(text=EMPTY_XML),
        Mock(text=RESULT_XML),
    ]

    results = provider.search(
        {'Episode': ['Example Show S01E02']}, ep_obj=episode
    )

    assert [result['title'] for result in results] == [
        'Example.Show.S01E02.720p.HDTV.x264-GRP'
    ]
    assert provider.session.get.call_count == 2
    first = provider.session.get.call_args_list[0].kwargs['params']
    second = provider.session.get.call_args_list[1].kwargs['params']
    assert first['t'] == 'tvsearch'
    assert first['q'] == 'Example Show'
    assert first['season'] == 1
    assert first['ep'] == 2
    assert second['t'] == 'search'
    assert second['q'] == 'Example Show S01E02'
    assert 'season' not in second
    assert 'ep' not in second


def test_query_tvsearch_tries_show_aliases():
    provider, episode = make_provider(
        ['q', 'season', 'ep'], aliases=('Example Show', 'Scene Name')
    )
    seen = []

    def respond(url, params):
        seen.append(dict(params))
        return Mock(text=EMPTY_XML if len(seen) == 1 else RESULT_XML)

    provider.session.get.side_effect = respond

    results = provider.search(
        {'Episode': ['Example Show S01E02']}, ep_obj=episode
    )

    assert len(results) == 1
    assert [params['q'] for params in seen] == [
        'Example Show',
        'Scene Name',
    ]
    assert all(params['t'] == 'tvsearch' for params in seen)


def test_query_tvsearch_season_mode_sends_season_only():
    provider, episode = make_provider(['q', 'season', 'ep'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Season': ['Example Show S01']}, ep_obj=episode)

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'tvsearch'
    assert params['q'] == 'Example Show'
    assert params['season'] == 1
    assert 'ep' not in params


def test_query_tvsearch_air_by_date_uses_date_params():
    provider, episode = make_provider(['q', 'season', 'ep'])
    episode.series.air_by_date = True
    episode.airdate = '2026-12-01'
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Episode': ['Example Show 2026 12 01']}, ep_obj=episode)

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'tvsearch'
    assert params['q'] == 'Example Show'
    assert params['season'] == '2026'
    assert params['ep'] == '12/01'


def test_query_tvsearch_falls_back_after_all_aliases_return_nothing():
    provider, episode = make_provider(
        ['q', 'season', 'ep'], aliases=('Example Show', 'Scene Name')
    )
    seen = []

    def respond(url, params):
        seen.append(dict(params))
        return Mock(text=EMPTY_XML if len(seen) < 3 else RESULT_XML)

    provider.session.get.side_effect = respond

    results = provider.search(
        {'Episode': ['Example Show S01E02']}, ep_obj=episode
    )

    assert len(results) == 1
    assert [(params['t'], params['q']) for params in seen] == [
        ('tvsearch', 'Example Show'),
        ('tvsearch', 'Scene Name'),
        ('search', 'Example Show S01E02'),
    ]


def test_query_tvsearch_requires_q_cap():
    provider, episode = make_provider(['season', 'ep'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Episode': ['Example Show S01E02']}, ep_obj=episode)

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'search'
    assert params['q'] == 'Example Show S01E02'
    assert 'season' not in params
    assert 'ep' not in params


def test_query_tvsearch_episode_mode_requires_ep_cap():
    provider, episode = make_provider(['q', 'season'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Episode': ['Example Show S01E02']}, ep_obj=episode)

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'search'
    assert params['q'] == 'Example Show S01E02'
    assert 'season' not in params


def test_query_tvsearch_season_mode_only_needs_q_and_season_caps():
    provider, episode = make_provider(['q', 'season'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Season': ['Example Show S01']}, ep_obj=episode)

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'tvsearch'
    assert params['q'] == 'Example Show'
    assert params['season'] == 1
    assert 'ep' not in params


def test_query_tvsearch_without_episode_object_stays_text_search():
    provider, _ = make_provider(['q', 'season', 'ep'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Episode': ['Example Show S01E02']})

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'search'
    assert params['q'] == 'Example Show S01E02'
    assert 'season' not in params
    assert 'ep' not in params


def test_force_query_bypasses_query_tvsearch():
    provider, episode = make_provider(['q', 'season', 'ep'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search(
        {'Episode': ['Example Show S01E02']},
        ep_obj=episode,
        force_query=True,
    )

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'search'
    assert params['q'] == 'Example Show S01E02'
    assert 'season' not in params
    assert 'ep' not in params


def test_proper_search_stays_text_search_with_query_only_caps():
    provider, episode = make_provider(['q', 'season', 'ep'])
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search(
        {'Episode': ['Example Show S01E02 PROPER']}, ep_obj=episode
    )

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'search'
    assert params['q'] == 'Example Show S01E02 PROPER'
    assert 'season' not in params
    assert 'ep' not in params


def test_indexer_id_tvsearch_is_unchanged():
    provider, episode = make_provider(['tvdbid', 'q', 'season', 'ep'])
    provider.series = SimpleNamespace(
        indexer=INDEXER_TVDBV2, indexerid=321, externals={}
    )
    provider.session.get.return_value = Mock(text=RESULT_XML)

    provider.search({'Episode': ['Example Show S01E02']}, ep_obj=episode)

    params = provider.session.get.call_args.kwargs['params']
    assert params['t'] == 'tvsearch'
    assert params['tvdbid'] == 321
    assert params['season'] == 1
    assert params['ep'] == 2
    assert 'q' not in params
