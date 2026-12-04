# coding=utf-8
"""Grouped releases and paging limits must retain identity without leaking search state."""
from types import SimpleNamespace

from medusa.providers.torrent.html.bjshare import BJShareProvider

import pytest


def page(title='Example S01E02', grouped=False, seeders=5, next_page=False, malformed=False):
    header = '<tr><td><a><img title="Nome/Ano"/></a></td></tr>'
    group = '<tr class="group"><td><a href="torrents.php?id=42">Local [' + title + ']</a></td></tr>' if grouped else ''
    name = '[Full HD / WEB-DL]' if grouped else 'Local [' + title + ']'
    row = ('<tr class="' + ('group_torrent' if grouped else 'torrent') + '">'
           '<td><a href="torrents.php?id=42">' + name + '</a><div class="torrent_info">[Full HD / WEB-DL]</div>'
           '<a href="torrents.php?action=download&amp;id=42">DL</a></td>'
           '<td></td><td>1 KB</td><td></td><td>' + str(seeders) + '</td><td>2</td></tr>')
    bad = '<tr class="torrent"><td><a href="torrents.php?id=1">Broken</a></td></tr>' if malformed else ''
    return ('<a class="pager_next">Next</a>' if next_page else '') + '<table id="torrent_table">' + header + bad + group + row + '</table>'


@pytest.mark.parametrize('grouped', [False, True])
def test_grouped_and_standalone_releases_keep_title_size_and_download_link(grouped):
    provider = BJShareProvider()
    parsed = provider.parse(page(grouped=grouped, malformed=True), 'Episode')
    assert parsed == {'has_next_page': False, 'items': [{
        'title': 'Example S01E02 1080p WEB-DL', 'link': provider.url + '/torrents.php?action=download&id=42',
        'size': 1024, 'seeders': 5, 'leechers': 2, 'pubdate': None,
    }]}


@pytest.mark.parametrize('title,expected', [('One Piece S08E836', 'One Piece 836'), ('Boruto S01E123', 'Boruto 123'),
                                            ('Example S02E03', 'Example S02E03')])
def test_only_known_absolute_numbering_series_drop_bogus_season(title, expected):
    parsed = BJShareProvider().parse(page(title=title), 'Episode')
    assert parsed['items'][0]['title'] == expected + ' 1080p WEB-DL'


@pytest.mark.parametrize('mode', ['RSS', 'Episode'])
def test_bjshare_minseed_boundary(mode):
    provider = BJShareProvider()
    provider.minseed = 5
    assert provider.parse(page(seeders=4), mode)['items'] == []
    assert provider.parse(page(seeders=5), mode)['items'][0]['seeders'] == 5


@pytest.mark.parametrize('mode,anime,query,categories', [
    ('RSS', False, '', {'filter_cat[2]', 'filter_cat[14]'}),
    ('Episode', False, 'Example S01E02', {'filter_cat[2]'}),
    ('Episode', True, 'Example 103', {'filter_cat[14]'}),
])
def test_bjshare_search_categories_and_title_only_query(mode, anime, query, categories, requests_mock, monkeypatch):
    provider = BJShareProvider()
    monkeypatch.setattr(provider, 'login', lambda: True)
    endpoint = requests_mock.get(provider.urls['search'], text=page())
    episode = SimpleNamespace(series=SimpleNamespace(anime=anime))
    assert len(provider.search({mode: [query]}, ep_obj=episode)) == 1
    assert {key for key in endpoint.last_request.qs if key.startswith('filter_cat')} == categories
    assert endpoint.last_request.qs['searchstr'] == ([''] if mode == 'RSS' else ['example'])


@pytest.mark.parametrize('mode,manual,limit', [('Season', False, 10), ('Episode', True, 20)])
def test_extended_search_page_limit_does_not_leak_into_next_daily_search(mode, manual, limit, requests_mock, monkeypatch):
    provider = BJShareProvider()
    monkeypatch.setattr(provider, 'login', lambda: True)
    endpoint = requests_mock.get(provider.urls['search'], text=page(next_page=True))
    assert len(provider.search({mode: ['Example']}, manual_search=manual)) == limit
    assert endpoint.call_count == limit
    assert provider.max_back_pages == 2
    endpoint.reset()
    assert len(provider.search({'Episode': ['Example']})) == 2
    assert [r.qs['page'] for r in endpoint.request_history] == [['1'], ['2']]


@pytest.mark.parametrize('body,status', [('', 200), ('error', 503), ('<html>Maintenance</html>', 200)])
def test_bjshare_unavailable_response_yields_no_releases(body, status, requests_mock, monkeypatch):
    provider = BJShareProvider()
    monkeypatch.setattr(provider, 'login', lambda: True)
    requests_mock.get(provider.urls['search'], text=body, status_code=status)
    assert provider.search({'Episode': ['Example']}) == []


def test_bjshare_missing_session_cookie_stops_search(requests_mock):
    provider = BJShareProvider()
    assert provider.search({'Episode': ['Example']}) == []
    assert not requests_mock.called
