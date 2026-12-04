# coding=utf-8
"""Search, real release parsing and SQLite cache persistence as one workflow."""
import sqlite3
import threading

from medusa import db
from medusa.name_parser.parser import NameParser, NameParserCache
from medusa.providers.nzb.newznab import NewznabProvider

import pytest


@pytest.fixture
def cached_search(tmp_path, monkeypatch, create_tvshow, create_tvepisode, app_config):
    series = create_tvshow(indexerid=42, name='Example')
    episodes = [create_tvepisode(series, 1, n) for n in [2, 3]]
    app_config('showList', [series])
    app_config('THEME_DATA_ROOT', str(tmp_path))
    monkeypatch.setattr(series, 'get_all_possible_names', lambda **kwargs: {'Example'})
    monkeypatch.setattr(series, 'get_episode', lambda season, number: next((ep for ep in episodes if (ep.season, ep.episode) == (season, number)), None))

    parse_string = NameParser._parse_string

    def parse(parser, name):
        parsed = parse_string(parser, name)
        parsed.series = series if parsed.series_name == 'Example' else None
        return parsed

    monkeypatch.setattr(NameParser, '_parse_string', parse)
    monkeypatch.setattr('medusa.name_parser.parser.name_parser_cache', NameParserCache())
    # Keep real cache entry creation; suppress only external WebSocket delivery.
    monkeypatch.setattr('medusa.classes.ws.Message.push', lambda message: None)
    provider = NewznabProvider('Cache test', url='https://indexer.test/', api_key='old-key')
    provider.params = True
    database = object.__new__(db.DBConnection)
    database.filename = str(tmp_path / 'cache.db')
    database.row_type = 'dict'
    database.connection = sqlite3.connect(database.filename)
    monkeypatch.setitem(db.db_locks, database.filename, threading.Lock())
    database.action('CREATE TABLE cache_test ('
                    'identifier TEXT UNIQUE, name TEXT, season NUMERIC, episodes TEXT, indexer NUMERIC, indexerid NUMERIC, '
                    'url TEXT, time NUMERIC, quality NUMERIC, release_group TEXT, date_added NUMERIC, version NUMERIC, '
                    'seeders NUMERIC, leechers NUMERIC, size NUMERIC, pubdate NUMERIC, proper_tags TEXT)')
    database.action('CREATE TABLE lastSearch (provider TEXT PRIMARY KEY, time NUMERIC)')
    provider.cache.provider_db = database
    yield provider, series, episodes, database
    database.connection.close()


def feed(key='old-key', size=1024):
    items = []
    for identifier, title in [(42, 'Example.S01E02.720p.HDTV-GROUP'), (43, 'Example.S02E02.720p.HDTV-GROUP'), (44, 'not a release')]:
        items.append('<item><title>' + title + '</title><enclosure url="https://indexer.test/download?id=' + str(identifier)
                     + '&amp;apikey=' + key + '"/><size>' + str(size) + '</size><pubDate>Wed, 02 Dec 2026 12:00:00 +0000</pubDate></item>')
    return '<rss><channel>' + ''.join(items) + '</channel></rss>'


def test_search_commits_unique_parseable_results_and_cache_readback_preserves_selection(cached_search, requests_mock):
    provider, series, episodes, database = cached_search
    requests_mock.get('https://indexer.test/api', text=feed())
    results = provider.find_search_results(series, episodes, 'eponly')
    assert list(results) == [2]
    assert len(results[2]) == 1
    rows = database.select('SELECT * FROM cache_test ORDER BY identifier')
    # Other seasons remain available for later searches; an unmatched release cannot enter the cache.
    assert [row['name'] for row in rows] == ['Example.S01E02.720p.HDTV-GROUP', 'Example.S02E02.720p.HDTV-GROUP']
    assert all(row['indexerid'] == 42 and row['size'] == 1024 for row in rows)
    cached = provider.search_results_in_cache(episodes)
    assert list(cached) == [2]
    assert len(cached[2]) == 1
    assert cached[2][0].name == results[2][0].name
    assert cached[2][0].url == results[2][0].url
    assert cached[2][0].episodes == episodes[:1]
    assert cached[2][0].pubdate.isoformat() == '2026-12-02T12:00:00+00:00'


def test_search_refresh_updates_rotated_download_credentials_without_duplicate_cache_rows(cached_search, requests_mock):
    provider, series, episodes, database = cached_search
    requests_mock.get('https://indexer.test/api', text=feed())
    provider.find_search_results(series, episodes, 'eponly')
    before = database.select('SELECT rowid, identifier, date_added FROM cache_test ORDER BY identifier')
    provider.api_key = 'new-key'
    endpoint = requests_mock.get('https://indexer.test/api', text=feed(key='new-key', size=2048))
    provider.find_search_results(series, episodes, 'eponly')
    after = database.select('SELECT rowid, identifier, date_added FROM cache_test ORDER BY identifier')
    assert after == before
    assert endpoint.last_request.qs['apikey'] == ['new-key']
    assert len(after) == 2
    rows = database.select('SELECT url, size FROM cache_test')
    assert all('apikey=new-key' in row['url'] and row['size'] == 2048 for row in rows)
