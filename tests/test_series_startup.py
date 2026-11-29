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
def startup(monkeypatch):
    """Use real Series construction while isolating database and airdate I/O."""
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
