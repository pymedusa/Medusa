# coding=utf-8
"""Regression tests for duplicate show records encountered during startup."""
import logging
import sqlite3

from medusa import __main__ as main, app
from medusa.helper.exceptions import MultipleShowObjectsException
from medusa.init.logconfig import StyleAdapter, standard_logger
from medusa.tv import series

from mock.mock import Mock

import pytest


@pytest.fixture
def startup_database(monkeypatch, caplog):
    """Use real startup loading and Series construction with an isolated SQLite database."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    columns = (
        'show_name location network genre classification runtime quality airs status flatten_folders '
        'paused startyear air_by_date lang subtitles notify_list imdb_id last_update_indexer dvdorder '
        'rls_require_words rls_ignore_words sports anime scene default_ep_status plot airdate_offset '
        'templates rls_ignore_exclude rls_require_exclude show_lists'
    ).split()
    connection.execute(
        'CREATE TABLE tv_shows (show_id INTEGER PRIMARY KEY, indexer NUMERIC, indexer_id NUMERIC, '
        + ', '.join(column + " DEFAULT ''" for column in columns) + ')')
    connection.execute('CREATE TABLE imdb_info (indexer NUMERIC, indexer_id NUMERIC)')
    database = Mock()
    database.select.side_effect = lambda sql, args=(): connection.execute(sql, args).fetchall()
    monkeypatch.setattr(main.db, 'DBConnection', Mock(return_value=database))
    monkeypatch.setattr(series, 'load_externals_from_db', lambda *args: {})
    monkeypatch.setattr(series.Series, 'init_search_templates', lambda self: None)
    monkeypatch.setattr(series.Series, 'prev_airdate', property(lambda self: 0))
    monkeypatch.setattr(series.Series, 'next_airdate', property(lambda self: 0))
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 1)
    monkeypatch.setattr(app, 'SEASON_FOLDERS_DEFAULT', 1)
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', False)
    monkeypatch.setattr(app, 'showList', [])
    test_logger = standard_logger('test.duplicate_show_startup')
    monkeypatch.setattr(main, 'logger', StyleAdapter(test_logger))
    monkeypatch.setattr(main.exception_handler, 'logger', test_logger)
    caplog.set_level(logging.ERROR, logger=test_logger.name)
    yield connection
    connection.close()


def insert_shows(connection, rows):
    """Insert explicit primary keys so the diagnostic identifies the conflicting rows."""
    connection.executemany(
        'INSERT INTO tv_shows(show_id, indexer, indexer_id, show_name, location) VALUES (?, ?, ?, ?, ?)', rows)


@pytest.mark.parametrize('count', [2, 3])
@pytest.mark.parametrize('same_directory', [False, True])
def test_duplicate_startup_reports_all_conflicting_rows(startup_database, caplog, count, same_directory):
    """Keep the existing load behavior and all stored data while explaining the conflict."""
    rows = [
        (row_id, 3, 66191, 'Woodland {0} café'.format(row_id),
         '/tv/woodland' if same_directory else '/tv/woodland-{0}'.format(row_id))
        for row_id in range(11, 11 + count)
    ]
    # Similar identifiers elsewhere must not appear in this diagnostic.
    rows.extend([(21, 1, 66191, 'Other provider', '/tv/other-provider'),
                 (22, 3, 99999, 'Other series', '/tv/other-series')])
    insert_shows(startup_database, rows)
    changes = startup_database.total_changes

    main.Application.load_shows_from_db()

    assert [(show.indexer, show.series_id, show.show_id) for show in app.showList] == [
        (3, 66191, 11), (1, 66191, 21), (3, 99999, 22),
    ]
    [record] = [record for record in caplog.records if record.levelno >= logging.ERROR]
    message = record.getMessage()
    assert 'indexer 3, series 66191. Loaded show_id 11' in message
    for row_id, _, _, name, location in rows[:count]:
        assert repr((row_id, name, location)) in message
    assert 'Other provider' not in message
    assert 'Other series' not in message
    assert 'All records were retained' in message
    assert 'Back up the database' in message
    assert startup_database.total_changes == changes


@pytest.mark.parametrize('rows', [
    [],
    [(11, 3, 66191, 'One show', '/tv/one')],
    [(11, 1, 66191, 'TVDB show', '/tv/tvdb'), (12, 3, 66191, 'TVmaze show', '/tv/tvmaze')],
])
def test_unique_startup_does_not_report_conflicts(startup_database, caplog, rows):
    """Empty libraries, unique rows and matching numeric IDs across providers remain valid."""
    insert_shows(startup_database, rows)

    main.Application.load_shows_from_db()

    assert [(show.show_id, show.indexer, show.series_id) for show in app.showList] == [
        (row[0], row[1], row[2]) for row in rows
    ]
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


@pytest.mark.parametrize('error', [ValueError('Invalid show data'), MultipleShowObjectsException('Other ambiguity')])
def test_unrelated_load_failure_keeps_existing_error_handling(startup_database, monkeypatch, caplog, error):
    """A failure without duplicate database rows must not be diagnosed as database duplication."""
    insert_shows(startup_database, [
        (11, 3, 66191, 'Broken show', '/tv/broken'), (12, 3, 99999, 'Good show', '/tv/good'),
    ])
    original = series.Series._load_from_db

    def load(show):
        if show.series_id == 66191:
            raise error
        return original(show)

    monkeypatch.setattr(series.Series, '_load_from_db', load)

    main.Application.load_shows_from_db()

    assert [(show.indexer, show.series_id) for show in app.showList] == [(3, 99999)]
    assert 'There was an error creating the show in /tv/broken' in caplog.text
    assert str(error) in caplog.text
    assert 'Duplicate tv_shows' not in caplog.text
    assert startup_database.execute('SELECT COUNT(*) FROM tv_shows').fetchone()[0] == 2


def test_diagnostic_identifies_the_row_series_actually_loaded(startup_database, caplog):
    """The startup scan and the Series lookup can visit the same rows in different orders."""
    insert_shows(startup_database, [
        (11, 3, 66191, 'First', '/tv/first'), (12, 3, 66191, 'Second', '/tv/second'),
    ])
    startup_database.execute('CREATE INDEX by_series ON tv_shows(indexer, indexer_id, show_id DESC)')

    main.Application.load_shows_from_db()

    assert [show.show_id for show in app.showList] == [12]
    assert 'Loaded show_id 12' in caplog.text
    assert "(11, 'First', '/tv/first')" in caplog.text


def test_failed_load_is_retried_in_startup_order(startup_database, monkeypatch, caplog):
    """A later duplicate can still load after an unrelated failure on the first attempt."""
    insert_shows(startup_database, [
        (11, 3, 66191, 'First', '/tv/first'), (12, 3, 99999, 'Other', '/tv/other'),
        (13, 3, 66191, 'Duplicate', '/tv/duplicate'),
    ])
    original = series.Series._load_from_db
    calls = []

    def load(show):
        calls.append(show.series_id)
        if len(calls) == 1:
            raise MultipleShowObjectsException('Other ambiguity')
        return original(show)

    monkeypatch.setattr(series.Series, '_load_from_db', load)
    main.Application.load_shows_from_db()

    assert calls == [66191, 99999, 66191]
    assert [show.show_id for show in app.showList] == [12, 11]
    assert 'There was an error creating the show in /tv/first' in caplog.text
    assert caplog.text.count('Duplicate tv_shows') == 1


def test_unloadable_duplicates_report_the_load_error_and_the_conflict(startup_database, caplog):
    """Keep the original data error visible when neither duplicate can load."""
    insert_shows(startup_database, [(11, 3, 66191, 'One', '/tv/one'), (12, 3, 66191, 'Two', '/tv/two')])
    startup_database.execute("UPDATE tv_shows SET quality = 'invalid'")

    main.Application.load_shows_from_db()

    assert not app.showList
    assert 'invalid literal for int()' in caplog.text
    assert 'No row was loaded' in caplog.text
    assert caplog.text.count('Duplicate tv_shows') == 1
