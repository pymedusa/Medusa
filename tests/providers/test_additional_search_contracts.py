# coding=utf-8
"""Exercise remaining search adapters through HTTP responses and real parsers."""
from importlib import import_module

import pytest


TITLE = 'Example.S01E02'
DATE = '2026-12-02 12:00:00'


def response(name):
    if name in {'avistaz', 'cinemaz'}:
        cells = ['<a class="torrent-filename">' + TITLE + '</a>',
                 '<a class="torrent-download-icon" href="https://download.test/42">DL</a>', '',
                 '<span title="' + DATE + '">date</span>', '', '1 KB', '5', '2']
        return '<table><tr><th>Name</th></tr><tr>' + ''.join('<td>' + cell + '</td>' for cell in cells) + '</tr></table>'
    if name == 'hebits':
        return ('<div class="browse"><div class="line"><div class="bTitle">'
                '<a href="details.php?id=42"><b>עברית / ' + TITLE + '</b></a>'
                '<a href="download.php?id=42">DL</a></div><div class="bUping">5</div>'
                '<div class="bDowning">2</div><div class="bSize">Size:1KB</div>'
                '<div class="bHow"><span>user</span><span>date</span>' + DATE + '</div></div></div>')
    cells = ['<td class="lista" align="left"><a>' + TITLE + '</a></td>',
             '<td class="lista" width="20" style="text-align: center;"><a href="download.php?id=42">DL</a></td>']
    cells += ['<td class="lista" align="center">other</td>'] * 3
    cells += ['<td class="lista" align="center">' + DATE + '</td>', '<td class="lista" align="center"></td>',
              '<td><span class="seedy"><a>5</a></span></td><td><span class="leechy"><a>2</a></span></td>',
              '<td class="lista222" width="100%">1 KB</td>']
    return '<div id="information"><table><tr><th>Name</th></tr><tr>\n' + '\n'.join(cells) + '\n</tr></table></div>'


@pytest.fixture(params=['avistaz', 'cinemaz', 'hebits', 'hdspace'])
def provider(request):
    name = request.param
    return name, type(import_module('medusa.providers.torrent.html.' + name).provider)()


@pytest.mark.parametrize('mode', ['RSS', 'Episode', 'Season'])
def test_search_query_and_response_contract(provider, mode, requests_mock, monkeypatch):
    name, adapter = provider
    monkeypatch.setattr(adapter, 'login', lambda: True)
    adapter.freeleech = True
    endpoint = requests_mock.get(adapter.urls['search'], text=response(name))
    results = adapter.search({mode: ['' if mode == 'RSS' else 'Example']})
    assert len(results) == 1
    assert results[0]['title'] == TITLE
    assert results[0]['size'] == 1024
    assert results[0]['seeders'] == 5
    assert endpoint.call_count == 1
    query = endpoint.last_request.qs
    if mode != 'RSS':
        assert query['search'] == ['example']
    if name in {'avistaz', 'cinemaz'}:
        assert query['discount[]'] == ['1']
        assert query['type'] == ['2']
        if mode == 'RSS':
            assert 'search' not in query
            assert 'tv_type[]' not in query
        else:
            assert query['tv_type[]'] == ['1' if mode == 'Episode' else '2']
    elif name == 'hebits':
        assert query['free'] == ['on']
    else:
        assert query['category'] == ['15;40;21;22;24;25;27;28']


@pytest.mark.parametrize('body,status', [('', 200), ('<html>Please login</html>', 200), ('error', 500)])
def test_unavailable_or_login_page_returns_no_results(provider, requests_mock, monkeypatch, body, status):
    _, adapter = provider
    monkeypatch.setattr(adapter, 'login', lambda: True)
    requests_mock.get(adapter.urls['search'], text=body, status_code=status)
    assert adapter.search({'Episode': ['Example']}) == []


def test_failed_authentication_does_not_send_search(provider, requests_mock, monkeypatch):
    _, adapter = provider
    monkeypatch.setattr(adapter, 'login', lambda: False)
    assert adapter.search({'Episode': ['Example']}) == []
    assert not requests_mock.called


def test_morethantv_season_aliases_do_not_mutate_or_accumulate_in_caller_input(monkeypatch, requests_mock):
    adapter = type(import_module('medusa.providers.torrent.html.morethantv').provider)()
    monkeypatch.setattr(adapter, 'login', lambda: True)
    endpoint = requests_mock.get(adapter.urls['search'], text='')
    search = {'Season': ['Example S02']}
    for _ in range(2):
        assert adapter.search(search) == []
        assert search == {'Season': ['Example S02']}
    assert [r.qs['searchtext'] for r in endpoint.request_history] == [
        ['example s02'], ['example season 2'], ['example s02'], ['example season 2'],
    ]
