# coding=utf-8
"""Exercise the show picker through both search APIs and the real indexer clients."""
from types import SimpleNamespace
from urllib.parse import quote

from medusa import app
from medusa.classes import AllShowsListUI
from medusa.indexers.config import INDEXER_IMDB, indexerConfig, init_config
from medusa.indexers.imdb.api import Imdb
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


def test_v2_imdb_search_keeps_translated_title(imdb_search):
    """The add-show page receives IMDb suggestions without a metadata lookup."""
    params = {'query': QUERY, 'indexerId': str(INDEXER_IMDB), 'language': 'ko'}
    handler = SimpleNamespace(get_argument=params.get, _ok=lambda data: data)
    data = InternalHandler.resource_search_indexers_for_show_name(handler)

    assert data == {
        'results': [('IMDb', INDEXER_IMDB, indexerConfig[INDEXER_IMDB]['show_url'], 10919420,
                     'Squid Game', '2021', 'N/A', 'Squid Game', False)],
        'languageId': 32,
    }
    assert imdb_search.call_count == 1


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
