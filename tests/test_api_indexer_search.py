# coding=utf-8
"""Exercise the show picker through both search APIs and the real indexer clients."""
from types import SimpleNamespace
from urllib.parse import quote

from medusa import app
from medusa.classes import AllShowsListUI
from medusa.indexers.config import INDEXER_IMDB, INDEXER_TVDBV2, indexerConfig, init_config
from medusa.indexers.imdb.api import Imdb
from medusa.indexers.tvdbv2.api import TVDB_WEB_SEARCH_URL
from medusa.server.api.v1.core import CMD_SearchIndexers
from medusa.server.api.v2.internal import InternalHandler
from medusa.session.core import IndexerSession

import pytest


QUERY = '오징어 게임'
SUGGESTIONS = 'https://v2.sg.media-imdb.com/suggestion/x/' + quote('오징어+게임') + '.json'
SERIES = {'id': 'tt10919420', 'l': 'Squid Game', 'q': 'TV series', 'qid': 'tvSeries', 'y': 2021}


@pytest.fixture
def imdb_search(monkeypatch, requests_mock):
    """Isolate IMDb while exercising both API paths with a translated suggestion."""
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'INDEXER_DEFAULT_LANGUAGE', 'en')
    monkeypatch.setitem(init_config, 'valid_languages', init_config['valid_languages'][:])
    for indexer_id, config in indexerConfig.items():
        monkeypatch.setitem(config, 'enabled', indexer_id == INDEXER_IMDB)
    monkeypatch.setitem(indexerConfig[INDEXER_IMDB], 'api_params', {'session': IndexerSession(), 'cache': False})
    requests_mock.get(SUGGESTIONS, json={'d': [
        SERIES,
        dict(SERIES, y=2022),
        {'id': 'tt0110413', 'l': 'Léon', 'q': 'feature', 'qid': 'movie', 'y': 1994},
        {'id': 'nm0497631', 'l': 'Lee Jung-jae'},
    ]})
    return requests_mock


def test_v1_imdb_search_keeps_translated_title(imdb_search):
    """Legacy search returns a translated series once, with its original year."""
    response = CMD_SearchIndexers([], {'name': QUERY, 'lang': 'ko'}).run()

    assert response['result'] == 'success'
    assert response['data'] == {
        'results': [{'imdbid': 10919420, 'name': 'Squid Game', 'first_aired': '2021', 'indexer': INDEXER_IMDB}],
        'langid': 32,
    }
    assert imdb_search.call_count == 1


def search_v2(query, language, indexer=INDEXER_IMDB):
    """Run the search handler with the same arguments as the add-show page."""
    params = {'query': query, 'indexerId': str(indexer), 'language': language}
    handler = SimpleNamespace(get_argument=params.get, _ok=lambda data: data)
    return InternalHandler.resource_search_indexers_for_show_name(handler)


def test_v2_imdb_search_keeps_translated_title(imdb_search):
    """The add-show page receives IMDb suggestions without a metadata lookup."""
    data = search_v2(QUERY, 'ko')

    assert data == {
        'results': [('IMDb', INDEXER_IMDB, indexerConfig[INDEXER_IMDB]['show_url'], 10919420,
                     'Squid Game', '2021', 'N/A', 'Squid Game', False)],
        'languageId': 32,
    }
    assert imdb_search.call_count == 1


def test_v2_preserves_suggestion_order_across_search_terms(imdb_search):
    """Keep the original ranking when the search without an article repeats a series."""
    us = {'id': 'tt0386676', 'l': 'The Office', 'q': 'TV series', 'y': 2005}
    uk = {'id': 'tt0290978', 'l': 'The Office', 'q': 'TV series', 'y': 2001}
    imdb_search.get('https://v2.sg.media-imdb.com/suggestion/x/the%2Boffice.json', json={'d': [us, uk]})
    imdb_search.get('https://v2.sg.media-imdb.com/suggestion/x/office.json', json={'d': [
        dict(uk, y=None), us, {'id': 'tt34231110', 'l': 'The Office', 'q': 'TV series', 'y': 2026},
    ]})

    data = search_v2('The Office', 'en')

    url = indexerConfig[INDEXER_IMDB]['show_url']
    assert data['results'] == [
        ('IMDb', INDEXER_IMDB, url, 386676, 'The Office', '2005', 'N/A', 'The Office', False),
        ('IMDb', INDEXER_IMDB, url, 290978, 'The Office', '2001', 'N/A', 'The Office', False),
        ('IMDb', INDEXER_IMDB, url, 34231110, 'The Office', '2026', 'N/A', 'The Office', False),
    ]
    assert imdb_search.call_count == 2


def test_v2_keeps_same_numeric_id_from_different_indexers(imdb_search, monkeypatch):
    """Searching all indexers must keep both results when their ID spaces overlap."""
    tvdb = indexerConfig[INDEXER_TVDBV2]
    monkeypatch.setitem(tvdb, 'enabled', True)
    monkeypatch.setitem(tvdb, 'api_params', {'session': IndexerSession(), 'cache': False})
    imdb_search.post(TVDB_WEB_SEARCH_URL, json={'results': [{'hits': [
        {'id': 10919420, 'name': QUERY, 'year': 2021},
    ]}]})

    data = search_v2(QUERY, 'ko', indexer=0)

    assert data['results'] == [
        ('TVDBv2', INDEXER_TVDBV2, tvdb['show_url'], 10919420, QUERY, '2021', 'N/A', QUERY, False),
        ('IMDb', INDEXER_IMDB, indexerConfig[INDEXER_IMDB]['show_url'], 10919420,
         'Squid Game', '2021', 'N/A', 'Squid Game', False),
    ]


def test_imdb_picker_does_not_change_automatic_matching(requests_mock):
    """Display possible results without assuming the search term is a verified alias."""
    requests_mock.get(SUGGESTIONS, json={'d': [
        SERIES,
        {'id': 'tt42951131', 'l': 'Squid Round', 'q': 'TV mini-series', 'qid': 'tvMiniSeries'},
    ]})
    client = Imdb(cache=False, custom_ui=AllShowsListUI)

    assert [(show['id'], show['seriesname'], show['firstaired']) for show in client[QUERY]] == [
        (10919420, 'Squid Game', '2021'), (42951131, 'Squid Round', '1900-01-01'),
    ]
    assert client.resolve_series_id(QUERY, year=2021) is None
    assert requests_mock.call_count == 2


def test_imdb_search_ignores_non_series_titles(requests_mock):
    """A title match alone must not make an episode or special selectable as a show."""
    requests_mock.get(SUGGESTIONS, json={'d': [
        {'id': 'tt1234567', 'l': QUERY, 'q': 'TV episode', 'qid': 'tvEpisode'},
        {'id': 'tt7654321', 'l': QUERY, 'q': 'TV special', 'qid': 'tvSpecial'},
    ]})

    assert Imdb(cache=False).search(QUERY) is None
