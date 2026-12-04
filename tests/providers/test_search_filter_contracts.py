# coding=utf-8
"""Provider search filters must match the requested mode and survive repeated calls."""
from importlib import import_module
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from requests_mock import ANY

from tests.providers.test_html_contracts import TITLE, document
from tests.providers.test_json_contracts import CASES, payload


def adapter(name, kind='html'):
    return type(import_module('medusa.providers.torrent.' + kind + '.' + name).provider)()


def test_beyondhd_season_search_requests_packs_only(requests_mock, monkeypatch):
    provider = adapter('beyondhd')
    monkeypatch.setattr(provider, 'login', lambda: True)
    endpoint = requests_mock.get(ANY, text=document('beyondhd'))
    assert len(provider.search({'Season': ['Example'], 'Episode': ['Example S01E02']})) == 2
    season, episode = endpoint.request_history
    assert season.qs['pack'] == ['1']
    assert 'pack' not in episode.qs


def test_bithdtv_season_category_does_not_leak_into_episode_search(requests_mock, monkeypatch):
    provider = adapter('bithdtv')
    monkeypatch.setattr(provider, 'login', lambda: True)
    endpoint = requests_mock.get(ANY, text=document('bithdtv'))
    assert len(provider.search({'Season': ['Example'], 'Episode': ['Example S01E02']})) == 2
    assert [r.qs['cat'] for r in endpoint.request_history] == [['12'], ['10']]


@pytest.mark.parametrize('anime,category', [(True, '1,2,3'), (False, '4,5')])
def test_anidex_show_type_selects_the_correct_category(anime, category, requests_mock):
    provider = adapter('anidex')
    endpoint = requests_mock.get(ANY, text=document('anidex'))
    episode = SimpleNamespace(series=SimpleNamespace(is_anime=anime))
    assert len(provider.search({'Episode': ['Example']}, ep_obj=episode)) == 1
    assert endpoint.last_request.qs['id'] == [category]


@pytest.mark.parametrize('name', ['nordicbits', 'theoldschool', 'speedcd'])
@pytest.mark.parametrize('enabled', [False, True])
def test_freeleech_toggle_is_sent_in_search_request(name, enabled, requests_mock, monkeypatch):
    provider = adapter(name, 'json' if name == 'theoldschool' else 'html')
    provider.freeleech = enabled
    monkeypatch.setattr(provider, 'login', lambda: True)
    if name == 'speedcd':
        endpoint = requests_mock.post(ANY, json={'Fs': [[None, [None, [None, document(name)]]]]})
    elif name == 'theoldschool':
        endpoint = requests_mock.get(ANY, json=payload(name, [CASES[name][0]]))
    else:
        endpoint = requests_mock.get(ANY, text=document(name))
    assert len(provider.search({'Episode': ['Example']})) == 1
    if name == 'speedcd':
        route = parse_qs(endpoint.last_request.text)['route'][0]
        assert ('/freeleech' in route) is enabled
        assert route.endswith('/q/Example')
    else:
        key = 'free[0]' if name == 'theoldschool' else 'only_free'
        assert (key in endpoint.last_request.qs) is enabled
        if enabled:
            assert endpoint.last_request.qs[key] == ['100' if name == 'theoldschool' else '1']


@pytest.mark.parametrize('body', ['invalid json', '{}', '[]', 'null', '{"Fs": []}', '{"Fs": [[null]]}',
                                  '{"Fs": [[null, [null, [null, null]]]]}'])
def test_speedcd_malformed_api_envelope_is_not_a_result(body, requests_mock, monkeypatch):
    provider = adapter('speedcd')
    monkeypatch.setattr(provider, 'login', lambda: True)
    endpoint = requests_mock.post(provider.urls['API'], text=body)
    assert provider.search({'Episode': ['Example']}) == []
    assert endpoint.call_count == 1


@pytest.mark.parametrize('mode,categories', [('Episode', {'26', '32', '34', '35', '44'}), ('Season', {'27', '34', '35'})])
def test_torrentleech_anime_search_keeps_anime_and_requested_mode_categories(mode, categories, requests_mock, monkeypatch):
    provider = adapter('torrentleech', 'json')
    provider.series = SimpleNamespace(is_anime=True)
    monkeypatch.setattr(provider, 'login', lambda: True)
    endpoint = requests_mock.get(ANY, json=payload('torrentleech', [CASES['torrentleech'][0]]))
    assert len(provider.search({mode: ['Example']})) == 1
    path_categories = endpoint.last_request.path.split('/categories/')[1].split('/')[0]
    assert set(path_categories.split(',')) == categories


@pytest.mark.parametrize('enabled', [False, True])
def test_tvchaos_freeleech_badge_filters_paid_torrents(enabled):
    provider = adapter('tvchaosuk')
    provider.freeleech = enabled
    paid = document('tvchaosuk')
    free = paid.replace('</a><a href', '</a><span class="badge-extra">Freeleech</span><a href', 1)
    assert len(provider.parse(paid, 'Episode')) == (0 if enabled else 1)
    results = provider.parse(free, 'Episode')
    assert len(results) == 1
    assert results[0]['title'] == TITLE
