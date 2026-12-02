"""Regression coverage for stale episode-zero records during show updates."""

import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db
from medusa.helper.exceptions import EpisodeDeletedException
from medusa.indexers.exceptions import IndexerError, IndexerSeasonNotFound
from medusa.queues import show_queue
from medusa.tv.episode import Episode
from medusa.tv.series import Series

import pytest


class IndexedShow(dict):
    """Model the indexer's explicit missing-season response."""

    def __getitem__(self, season):
        """Raise the same exception as an indexer for an absent season."""
        try:
            return super(IndexedShow, self).__getitem__(season)
        except KeyError:
            raise IndexerSeasonNotFound('Season not found')


@pytest.fixture
def library(monkeypatch, tmp_path):
    """Run production reconciliation and deletion against isolated SQLite rows."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.executescript(
        'CREATE TABLE tv_shows (show_id INTEGER, indexer INTEGER, indexer_id INTEGER, show_name TEXT);'
        'CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER, location TEXT);'
        'INSERT INTO tv_shows VALUES (1, 1, 12, "Example");'
        'INSERT INTO tv_shows VALUES (2, 3, 12, "Other indexer");'
        'INSERT INTO tv_shows VALUES (3, 1, 13, "Other show");'
    )
    media = tmp_path / 'Example.S05E00.mkv'
    media.write_bytes(b'original media')
    rows = [(1, 12, 5, 0), (1, 12, 5, 1), (1, 12, 0, 1),
            (1, 12, 6, 0), (3, 12, 5, 0), (1, 13, 5, 0)]
    connection.executemany('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?)',
                           [row + (str(media),) for row in rows])
    database = Mock()
    database.select.side_effect = lambda sql, args=None: connection.execute(sql, args or []).fetchall()
    database.action.side_effect = lambda sql, args=None: connection.execute(sql, args or [])

    def write_batch(queries):
        with connection:
            return [connection.execute(*query) for query in queries if query]

    database.mass_action.side_effect = write_batch
    monkeypatch.setattr(db, 'DBConnection', Mock(return_value=database))

    show = Mock()
    show.indexer = 1
    show.series_id = show.indexerid = 12
    show.name = 'Example'
    show.episodes = {}
    indexed = IndexedShow({0: {1: {}}, 5: {1: {}}, 6: {}})
    api = {12: indexed}
    show.indexer_api = api

    def get_episode(season, number, no_create=False, **kwargs):
        episodes = show.episodes.setdefault(season, {})
        if number not in episodes and not no_create:
            episode = Episode.__new__(Episode)
            episode.__dict__.update(series=show, season=season, episode=number,
                                    lock=threading.RLock(), _TV__dirty=False, load_from_db=Mock(),
                                    load_from_indexer=Mock(), get_sql=Mock(return_value=None))
            episodes[number] = episode
        return episodes.get(number)

    show.get_episode.side_effect = get_episode
    show.load_episodes_from_db.side_effect = lambda seasons=None: Series.load_episodes_from_db(show, seasons)
    show.load_episodes_from_indexer.side_effect = lambda seasons=None: Series.load_episodes_from_indexer(show, seasons, tvapi=api)
    monkeypatch.setattr(show_queue.ShowQueueItem, 'run', Mock())
    monkeypatch.setattr(show_queue.ws, 'Message', Mock())
    monkeypatch.setattr(show_queue, 'replace_images', Mock())
    monkeypatch.setattr(app, 'show_queue_scheduler', Mock())
    yield SimpleNamespace(connection=connection, show=show, indexed=indexed, media=media)
    connection.close()


def update(library, season_only):
    """Execute the real full-show or selected-season update body."""
    item = Mock(show=library.show, seasons=[5], to_json={})
    queue_class = show_queue.QueueItemSeasonUpdate if season_only else show_queue.QueueItemUpdate
    queue_class.run(item)


def saved_rows(library):
    """Read episode identities remaining in the database."""
    return {tuple(row) for row in library.connection.execute('SELECT indexer, showid, season, episode FROM tv_episodes')}


@pytest.mark.parametrize('season_only', [False, True])
@pytest.mark.parametrize('missing_season', [False, True])
def test_update_removes_orphan_zero_without_removing_other_shows_or_media(library, season_only, missing_season):
    """Reconcile stale zero records, retaining specials and unrelated identities."""
    if missing_season:
        del library.indexed[5]
    library.show.get_episode(5, 0)

    update(library, season_only)

    expected = {(1, 12, 0, 1), (3, 12, 5, 0), (1, 13, 5, 0)}
    if not missing_season:
        expected.add((1, 12, 5, 1))
    if season_only:
        expected.add((1, 12, 6, 0))
    assert saved_rows(library) == expected
    assert 0 not in library.show.episodes[5]
    assert library.media.read_bytes() == b'original media'


@pytest.mark.parametrize('season_only', [False, True])
def test_indexer_backed_episode_zero_is_retained(library, season_only):
    """A zero episode actually present on the indexer is not an orphan."""
    library.indexed[5][0] = {}

    update(library, season_only)

    assert (1, 12, 5, 0) in saved_rows(library)
    assert (1, 12, 0, 1) in saved_rows(library)


@pytest.mark.parametrize('season_only', [False, True])
def test_indexer_failure_preserves_episode_zero(library, season_only):
    """Do not treat an unavailable episode listing as evidence of deletion."""
    before = saved_rows(library)
    library.show.load_episodes_from_indexer.side_effect = IndexerError('Indexer unavailable')

    update(library, season_only)

    assert saved_rows(library) == before


def test_indexer_zero_is_not_imported_as_a_new_episode(library):
    """Recognizing an existing zero must not start importing new zero records."""
    library.indexed[7] = {0: {}}

    update(library, False)

    assert (1, 12, 7, 0) not in saved_rows(library)
    assert all(call.args[:2] != (7, 0) for call in library.show.get_episode.call_args_list)


def test_delete_episode_is_scoped_to_indexer(library):
    """Deleting one episode must not delete another indexer's matching show ID."""
    episode = library.show.get_episode(5, 0)

    with pytest.raises(EpisodeDeletedException):
        episode.delete_episode()

    library.show.invalidate_prev_airdate.assert_called_once_with()
    assert (1, 12, 5, 0) not in saved_rows(library)
    assert (3, 12, 5, 0) in saved_rows(library)
    assert library.media.read_bytes() == b'original media'
