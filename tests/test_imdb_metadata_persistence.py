# coding=utf-8
"""SQLite regression tests for saving cached IMDb metadata."""
from __future__ import unicode_literals

import sqlite3
import threading

from medusa import app, db
from medusa.tv import series as series_module
from medusa.tv.series import Series

from mock.mock import Mock

import pytest


@pytest.fixture
def imdb_database(monkeypatch):
    """Exercise Series.save_to_db and the real upsert against isolated tables."""
    connection = sqlite3.connect(':memory:')
    connection.execute(
        'CREATE TABLE imdb_info (imdb_info_id INTEGER PRIMARY KEY, indexer NUMERIC, indexer_id INTEGER, '
        'imdb_id TEXT, title TEXT, year NUMERIC, genres TEXT, rating TEXT, votes INTEGER, runtimes NUMERIC, '
        'plot TEXT, countries TEXT, country_codes TEXT, akas TEXT, certificates TEXT, last_update INTEGER)'
    )
    connection.execute(
        'CREATE TABLE tv_shows (indexer, indexer_id, show_name, location, network, genre, classification, '
        'runtime, quality, airs, status, flatten_folders, paused, air_by_date, anime, scene, sports, templates, '
        'subtitles, notify_list, dvdorder, startyear, lang, imdb_id, last_update_indexer, rls_ignore_words, '
        'rls_require_words, rls_ignore_exclude, rls_require_exclude, default_ep_status, plot, airdate_offset, show_lists)'
    )
    database = object.__new__(db.DBConnection)
    database.filename = 'imdb-persistence-{0}'.format(id(connection))
    database.row_type = 'dict'
    database.connection = connection
    monkeypatch.setitem(db.db_locks, database.filename, threading.Lock())
    monkeypatch.setattr(series_module, 'db', Mock(DBConnection=Mock(return_value=database)))
    yield database
    connection.close()


@pytest.fixture
def show(monkeypatch):
    """Create a series without loading application data or contacting providers."""
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    result = Series(1, 100, quality=1, season_folders=1, enabled_subtitles=1)
    result.name = 'Example Show'
    result.imdb_id = 'tt1111111'
    result.imdb_info = {'imdb_id': result.imdb_id, 'year': 2020, 'title': result.name}
    return result


def saved_info(database, indexer=1, series_id=100):
    """Read the persisted metadata for a single show."""
    return database.select('SELECT * FROM imdb_info WHERE indexer = ? AND indexer_id = ?', [indexer, series_id])


def test_imdb_partial_refresh_saves_only_supplied_values(imdb_database, show, requests_mock, imdb_warnings):
    """Exercise two metadata-only saves, including an explicit clear."""
    show.start_year = 2020
    show.imdb_info.update(rating='8.1', votes=100, runtimes=48, genres='Drama', plot='Old plot', akas='Old::US', certificates='TV-PG')
    show.save_to_db()
    title = {'id': show.imdb_id, 'titleType': {'id': 'tvSeries', 'canHaveEpisodes': True}}
    partial = dict(title, titleText=None, releaseYear=None, ratingsSummary={'aggregateRating': 8.4}, genres=None, plot=None)
    empty = dict(title, releaseYear={'year': 0}, ratingsSummary={'voteCount': 0, 'aggregateRating': None}, genres={'genres': []},
                 plot={'id': 'po1234567', 'plotText': {'plainText': ''}})
    response = requests_mock.post('https://api.graphql.imdb.com/', [
        {'json': {'data': {'title': partial}}}, {'json': {'data': {'title': empty}}},
    ])

    show.load_imdb_info()
    show.save_to_db()
    saved = saved_info(imdb_database)[0]
    assert (saved['rating'], saved['votes']) == ('8.4', 100)
    assert (saved['title'], saved['year'], saved['runtimes']) == ('Example Show', 2020, 48)
    assert (saved['genres'], saved['plot'], saved['akas'], saved['certificates']) == ('Drama', 'Old plot', 'Old::US', 'TV-PG')

    show.load_imdb_info()
    show.save_to_db()
    saved = saved_info(imdb_database)[0]
    assert (saved['rating'], saved['votes'], saved['genres'], saved['plot']) == ('8.4', 0, '', '')
    assert saved['year'] == 2020 and saved['runtimes'] == 48
    assert response.call_count == 2
    assert not [record for record in imdb_warnings.records if record.name == 'medusa.imdb']


def test_recreate_metadata_after_row_id_is_reused(imdb_database, show):
    """Deleting metadata must not make its cached row ID unsafe on a later save."""
    show.save_to_db()
    show.imdb_info = saved_info(imdb_database)[0]
    cached = dict(show.imdb_info)
    show.imdb_id = ''
    show.save_to_db()
    assert saved_info(imdb_database) == []

    imdb_database.upsert('imdb_info', {'imdb_id': 'tt2222222', 'year': 2021, 'title': 'Other Show'},
                         {'indexer': 1, 'indexer_id': 200})
    other = saved_info(imdb_database, series_id=200)[0]
    assert other['imdb_info_id'] == cached['imdb_info_id']
    show.imdb_id = cached['imdb_id']

    show.save_to_db()

    restored = saved_info(imdb_database)[0]
    assert restored['imdb_info_id'] != other['imdb_info_id']
    assert restored['title'] == cached['title']
    assert saved_info(imdb_database, series_id=200) == [other]
    assert show.imdb_info == cached
    assert len(imdb_database.select('SELECT * FROM imdb_info')) == 2


@pytest.mark.parametrize('existing', [False, True])
def test_cached_identifiers_cannot_change_metadata_ownership(imdb_database, show, existing):
    """Both inserts and updates must use the current show's identifiers."""
    imdb_database.upsert('imdb_info', {'imdb_id': 'tt1111111', 'year': 2020, 'title': 'Other provider'},
                         {'indexer': 2, 'indexer_id': 200})
    other = saved_info(imdb_database, indexer=2, series_id=200)[0]
    if existing:
        show.save_to_db()
        original_id = saved_info(imdb_database)[0]['imdb_info_id']
    show.imdb_info = dict(other, title='Updated title')
    cached = dict(show.imdb_info)
    show.name = 'Updated show'

    show.save_to_db()

    current = saved_info(imdb_database)[0]
    assert current['title'] == 'Updated title'
    assert current['imdb_id'] == show.imdb_id
    assert current['imdb_info_id'] != other['imdb_info_id']
    if existing:
        assert current['imdb_info_id'] == original_id
    assert saved_info(imdb_database, indexer=2, series_id=200) == [other]
    assert show.imdb_info == cached
    assert len(imdb_database.select('SELECT * FROM imdb_info')) == 2


def test_normal_metadata_update_preserves_row_id(imdb_database, show):
    """Updating cached metadata must keep one row and persist the new values."""
    show.save_to_db()
    show.imdb_info = saved_info(imdb_database)[0]
    original_id = show.imdb_info['imdb_info_id']
    show.imdb_info['title'] = 'New title'
    show.name = 'New title'

    show.save_to_db()

    rows = saved_info(imdb_database)
    assert len(rows) == 1
    assert rows[0]['imdb_info_id'] == original_id
    assert rows[0]['title'] == 'New title'
    assert show.dirty is False


@pytest.mark.parametrize('missing', ['imdb_id', 'year'])
def test_missing_metadata_still_removes_existing_row(imdb_database, show, missing):
    """Preserve cleanup when there is no IMDb ID or metadata year."""
    show.save_to_db()
    if missing == 'imdb_id':
        show.imdb_id = ''
    else:
        show.imdb_info['year'] = None
        show.name = 'Changed show'

    show.save_to_db()

    assert saved_info(imdb_database) == []
