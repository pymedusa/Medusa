"""Use the real TVDB and TVmaze clients to verify incremental update selection."""
from types import SimpleNamespace

from medusa.indexers.tvdbv2.api import TVDBv2
from medusa.indexers.tvmaze.api import TVmaze

from requests import Session


def test_tvdb_excludes_the_previous_cutoff_even_on_mixed_pages(monkeypatch, requests_mock):
    monkeypatch.setattr('tvdbapiv2.api_client.TVDBAuth', lambda **kwargs: None)
    session = Session()
    session.fallback_config = {'fallback_plex_enable': False}
    client = TVDBv2(session=session)
    url = 'https://api.thetvdb.com/updated/query'
    requests_mock.get(url + '?fromTime=1000', json={'data': [
        {'id': 42, 'lastUpdated': 1000}, {'id': 43, 'lastUpdated': 1001},
    ]})
    requests_mock.get(url + '?fromTime=1001', json={'data': [
        {'id': 43, 'lastUpdated': 1001}, {'id': 44, 'lastUpdated': 1002},
    ]})
    requests_mock.get(url + '?fromTime=1002', json={'data': [{'id': 44, 'lastUpdated': 1002}]})

    assert client.get_last_updated_series(1000, weeks=3) == [43, 44]


def test_tvmaze_filters_the_returned_updates_by_library(requests_mock):
    client = TVmaze(session=Session())
    requests_mock.get('http://api.tvmaze.com/updates/shows', json={'42': 1000, '43': 1001, '44': 1002})
    library = [SimpleNamespace(indexerid=42), SimpleNamespace(indexerid=43)]

    assert client.get_last_updated_series(1000) == [43, 44]
    assert client.get_last_updated_series(1000, filter_show_list=library) == [43]
    assert client.get_last_updated_series(1000, filter_show_list=[]) == []
