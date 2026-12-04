# coding=utf-8
"""Newznab/Torznab XML and request contracts with no live indexers."""
from datetime import date
from types import SimpleNamespace

from medusa.providers.nzb.newznab import NewznabProvider
from medusa.providers.torrent.torznab.torznab import TorznabProvider

import pytest


DATE = 'Wed, 02 Dec 2026 12:00:00 +0000'


def feed(kind, title='Example.S01E02', size='1024', seeders='5', peers='7', extra=''):
    return ('<rss><channel>' + extra + '<item><title>' + title + '</title>'
            '<enclosure url="https://example.test/download/1"/><size>' + size + '</size>'
            '<pubDate>' + DATE + '</pubDate>'
            '<' + kind + ':attr name="seeders" value="' + seeders + '"/>'
            '<' + kind + ':attr name="peers" value="' + peers + '"/>'
            '</item></channel></rss>')


@pytest.fixture(params=[NewznabProvider, TorznabProvider], ids=['newznab', 'torznab'])
def provider(request):
    result = request.param('Example', url='https://example.test/', api_key='test-key')
    result.cap_tv_search = ['tvdbid', 'season', 'ep']
    if isinstance(result, NewznabProvider):
        result.params = True
    return result


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_parse_valid_item_after_malformed_item(provider, mode):
    xml = feed(provider.provider_sub_type, extra='<item><enclosure url="missing-title"/></item>')
    results = provider.parse(xml, mode)
    assert len(results) == 1
    item = results[0]
    assert item['title'] == 'Example.S01E02'
    assert item['link'] == 'https://example.test/download/1'
    assert item['size'] == 1024
    assert item['pubdate'].isoformat() == '2026-12-02T12:00:00+00:00'
    if isinstance(provider, TorznabProvider):
        assert (item['seeders'], item['leechers']) == (5, 2)


@pytest.mark.parametrize('body', ['', '<html>Login required</html>', '<rss><channel/></rss>', '<item><title>Example</title></item>'])
def test_empty_and_non_feed_responses_have_no_results(provider, body):
    assert provider.parse(body, 'RSS') == []


@pytest.mark.parametrize('seeders,peers,minimum,count,leechers', [('5', '7', 5, 1, 2), ('4', '7', 5, 0, None), ('5', '2', 5, 1, 0), ('bad', '2', 0, 0, None)])
def test_torznab_seed_boundary_and_malformed_counts(seeders, peers, minimum, count, leechers):
    provider = TorznabProvider('Test')
    provider.minseed = minimum
    results = provider.parse(feed('torznab', seeders=seeders, peers=peers), 'Episode')
    assert len(results) == count
    if results:
        assert results[0]['leechers'] == leechers


@pytest.mark.parametrize('mode', ['Episode', 'Season'])
@pytest.mark.parametrize('dated', [False, True])
def test_identifier_search_parameters(provider, requests_mock, mode, dated):
    series = SimpleNamespace(indexer=1, indexerid=42, externals={}, air_by_date=dated, sports=False)
    provider.series = series
    episode = SimpleNamespace(series=series, scene_season=1, scene_episode=2, airdate=date(2026, 12, 2))
    endpoint = requests_mock.get('https://example.test/api', text=feed(provider.provider_sub_type))
    assert len(provider.search({mode: ['Example S01E02', 'Alternative S01E02']}, ep_obj=episode)) == 1
    assert endpoint.call_count == 1
    query = endpoint.last_request.qs
    assert query['t'] == ['tvsearch']
    assert query['tvdbid'] == ['42']
    assert query['season'] == (['2026'] if dated else ['1'])
    if mode == 'Season':
        assert 'ep' not in query
    else:
        assert query['ep'] == (['12/02'] if dated else ['2'])
    assert 'q' not in query


def test_empty_identifier_search_falls_back_to_query_once(provider, requests_mock):
    series = SimpleNamespace(indexer=1, indexerid=42, externals={}, air_by_date=False, sports=False)
    provider.series = series
    episode = SimpleNamespace(series=series, scene_season=1, scene_episode=2)
    endpoint = requests_mock.get('https://example.test/api', [
        {'text': '<rss/>'}, {'text': feed(provider.provider_sub_type)},
    ])
    assert len(provider.search({'Episode': ['Example S01E02']}, ep_obj=episode)) == 1
    assert endpoint.call_count == 2
    assert endpoint.last_request.qs['t'] == ['search']
    assert endpoint.last_request.qs['q'] == ['example s01e02']
    assert 'tvdbid' not in endpoint.last_request.qs


def test_auth_failure_does_not_make_requests(provider, requests_mock):
    provider.api_key = ''
    assert provider.search({'RSS': ['']}) == []
    assert not requests_mock.called


@pytest.mark.parametrize('body,status,success', [
    ('', 200, False), ('<html>Login</html>', 200, False), ('error', 500, False),
    ('<caps><searching><tv-search available="yes" supportedParams="tvdbid,season,ep"/></searching>'
     '<categories><category id="5000" name="TV"><subcat id="5030" name="SD"/></category></categories></caps>', 200, True),
])
def test_capabilities_validate_xml(provider, requests_mock, body, status, success):
    requests_mock.get('https://example.test/api', text=body, status_code=status)
    result = provider.get_capabilities()
    assert result.success is success
    if success:
        assert result.params == ['tvdbid', 'season', 'ep']
        assert result.categories
    else:
        assert result.message


@pytest.mark.parametrize('indexer,identifier,externals,expected', [
    (1, 42, {}, {'tvdbid': 42}), (4, 99, {'tvdb_id': 42}, {'tvdbid': 42}), (4, 99, {}, {}),
])
def test_indexer_mapping_uses_supported_ids(provider, indexer, identifier, externals, expected):
    provider.series = SimpleNamespace(indexer=indexer, indexerid=identifier, externals=externals)
    provider.cap_tv_search = ['tvdbid']
    assert provider._match_indexer() == expected


def test_newznab_namespaced_size_overrides_plain_size():
    provider = NewznabProvider('Test')
    xml = feed('newznab').replace('</item>', '<newznab:attr name="size" value="2048"/></item>')
    assert provider.parse(xml, 'RSS')[0]['size'] == 2048


def test_newznab_sends_categories_as_one_comma_separated_parameter(requests_mock):
    provider = NewznabProvider('Test', url='https://example.test/', api_key='test-key', cat_ids=['5030', '5070'])
    provider.params = True
    endpoint = requests_mock.get('https://example.test/api', text=feed('newznab'))
    assert len(provider.search({'RSS': ['']})) == 1
    assert endpoint.call_count == 1
    assert endpoint.last_request.qs['cat'] == ['5030,5070']
    assert endpoint.last_request.qs['apikey'] == ['test-key']


def test_capabilities_without_credentials_never_contacts_indexer(provider, requests_mock):
    provider.api_key = ''
    caps = provider.get_capabilities()
    assert caps.success is False
    assert caps.categories == caps.params == []
    assert not requests_mock.called


@pytest.mark.parametrize('just_params', [False, True])
def test_capabilities_filter_categories_and_keep_tv_children(provider, just_params, requests_mock):
    xml = ('<caps><searching><tv-search available="yes" supportedParams="tvdbid,season,ep"/></searching><categories>'
           '<category id="2000" name="Movies"><subcat id="2040" name="HD"/></category>'
           '<category name="TV Missing ID"/><category id="5000" name="TV">'
           '<subcat id="5040" name="TV HD"/><subcat name="Missing ID"/><subcat id="5999"/></category>'
           '<category id="7000" name="Other"><subcat name="Anime"/><subcat id="7001" name="Comics"/>'
           '<subcat id="7070" name="Anime"/></category></categories></caps>')
    endpoint = requests_mock.get('https://example.test/api', text=xml)
    caps = provider.get_capabilities(just_params=just_params)
    assert caps.success is True
    assert caps.params == ['tvdbid', 'season', 'ep']
    expected = [{'id': '5000', 'name': 'TV'}, {'id': '5040', 'name': 'TV HD'}]
    if isinstance(provider, NewznabProvider):
        expected.append({'id': '7070', 'name': 'Anime'})
    assert caps.categories == ([] if just_params else expected)
    assert endpoint.last_request.qs == {'t': ['caps'], 'apikey': ['test-key']}


@pytest.mark.parametrize('searching', ['', '<searching/>', '<searching><tv-search available="no" supportedParams="tvdbid"/></searching>'])
def test_missing_or_disabled_id_search_uses_text_query(provider, searching, requests_mock):
    # A missing capability must not leave a stale cached identifier capability enabled.
    requests_mock.get('https://example.test/api', text='<caps>' + searching + '<categories/></caps>')
    caps = provider.get_capabilities()
    assert caps.success is True
    assert caps.params == []
    provider.series = SimpleNamespace(indexer=1, indexerid=42, externals={})
    assert provider._match_indexer() == {}


def test_no_series_has_no_identifier_search(provider):
    assert provider._match_indexer() == {}


@pytest.mark.parametrize('body,status', [('', 200), ('maintenance', 503)])
def test_failed_search_response_is_not_a_release(provider, body, status, requests_mock):
    endpoint = requests_mock.get('https://example.test/api', text=body, status_code=status)
    assert provider.search({'RSS': ['']}, force_query=True) == []
    assert endpoint.call_count == 1


def test_newznab_fetches_caps_before_first_identifier_search(requests_mock):
    provider = NewznabProvider('Test', url='https://example.test/', api_key='test-key')
    provider.series = SimpleNamespace(indexer=1, indexerid=42, externals={}, air_by_date=False, sports=False)
    episode = SimpleNamespace(series=provider.series, scene_season=2, scene_episode=3)
    endpoint = requests_mock.get('https://example.test/api', [
        {'text': '<caps><searching><tv-search available="yes" supportedParams="tvdbid,season,ep"/></searching><categories/></caps>'},
        {'text': feed('newznab')},
    ])
    assert len(provider.search({'Episode': ['Example S02E03']}, ep_obj=episode)) == 1
    assert len(endpoint.request_history) == 2
    assert endpoint.request_history[0].qs['t'] == ['caps']
    assert endpoint.last_request.qs['tvdbid'] == ['42']
    assert provider.params is True


@pytest.mark.parametrize('description,size', [('Release size 1.5 GB', 1610612736), ('No size supplied', -1)])
def test_gingadaddy_description_size_and_link_without_enclosure(description, size):
    provider = NewznabProvider('Gingadaddy', url='https://gingadaddy.test/')
    xml = feed('newznab').replace('<enclosure url="https://example.test/download/1"/>', '<link>https://example.test/download/1</link>')
    xml = xml.replace('</item>', '<description>' + description + '</description></item>')
    results = provider.parse(xml, 'Episode')
    assert len(results) == 1
    assert results[0]['size'] == size
    assert results[0]['link'] == 'https://example.test/download/1'


def test_torznab_namespaced_size_overrides_plain_size():
    xml = feed('torznab').replace('</item>', '<torznab:attr name="size" value="2048"/></item>')
    assert TorznabProvider('Test').parse(xml, 'RSS')[0]['size'] == 2048


def test_proper_search_uses_all_alias_queries_without_identifier_constraints(provider, requests_mock):
    provider.series = SimpleNamespace(indexer=1, indexerid=42, externals={}, air_by_date=False, sports=False)
    episode = SimpleNamespace(series=provider.series, scene_season=1, scene_episode=2)
    queries = ['Example S01E02 PROPER|REPACK|REAL|RERIP', 'Alias S01E02 PROPER|REPACK|REAL|RERIP']
    endpoint = requests_mock.get('https://example.test/api', text=feed(provider.provider_sub_type))
    assert len(provider.search({'Episode': queries}, ep_obj=episode)) == 2
    assert [r.qs['q'][0] for r in endpoint.request_history] == [q.lower() for q in queries]
    for request in endpoint.request_history:
        assert request.qs['t'] == ['search']
        assert not {'tvdbid', 'season', 'ep'} & request.qs.keys()


def test_identifier_search_then_rss_does_not_keep_episode_constraints(provider, requests_mock):
    provider.series = SimpleNamespace(indexer=1, indexerid=42, externals={}, air_by_date=False, sports=False)
    episode = SimpleNamespace(series=provider.series, scene_season=1, scene_episode=2)
    endpoint = requests_mock.get('https://example.test/api', text=feed(provider.provider_sub_type))
    assert len(provider.search({'Episode': ['Example'], 'RSS': ['']}, ep_obj=episode)) == 2
    first, rss = endpoint.request_history
    assert first.qs['tvdbid'] == ['42']
    assert rss.qs['t'] == ['search']
    assert not {'tvdbid', 'season', 'ep', 'q'} & rss.qs.keys()


def test_empty_text_search_is_not_repeated_as_its_own_fallback(provider, requests_mock):
    endpoint = requests_mock.get('https://example.test/api', text='<rss/>')
    assert provider.search({'Episode': ['Example', 'Alias']}) == []
    assert [r.qs['q'][0] for r in endpoint.request_history] == ['example', 'alias']


def test_proper_query_does_not_change_following_normal_identifier_query(provider, requests_mock):
    provider.series = SimpleNamespace(indexer=1, indexerid=42, externals={}, air_by_date=False, sports=False)
    episode = SimpleNamespace(series=provider.series, scene_season=1, scene_episode=2)
    endpoint = requests_mock.get('https://example.test/api', text=feed(provider.provider_sub_type))
    assert len(provider.search({'Episode': ['Example PROPER|REPACK|REAL|RERIP', 'Example']}, ep_obj=episode)) == 2
    first, second = endpoint.request_history
    assert first.qs['t'] == ['search']
    assert second.qs['t'] == ['tvsearch']
    assert second.qs['tvdbid'] == ['42']
    assert 'q' not in second.qs
