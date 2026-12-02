"""Startup duplicate detection stays linear without weakening normal add checks."""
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
    rows = [{'indexer': indexer, 'indexer_id': series_id, 'location': '/unused'} for indexer, series_id in identities]
    monkeypatch.setattr(application_module.db, 'DBConnection', lambda: SimpleNamespace(select=lambda query: rows))
    application_module.Application.load_shows_from_db()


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


def test_show_restoration_reuses_one_database_wrapper_per_show(monkeypatch):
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
    factory = Mock(side_effect=[first, second])
    monkeypatch.setattr(series_module.db, 'DBConnection', factory)
    one, two = Series(1, 83), Series(1, 84)
    assert factory.call_count == 2
    assert (one.name, one.imdb_info['title']) == ('First DB', 'First DB')
    assert (two.name, two.imdb_info['title']) == ('Second DB', 'Second DB')
    assert one.search_templates.main_db_con is first
    assert two.search_templates.main_db_con is second
