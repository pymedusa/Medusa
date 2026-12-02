"""Startup duplicate detection stays linear without weakening normal add checks."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa import __main__ as application_module
from medusa.helper.exceptions import MultipleShowObjectsException
from medusa.show.show import Show
from medusa.tv.series import Series

import pytest


@pytest.fixture
def startup(monkeypatch, caplog):
    """Use real Series construction while isolating database and airdate I/O."""
    caplog.set_level('INFO', logger=application_module.logger.name)
    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 1)
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', 0)
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    monkeypatch.setattr(Series, 'prev_airdate', property(lambda self: None))
    monkeypatch.setattr(Series, 'next_airdate', property(lambda self: None))
    errors = Mock()
    monkeypatch.setattr(application_module.exception_handler, 'handle', errors)
    return errors


def load_rows(monkeypatch, identities):
    """Feed the startup loader database identities in their original order."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.executescript('CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, location TEXT); '
                             'CREATE INDEX show_identity ON tv_shows(indexer,indexer_id); '
                             'CREATE TABLE imdb_info (indexer INTEGER, indexer_id INTEGER);')
    connection.executemany('INSERT INTO tv_shows VALUES (?,?,?)',
                           [(indexer, series_id, '/unused') for indexer, series_id in identities])

    def select(query, args=None):
        return [dict(row) for row in connection.execute(query, args or [])]

    monkeypatch.setattr(application_module.db, 'DBConnection', lambda: SimpleNamespace(select=select))
    try:
        application_module.Application.load_shows_from_db()
    finally:
        connection.close()


def test_startup_uses_identity_membership_and_preserves_indexer_collisions(startup, monkeypatch):
    """Loading many rows must never scan the growing library for duplicates."""
    scan = Mock(side_effect=AssertionError('startup performed a linear show scan'))
    monkeypatch.setattr(Show, 'find_by_id', scan)
    identities = [(1, number) for number in range(1, 1001)] + [(3, 1), (1, 1)]
    load_rows(monkeypatch, identities)
    scan.assert_not_called()
    assert [(show.indexer, show.series_id) for show in app.showList] == identities[:-1]
    startup.assert_called_once()
    assert isinstance(startup.call_args.args[0], MultipleShowObjectsException)


def test_startup_retries_a_failed_identity_and_rebuilds_its_lookup_on_reload(startup, monkeypatch):
    """Failed construction must not reserve an identity, even across reloads."""
    failing_load = Mock(side_effect=[ValueError('bad metadata'), None])
    monkeypatch.setattr(Series, '_load_from_db', failing_load)
    load_rows(monkeypatch, [(1, 83), (1, 83)])
    assert len(app.showList) == 1
    startup.assert_called_once()
    first = app.showList[0]
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    load_rows(monkeypatch, [(1, 83)])
    assert len(app.showList) == 1
    assert app.showList[0] is not first


def test_normal_construction_still_rejects_existing_shows(startup):
    """Callers outside startup continue checking the live show list."""
    existing = Series(1, 83)
    app.showList.append(existing)
    with pytest.raises(MultipleShowObjectsException):
        Series(1, 83)
    assert Series(3, 83).indexer == 3


def test_show_restoration_does_not_pin_loader_wrappers_for_lazy_templates(monkeypatch):
    """Metadata helpers share a load's wrapper without pinning later DB loads."""
    from collections import defaultdict
    from medusa.tv import series as series_module
    from medusa import scene_exceptions

    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 1)
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', 0)
    monkeypatch.setattr(scene_exceptions, 'exceptions_cache', defaultdict(lambda: defaultdict(set)))

    def database(name):
        row = defaultdict(str, show_id=1, indexer=1, show_name=name, notify_list='{}')

        def select(query, args=None):
            if 'FROM tv_shows' in query:
                return [row]
            if 'FROM imdb_info' in query:
                return [{'title': name}]
            return []

        return Mock(select=Mock(side_effect=select))

    first, second = database('First DB'), database('Second DB')
    current = database('Current DB')
    factory = Mock(side_effect=[first, second, current, current])
    monkeypatch.setattr(series_module.db, 'DBConnection', factory)
    one, two = Series(1, 83), Series(1, 84)
    assert factory.call_count == 2
    assert (one.name, one.imdb_info['title']) == ('First DB', 'First DB')
    assert (two.name, two.imdb_info['title']) == ('Second DB', 'Second DB')
    assert one._search_templates is None
    assert two._search_templates is None
    assert one.search_templates.main_db_con is current
    assert two.search_templates.main_db_con is current
    assert factory.call_count == 4


def test_restore_batches_preserve_first_records_order_and_duplicate_bounds():
    """Duplicate shows/IMDb records cannot alter precedence or fill a raw-library cache."""
    from medusa.show.library_restore import series_restore_batches

    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.executescript('CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, location TEXT, show_name TEXT); '
                             'CREATE INDEX show_identity ON tv_shows(indexer,indexer_id); '
                             'CREATE TABLE imdb_info (indexer INTEGER,indexer_id INTEGER,title TEXT); '
                             'CREATE INDEX imdb_identity ON imdb_info(indexer,indexer_id);')
    connection.executemany('INSERT INTO tv_shows(rowid,indexer,indexer_id,location,show_name) VALUES (?,?,?,?,?)', [
        (-2, 1, 83, '/first', 'First'), (0, 3, 83, '/other-indexer', 'Other indexer'),
        (3, 1, 84, '/missing-imdb', 'No IMDb'), (4, 1, 83, '/duplicate', 'Duplicate'),
    ])
    connection.executemany('INSERT INTO imdb_info VALUES (?,?,?)',
                           [(1, 83, 'First IMDb'), (3, 83, 'Other IMDb')] + [(1, 83, 'Duplicate IMDb')] * 1000)
    queries = []

    def select(query, args):
        result = [dict(row) for row in connection.execute(query, args)]
        queries.append((query, args, len(result)))
        return result

    try:
        batches = list(series_restore_batches(SimpleNamespace(select=select), batch_size=2))
        rows = [row for batch, _ in batches for row in batch]
        assert [row['restore_rowid'] for row in rows] == [-2, 0, 3, 4]
        assert [row['show_name'] for row in rows] == ['First', 'Other indexer', 'No IMDb', 'First']
        assert rows[-1]['restore_location'] == '/duplicate'
        assert rows[-1]['location'] == '/first'
        assert batches[0][1][(1, 83)][0]['title'] == 'First IMDb'
        assert batches[0][1][(3, 83)][0]['title'] == 'Other IMDb'
        assert (1, 84) not in batches[1][1]
        assert all(count <= 2 and len(args) <= 3 for _, args, count in queries)
    finally:
        connection.close()


def test_preloaded_show_and_imdb_rows_avoid_redundant_queries(monkeypatch):
    """The ordinary hydration path consumes batches without retaining a loader cache."""
    from collections import defaultdict
    from medusa.tv import series as series_module

    monkeypatch.setattr(app, 'showList', [])
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 1)
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', 0)
    row = defaultdict(str, show_id=1, indexer=1, indexer_id=83, show_name='Preloaded', notify_list='{}')
    queries = []

    def select(query, args=None):
        queries.append((query, args))
        assert 'FROM tv_shows' not in query and 'FROM imdb_info' not in query
        return []

    database = SimpleNamespace(select=select)
    factory = Mock(side_effect=AssertionError('constructed an unnecessary wrapper'))
    monkeypatch.setattr(series_module.db, 'DBConnection', factory)
    metadata = {'title': 'Supplied IMDb', 'rating': '8.5'}
    show = Series(1, 83, db_row=row, imdb_rows=(metadata,), database=database)
    assert (show.name, show.imdb_info) == ('Preloaded', metadata)
    assert not show.dirty
    assert show._search_templates is None
    assert not any(value is row or value is database for value in vars(show).values())
    factory.assert_not_called()
