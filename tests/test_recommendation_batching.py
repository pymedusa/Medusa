"""Recommendation persistence with isolated databases and no metadata requests."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa.indexers.config import EXTERNAL_TRAKT, INDEXER_TVDBV2
from medusa.show.recommendations import recommended
from medusa.show.recommendations.anilist import AniListPopular

import pytest


class Database:
    """Isolated SQLite fixture with query and transaction tracking."""

    def __init__(self):
        """Create an isolated database fixture."""
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        self.reads = []
        self.batches = []

    def select(self, sql, args=()):
        """Read rows and record the query."""
        self.reads.append((sql, args))
        return [dict(row) for row in self.connection.execute(sql, args)]

    def mass_action(self, statements):
        """Commit statements in one recorded transaction."""
        self.batches.append(statements)
        with self.connection:
            return [self.connection.execute(sql, args) for sql, args in statements]


@pytest.fixture
def databases(monkeypatch):
    """Provide databases."""
    rec, main = Database(), Database()
    rec.connection.execute("""CREATE TABLE shows (recommended_show_id INTEGER PRIMARY KEY,
        source INTEGER, series_id INTEGER, mapped_indexer INTEGER, mapped_series_id INTEGER,
        title TEXT, rating NUMERIC, votes INTEGER, is_anime INTEGER, image_href TEXT,
        image_src TEXT, subcat TEXT, added TEXT, genres TEXT, plot TEXT)""")
    main.connection.execute("""CREATE TABLE indexer_mapping (indexer_id INTEGER, indexer INTEGER,
        mindexer_id INTEGER, mindexer INTEGER, UNIQUE(indexer_id,indexer,mindexer_id,mindexer))""")
    monkeypatch.setattr(recommended.db, 'DBConnection', lambda filename=None: rec if filename else main)
    yield rec, main
    rec.connection.close()
    main.connection.close()


def show(number, **changes):
    """Provide show."""
    values = dict(source=EXTERNAL_TRAKT, series_id=number, title='Fixture', rating=7.0, votes=12,
                  is_anime=False, image_href='https://fixture.invalid', image_src='local.jpg',
                  subcat='popular', genres=['drama'], plot='Fixture plot', mapped_indexer=None,
                  mapped_series_id=None, ids={'tvdb_id': 1000 + number})
    values.update(changes)
    return SimpleNamespace(**values)


def test_recommendations_and_external_ids_are_batched_and_preserved(databases):
    """Verify recommendations and external ids are batched and preserved."""
    rec, main = databases
    recommended.RecommendedShow.save_many([show(i) for i in range(205)])
    assert len(rec.reads) == 3
    assert [len(batch) for batch in rec.batches] == [100, 100, 5]
    assert [len(batch) for batch in main.batches] == [100, 100, 5]
    assert rec.connection.execute('SELECT COUNT(*) FROM shows').fetchone()[0] == 205
    assert main.connection.execute('SELECT COUNT(*) FROM indexer_mapping').fetchone()[0] == 205
    original_date = rec.connection.execute('SELECT added FROM shows WHERE series_id=1').fetchone()[0]
    recommended.RecommendedShow.save_many([show(1, title='Updated', mapped_indexer=INDEXER_TVDBV2, mapped_series_id=1001)])
    recommended.RecommendedShow.save_many([show(1, title='Updated again')])
    row = dict(rec.connection.execute('SELECT * FROM shows WHERE series_id=1').fetchone())
    assert row['title'] == 'Updated again'
    assert row['mapped_indexer'] == INDEXER_TVDBV2 and row['mapped_series_id'] == 1001
    assert row['added'] == original_date
    assert main.connection.execute('SELECT COUNT(*) FROM indexer_mapping').fetchone()[0] == 205


def test_duplicate_list_entries_keep_latest_metadata_and_known_mapping(databases):
    """Verify duplicate list entries keep latest metadata and known mapping."""
    rec, _ = databases
    recommended.RecommendedShow.save_many([
        show(1, mapped_indexer=INDEXER_TVDBV2, mapped_series_id=1001), show(1, title='Newest'),
    ])
    rows = rec.select('SELECT * FROM shows')
    assert len(rows) == 1 and rows[0]['title'] == 'Newest'
    assert rows[0]['mapped_series_id'] == 1001


def test_anilist_fetch_hands_accepted_results_to_batch_writer(databases, monkeypatch):
    """Verify anilist fetch hands accepted results to batch writer."""
    rec, _ = databases
    source = AniListPopular()
    source.session = SimpleNamespace(post=Mock(return_value=SimpleNamespace(
        json=lambda: {'data': {'Page': {'media': [{'id': 1}, {'id': 2}]}}})))
    monkeypatch.setattr(source, '_create_recommended_show', lambda value: show(value['id']))
    assert len(source.fetch_popular_shows(2026, 'fall')) == 2
    assert [len(batch) for batch in rec.batches] == [2]


def test_reading_recommendations_reuses_one_mapping_batch(databases, monkeypatch):
    """Recommendation records and constructor membership share the same mapping rows."""
    from medusa import app
    rec, main = databases
    recommended.RecommendedShow.save_many([show(number) for number in range(10)])
    library_show = SimpleNamespace(indexer=INDEXER_TVDBV2, series_id=1001,
                                   identifier=SimpleNamespace(slug='tvdb1001'))
    monkeypatch.setattr(app, 'showList', [library_show])
    rec.reads.clear()
    main.reads.clear()
    rows = recommended.get_recommended_shows()
    assert len(rows) == 10
    assert rows[1].ids == {'tvdb_id': 1001}
    assert rows[1].show_in_list == 'tvdb1001'
    assert rows[0].show_in_list is None
    assert len(rec.reads) == len(main.reads) == 1
