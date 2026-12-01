# coding=utf-8
"""Regression tests for Unicode IMDb searches (#11840)."""

from urllib.parse import quote

from imdbpie import Imdb

from medusa.indexers.exceptions import IndexerUnavailable
from medusa.indexers.imdb.api import Imdb as ImdbIndexer

import pytest

import requests


@pytest.mark.parametrize('query', ['브래지어 끈이 내려갔다', '사관은 논한다'])
def test_reported_titles_return_empty_results(requests_mock, query):
    """Keep the reported Korean titles intact and accept an empty response."""
    encoded = quote(query.replace(' ', '+'), safe='')
    requests_mock.get('https://v2.sg.media-imdb.com/suggestion/x/{0}.json'.format(encoded), json={'d': []})

    assert ImdbIndexer(session=requests.Session()).search(query) is None
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('query', ['오징어 게임', 'Breaking Bad', '1899', 'Dix pour cent', 'Léon'])
def test_title_search_preserves_unicode_and_maps_results(requests_mock, query):
    """Exercise the real client and indexer mapping without an authentication request."""
    encoded = quote(query.replace(' ', '+'), safe='')
    requests_mock.get('https://v2.sg.media-imdb.com/suggestion/x/{0}.json'.format(encoded), json={
        'd': [
            {'id': 'tt10919420', 'l': 'Squid Game', 'q': 'TV series', 'y': 2021},
            {'id': 'nm1234567', 'l': 'A Person'},
        ],
    })

    results = ImdbIndexer(session=requests.Session()).search(query)

    assert results['id'] == 10919420
    assert results['seriesname'] == 'Squid Game'
    assert results['firstaired'] == '2021'
    assert requests_mock.call_count == 1
    assert 'Authorization' not in requests_mock.last_request.headers


@pytest.mark.parametrize('query', ['', '   ', '!?/', '___', '🎬'])
def test_queries_without_letters_or_numbers_do_not_request(requests_mock, query):
    """A query with nothing searchable must not raise or contact IMDb."""
    assert ImdbIndexer(session=requests.Session()).search(query) is None
    assert requests_mock.call_count == 0


def test_person_search_uses_unicode_suggestions(requests_mock):
    """The shared suggestion transport must preserve person searches too."""
    requests_mock.get('https://v2.sg.media-imdb.com/suggestion/x/{0}.json'.format(quote('이정재', safe='')), json={
        'd': [{'id': 'nm0497631', 'l': 'Lee Jung-jae'}, {'id': 'tt10919420', 'l': 'Squid Game'}],
    })

    assert Imdb().search_for_name('이정재') == [{'name': 'Lee Jung-jae', 'imdb_id': 'nm0497631'}]
    assert requests_mock.call_count == 1


@pytest.mark.parametrize('error', [requests.exceptions.Timeout, requests.exceptions.HTTPError])
def test_search_transport_errors_are_reported_as_unavailable(requests_mock, error):
    """Transport failures must not be mistaken for a successful empty search."""
    requests_mock.get('https://v2.sg.media-imdb.com/suggestion/x/Example.json', exc=error)

    with pytest.raises(IndexerUnavailable):
        ImdbIndexer(session=requests.Session()).search('Example')


def test_search_http_error_is_reported_as_unavailable(requests_mock):
    """Check the real response status before reading its JSON payload."""
    requests_mock.get('https://v2.sg.media-imdb.com/suggestion/x/Example.json', status_code=503, json={'d': []})

    with pytest.raises(IndexerUnavailable):
        ImdbIndexer(session=requests.Session()).search('Example')
