# coding=utf-8
"""Exercise provider cache writes using SQLite and the production batch writer."""

import sqlite3
import threading
from types import SimpleNamespace

from medusa import db
from medusa.helper.exceptions import AuthException
from medusa.name_parser import parser
from medusa.search import core
from medusa.tv.cache import Cache

from mock.mock import Mock

import pytest


@pytest.fixture
def cache_factory(monkeypatch, tmp_path):
    """Use an isolated database regardless of legacy tests replacing DB constructors."""
    connection = sqlite3.connect(str(tmp_path / 'cache.db'))
    database = object.__new__(db.DBConnection)
    database.filename = str(tmp_path / 'cache.db')
    database._db_key = database.filename
    database.row_type = 'dict'
    database.connection = connection
    monkeypatch.setitem(db.db_locks, database.filename, threading.Lock())

    def create(provider_id='nzbgeek'):
        database.action(
            'CREATE TABLE IF NOT EXISTS [{0}] ('
            'identifier TEXT UNIQUE, name TEXT, season NUMERIC, episodes TEXT, '
            'indexer NUMERIC, indexerid NUMERIC, url TEXT, time NUMERIC, quality NUMERIC, '
            'release_group TEXT, date_added NUMERIC, version NUMERIC, seeders NUMERIC, '
            'leechers NUMERIC, size NUMERIC, pubdate NUMERIC, proper_tags TEXT)'.format(provider_id)
        )
        provider = SimpleNamespace(
            name=provider_id, get_id=lambda: provider_id,
            _get_identifier=lambda result: result.identifier,
        )
        cache = Cache(provider)
        cache.provider_db = database
        return cache

    yield create
    connection.close()


@pytest.fixture
def entry(monkeypatch):
    """Prepare realistic search and parser data at a controlled observation time."""
    def prepare(cache, identifier='same-id', timestamp=100, revision=1):
        monkeypatch.setattr('medusa.tv.cache.time', lambda: timestamp)
        result = SimpleNamespace(
            identifier=identifier, name='Example.S01E01.REPACK' if revision == 2 else 'Example.S01E01',
            url='https://example.invalid/{0}/{1}'.format(identifier, revision),
            seeders=10 * revision, leechers=revision, size=1000 * revision, pubdate=timestamp - 10,
        )
        parsed = SimpleNamespace(
            series_name='Example', season_number=revision, episode_numbers=[revision],
            quality=revision, release_group='Group{0}'.format(revision), version=revision,
            proper_tags=['REPACK'] if revision == 2 else [],
            series=SimpleNamespace(series_id=123 + revision, indexer=revision),
        )
        return cache.add_cache_entry(result, parsed)

    return prepare


def rows(cache):
    """Read cache contents including row identity."""
    return cache._get_db().select('SELECT rowid, * FROM [{0}] ORDER BY identifier'.format(cache.provider_id))


@pytest.mark.parametrize('season, fallback, expected', [
    pytest.param(3, None, False, id='other-season'),
    pytest.param(5, None, True, id='matching-episode'),
    pytest.param(5, [], True, id='empty-fallback'),
    pytest.param(5, AuthException('Season search failed'), True, id='failed-fallback'),
])
def test_manual_search_matches_cached_episode(
        monkeypatch, cache_factory, search_provider, create_tvshow, create_tvepisode, season, fallback, expected):
    """Report success only when the requested episode is available in the provider cache."""
    series = create_tvshow(indexer=1, indexerid=421076, name='On Patrol: Live')
    episodes = [create_tvepisode(series, 5, 38)]
    provider = search_provider(search_mode='eponly', search_fallback=fallback is not None)
    provider.cache.provider_db = cache_factory(provider.get_id()).provider_db
    monkeypatch.setattr(core, 'enabled_providers', lambda mode: [provider])
    monkeypatch.setattr(core.name_cache, 'build_name_cache', lambda show: None)
    monkeypatch.setattr(parser, 'name_parser_cache', parser.NameParserCache())
    monkeypatch.setattr(parser.helpers, 'get_show', lambda name, try_indexers: series)
    monkeypatch.setattr(parser.scene_numbering, 'get_custom_numbering', lambda *args: None)

    release = f'On.Patrol.Live.S{season:02d}E38.720p.WEB.H.264-JFF.EZTV'
    responses = [[{'title': release, 'link': 'https://example.invalid/release'}]]
    if provider.search_fallback:
        # An empty response for episode 39 triggers a season search.
        episodes.append(create_tvepisode(series, 5, 39))
        responses.extend([[], fallback])
    provider.search = Mock(side_effect=responses)

    success = core.search_providers(series, episodes, forced_search=True, down_cur_quality=True, manual_search=True)

    assert provider.search.call_count == len(responses)
    assert [row['season'] for row in rows(provider.cache)] == [season]
    cached = provider.cache.get_results(show_slug=series.slug, season=5, episode=38)
    assert [row['name'] for row in cached] == ([release] if expected else [])
    assert success is expected


def test_duplicate_identifiers_in_one_batch(cache_factory, entry):
    """Duplicate provider results update one row and do not abort unrelated inserts."""
    cache = cache_factory()
    queries = [entry(cache), entry(cache, timestamp=200, revision=2), entry(cache, 'other-id')]

    cache._get_db().mass_action(queries)

    by_id = {row['identifier']: row for row in rows(cache)}
    assert set(by_id) == {'same-id', 'other-id'}
    assert by_id['same-id']['date_added'] == 100
    assert by_id['same-id']['time'] == 200
    assert by_id['same-id']['seeders'] == 20
    assert by_id['same-id']['size'] == 2000


@pytest.mark.parametrize('order', [(0, 1), (1, 0)])
def test_overlapping_prepared_batches(cache_factory, entry, order):
    """Two writers preparing an absent identifier can commit in either order."""
    caches = [cache_factory(), cache_factory()]
    queries = [entry(caches[0], timestamp=100), entry(caches[1], timestamp=200, revision=2)]
    assert rows(caches[0]) == []

    for index in order:
        caches[index]._get_db().mass_action([queries[index]])

    stored = rows(caches[0])
    assert len(stored) == 1
    assert stored[0]['date_added'] == (order[0] + 1) * 100
    assert stored[0]['time'] == (order[1] + 1) * 100
    assert stored[0]['seeders'] == (order[1] + 1) * 10


@pytest.mark.parametrize('date_added', [0, 100, None])
def test_existing_row_retains_identity_and_age(cache_factory, entry, date_added):
    """Refresh every mutable field without replacing the row or its original age."""
    cache = cache_factory()
    database = cache._get_db()
    database.mass_action([entry(cache)])
    database.action('UPDATE nzbgeek SET date_added = ?', [date_added])
    original_id = rows(cache)[0]['rowid']

    database.mass_action([entry(cache, timestamp=200, revision=2)])

    assert rows(cache) == [{
        'rowid': original_id, 'identifier': 'same-id', 'name': 'Example.S01E01.REPACK',
        'season': 2, 'episodes': '|2|', 'indexerid': 125, 'indexer': 2,
        'url': 'https://example.invalid/same-id/2', 'time': 200, 'quality': 2,
        'release_group': 'Group2', 'version': 2, 'seeders': 20, 'leechers': 2,
        'size': 2000, 'pubdate': 190, 'proper_tags': 'REPACK', 'date_added': date_added,
    }]


def test_row_removed_after_preparing_refresh(cache_factory, entry):
    """Cache trimming between preparation and writing must not lose the new result."""
    cache = cache_factory()
    database = cache._get_db()
    database.mass_action([entry(cache)])
    refresh = entry(cache, timestamp=200, revision=2)
    database.action('DELETE FROM nzbgeek')

    database.mass_action([refresh])

    assert len(rows(cache)) == 1
    assert rows(cache)[0]['date_added'] == 200
    assert rows(cache)[0]['seeders'] == 20


def test_existing_row_without_url(cache_factory, entry):
    """A missing URL must not make an existing identifier look absent."""
    cache = cache_factory()
    database = cache._get_db()
    database.mass_action([entry(cache)])
    database.action('UPDATE nzbgeek SET url = NULL')

    database.mass_action([entry(cache, timestamp=200, revision=2)])

    assert len(rows(cache)) == 1
    assert rows(cache)[0]['url'] == 'https://example.invalid/same-id/2'
    assert rows(cache)[0]['date_added'] == 100


def test_identifiers_are_scoped_to_provider(cache_factory, entry):
    """The same identifier in another provider must create an independent row."""
    first, second = cache_factory(), cache_factory('other_provider')
    first._get_db().mass_action([entry(first)])
    second._get_db().mass_action([entry(second, timestamp=200, revision=2)])

    assert rows(first)[0]['date_added'] == 100
    assert rows(first)[0]['seeders'] == 10
    assert rows(second)[0]['date_added'] == 200
    assert rows(second)[0]['seeders'] == 20


def test_other_constraint_errors_roll_back_batch(cache_factory, entry):
    """Only identifier conflicts are handled; unrelated failures remain visible."""
    cache = cache_factory()
    database = cache._get_db()
    database.action('CREATE UNIQUE INDEX unique_release_name ON nzbgeek (name)')

    with pytest.raises(sqlite3.IntegrityError):
        database.mass_action([entry(cache), entry(cache, 'other-id')])

    assert rows(cache) == []
