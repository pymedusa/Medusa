"""Deleting an episode must not remove a different indexer's colliding identity."""
import sqlite3
from types import SimpleNamespace

from medusa import db
from medusa.helper.exceptions import EpisodeDeletedException

import pytest


def test_episode_deletion_is_scoped_to_its_indexer(create_tvshow, monkeypatch):
    """Equal show, season and episode numbers on two indexers remain independent."""
    connection = sqlite3.connect(':memory:')
    try:
        connection.execute('CREATE TABLE tv_episodes(indexer,showid,season,episode)')
        connection.executemany('INSERT INTO tv_episodes VALUES(?,?,?,?)', [(3, 83, 1, 1), (1, 83, 1, 1)])
        connection.commit()

        def action(sql, args):
            """Execute the production statement on isolated real SQLite rows."""
            with connection:
                connection.execute(sql, args)

        monkeypatch.setattr(db, 'DBConnection', lambda: SimpleNamespace(mass_action=lambda queries: [action(*query) for query in queries]))
        show = create_tvshow(indexer=3, indexerid=83)
        episode = show.get_episode(1, 1, initialize=False)
        with pytest.raises(EpisodeDeletedException):
            episode.delete_episode()
        assert connection.execute('SELECT * FROM tv_episodes').fetchall() == [(1, 83, 1, 1)]
        assert show.get_episode(1, 1, no_create=True) is None
    finally:
        connection.close()


def test_failed_episode_delete_preserves_pending_cached_changes(create_tvshow, monkeypatch):
    """A database failure must not evict the only owner of unsaved episode state."""
    def action(sql, args):
        raise sqlite3.OperationalError('isolated deletion failure')

    monkeypatch.setattr(db, 'DBConnection', lambda: SimpleNamespace(mass_action=lambda queries: [action(*query) for query in queries]))
    show = create_tvshow(indexer=3, indexerid=83)
    episode = show.get_episode(1, 1, initialize=False)
    episode.name = 'Pending title'
    with pytest.raises(sqlite3.OperationalError, match='isolated deletion failure'):
        episode.delete_episode()
    assert show.get_episode(1, 1) is episode
    assert episode.dirty and episode.name == 'Pending title'
