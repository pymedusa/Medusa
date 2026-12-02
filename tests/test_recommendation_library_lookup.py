"""Recommendation matching batches both mapping directions without stale state."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db
from medusa.helpers.externals import load_externals_from_db, show_in_library
from medusa.indexers.config import EXTERNAL_TRAKT, INDEXER_TVDBV2
from medusa.show.recommendations import recommended
from medusa.show.recommendations.library_lookup import (
    RecommendationLibraryLookup, batch_library_matches, deferred_library_lookup,
)

import pytest


@pytest.fixture
def mappings_db(monkeypatch):
    """Use production mapping rules with isolated SQLite and no provider calls."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE indexer_mapping (indexer INTEGER, indexer_id NUMERIC, mindexer INTEGER, mindexer_id NUMERIC)')
    calls = []

    def select(sql, values):
        calls.append((sql, values))
        return [dict(row) for row in connection.execute(sql, values)]

    monkeypatch.setattr(db, 'DBConnection', lambda *args: SimpleNamespace(select=select))
    monkeypatch.setattr(app, 'showList', [])
    yield connection, calls
    connection.close()


def library_show(indexer, number):
    """Construct only the fields needed to match a library identity."""
    return SimpleNamespace(indexer=indexer, indexerid=number, series_id=number,
                           identifier=SimpleNamespace(slug=f'{indexer}:{number}'))


def test_bidirectional_mapping_and_library_order_match_existing_behavior(mappings_db, monkeypatch):
    """Keep last mapping values and first library-show precedence."""
    connection, _ = mappings_db
    connection.executemany('INSERT INTO indexer_mapping VALUES (?,?,?,?)', [
        (EXTERNAL_TRAKT, 10, INDEXER_TVDBV2, 83),
        (3, 84, EXTERNAL_TRAKT, 10),
        (EXTERNAL_TRAKT, 11, INDEXER_TVDBV2, 85),
        (EXTERNAL_TRAKT, 11, INDEXER_TVDBV2, 86),
    ])
    monkeypatch.setattr(app, 'showList', [library_show(3, 84), library_show(INDEXER_TVDBV2, 83), library_show(INDEXER_TVDBV2, 86)])
    lookup = RecommendationLibraryLookup([(EXTERNAL_TRAKT, 10), (EXTERNAL_TRAKT, 11), (EXTERNAL_TRAKT, 99)])
    for number in (10, 11, 99):
        assert lookup.externals[(EXTERNAL_TRAKT, number)] == load_externals_from_db(EXTERNAL_TRAKT, number)
        assert lookup.find(EXTERNAL_TRAKT, number) is show_in_library(EXTERNAL_TRAKT, number)


def test_large_pass_batches_reads_and_releases_state_between_passes(mappings_db, monkeypatch):
    """Bound query parameters and rebuild membership when the library changes."""
    connection, calls = mappings_db
    connection.executemany('INSERT INTO indexer_mapping VALUES (?,?,?,?)',
                           [(EXTERNAL_TRAKT, number, INDEXER_TVDBV2, number) for number in range(205)])
    monkeypatch.setattr(app, 'showList', [library_show(INDEXER_TVDBV2, 204)])
    first = RecommendationLibraryLookup((EXTERNAL_TRAKT, number) for number in range(205))
    assert len(calls) == 3
    assert max(len(values) for _, values in calls) <= 400
    assert first.find(EXTERNAL_TRAKT, 204) is app.showList[0]
    monkeypatch.setattr(app, 'showList', [])
    second = RecommendationLibraryLookup([(EXTERNAL_TRAKT, 204)])
    assert second.find(EXTERNAL_TRAKT, 204) is None


def test_provider_fetch_defers_constructor_reads_and_refreshes_cached_objects(mappings_db, monkeypatch):
    """Both new and cached recommendation objects get one current membership pass."""
    connection, calls = mappings_db
    connection.execute('INSERT INTO indexer_mapping VALUES (?,?,?,?)', [EXTERNAL_TRAKT, 10, INDEXER_TVDBV2, 83])
    show = library_show(INDEXER_TVDBV2, 83)
    monkeypatch.setattr(app, 'showList', [show])
    individual = Mock(side_effect=AssertionError('Unexpected per-item lookup'))
    monkeypatch.setattr(recommended, 'show_in_library', individual)
    provider = recommended.BasePopular(source=EXTERNAL_TRAKT)
    provider.cache_subfolder = 'fixture'

    @batch_library_matches
    def fetch(cached=None):
        return False, [cached or recommended.RecommendedShow(provider, 10, 'Fixture')], []

    result = fetch()
    item = result[1][0]
    assert item.show_in_list == show.identifier.slug
    assert len(calls) == 1
    monkeypatch.setattr(app, 'showList', [])
    assert fetch(item)[1][0].show_in_list is None
    assert len(calls) == 2
    assert not deferred_library_lookup.get()
    individual.assert_not_called()


def test_failed_fetch_restores_standalone_lookup_behavior():
    """A failed provider cannot suppress later constructor lookups in its thread."""
    @batch_library_matches
    def fail():
        raise ValueError('failed provider')

    with pytest.raises(ValueError):
        fail()
    assert not deferred_library_lookup.get()



def test_null_identity_does_not_match_a_row_selected_for_another_endpoint(mappings_db, monkeypatch):
    """Batch row distribution must preserve SQL equality semantics for NULL IDs."""
    connection, _ = mappings_db
    connection.execute('INSERT INTO indexer_mapping VALUES (?,?,?,?)', [EXTERNAL_TRAKT, None, INDEXER_TVDBV2, 83])
    monkeypatch.setattr(app, 'showList', [library_show(INDEXER_TVDBV2, 83)])
    lookup = RecommendationLibraryLookup([(EXTERNAL_TRAKT, None), (INDEXER_TVDBV2, 83)])
    assert lookup.externals[(EXTERNAL_TRAKT, None)] == load_externals_from_db(EXTERNAL_TRAKT, None) == {}
    assert lookup.find(EXTERNAL_TRAKT, None) is show_in_library(EXTERNAL_TRAKT, None) is None
