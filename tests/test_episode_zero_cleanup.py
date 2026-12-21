"""Regression coverage for episode reconciliation during show updates."""

import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db
from medusa.helper.exceptions import EpisodeDeletedException
from medusa.indexers.config import INDEXER_IMDB
from medusa.indexers.exceptions import IndexerError, IndexerSeasonNotFound
from medusa.indexers.imdb.api import Imdb
from medusa.queues import show_queue
from medusa.tv.episode import Episode
from medusa.tv.series import Series

import pytest

from requests import Session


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
        'CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER, location TEXT, indexerid INTEGER);'
        'INSERT INTO tv_shows VALUES (1, 1, 12, "Example");'
        'INSERT INTO tv_shows VALUES (2, 3, 12, "Other indexer");'
        'INSERT INTO tv_shows VALUES (3, 1, 13, "Other show");'
    )
    media = tmp_path / 'Example.S05E00.mkv'
    media.write_bytes(b'original media')
    rows = [(1, 12, 5, 0), (1, 12, 5, 1), (1, 12, 0, 1),
            (1, 12, 6, 0), (3, 12, 5, 0), (1, 13, 5, 0)]
    connection.executemany('INSERT INTO tv_episodes (indexer, showid, season, episode, location) VALUES (?, ?, ?, ?, ?)',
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

    def get_episode(season, number, no_create=False):
        episodes = show.episodes.setdefault(season, {})
        if number not in episodes and not no_create:
            saved = connection.execute('SELECT indexerid FROM tv_episodes WHERE indexer = ? AND showid = ? AND season = ? AND episode = ?',
                                       (show.indexer, show.series_id, season, number)).fetchone()
            episode = Episode.__new__(Episode)
            episode.__dict__.update(series=show, season=season, episode=number, indexerid=saved[0] if saved else 0,
                                    update_status_quality=Mock(), check_for_meta_files=Mock(), create_meta_files=Mock(),
                                    lock=threading.RLock(), load_from_db=Mock(),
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
    return item


def saved_rows(library):
    """Read episode identities remaining in the database."""
    return {tuple(row) for row in library.connection.execute('SELECT indexer, showid, season, episode FROM tv_episodes')}


@pytest.mark.parametrize('season_only', [False, True])
@pytest.mark.parametrize('conflict', [False, True])
def test_imdb_keeps_saved_episodes_when_numbering_is_missing(library, season_only, conflict, requests_mock, imdb_warnings, monkeypatch):
    """Silent nulls must survive both missing-season cleanup and individual episode pruning."""
    library.show.indexer = INDEXER_IMDB
    library.show.load_episodes_from_indexer.side_effect = lambda seasons=None: Series.load_episodes_from_indexer(library.show, seasons)
    connection = library.connection
    connection.execute('INSERT INTO tv_shows VALUES (4, 10, 12, "Example")')
    connection.executemany('INSERT INTO tv_episodes (indexer, showid, season, episode, indexerid) VALUES (10, 12, 5, ?, ?)',
                           [(1, 101), (2, 102), (3, 103)])
    # The importer writes by slot, so a different ID could inherit the existing file and watched state.
    connection.execute('ALTER TABLE tv_episodes ADD COLUMN watched INTEGER')
    slot = 'WHERE indexer = 10 AND showid = 12 AND season = 5 AND episode = 1'
    connection.execute('UPDATE tv_episodes SET location = ?, watched = 1 ' + slot, [str(library.media)])
    saved_episode = library.show.get_episode(5, 1)
    # A previously failed write may have left the in-memory object ahead of SQLite.
    saved_episode.__dict__['indexerid'] = 106 if conflict and not season_only else 101
    saved_episode.get_sql.side_effect = lambda: (
        'UPDATE tv_episodes SET indexerid = ? ' + slot, [library.show.indexer_api[12][5][1]['id']])

    def refresh(nodes):
        series = {'id': 'tt0000012', 'titleType': {'id': 'tvSeries', 'canHaveEpisodes': True}}
        listing = {'conn': {'total': len(nodes), 'edges': [{'node': node} for node in nodes]}}
        requests_mock.post('https://api.graphql.imdb.com/', [
            {'json': {'data': {'title': series}}},
            {'json': {'data': {'title': dict(series, episodes=listing)}}},
        ])
        client = Imdb(session=Session())
        client._set_show_data(12, 'seriesname', 'Example')
        client._get_episodes(12, detailed=False, aired_season=[5] if season_only else None)
        library.show.indexer_api[12] = client[12]
        return update(library, season_only)

    upcoming = {'id': 'tt0000104', 'series': {'episodeNumber': None}}
    nodes = [
        {'id': 'tt0000101', 'series': {'episodeNumber': None}},
        {'id': 'tt0000102', 'series': {'episodeNumber': {'seasonNumber': 5, 'episodeNumber': None}}},
        upcoming,
    ]
    if not season_only:
        nodes.append({'id': 'tt0000105', 'series': {'episodeNumber': {'seasonNumber': 5, 'episodeNumber': 5}}})
    if conflict:
        nodes.append({'id': 'tt0000106', 'series': {'episodeNumber': {'seasonNumber': 5, 'episodeNumber': 1}}})
    item = refresh(nodes)

    row = connection.execute('SELECT indexerid, location, watched FROM tv_episodes ' + slot).fetchone()
    assert tuple(row) == (101, str(library.media), 1)
    saved_episode.load_from_indexer.assert_not_called()
    saved_episode.get_sql.assert_not_called()
    imported = item.update_cache.finish_update.call_args.args[1]
    assert 1 not in imported.get(5, {})
    if season_only:
        assert not imported.get(5)
    saved = connection.execute('SELECT season, episode, indexerid FROM tv_episodes WHERE indexer = 10 ORDER BY episode')
    assert [tuple(row) for row in saved] == [(5, 1, 101), (5, 2, 102)]
    assert (1, 12, 5, 1) in saved_rows(library)
    if not season_only:
        library.show.get_episode(5, 5).load_from_indexer.assert_called_once()
    assert len(imdb_warnings.records) == 1
    assert 'tt0000012' in imdb_warnings.text
    assert 'tt0000101' in imdb_warnings.text and 'tt0000102' in imdb_warnings.text
    assert 'tt0000104' not in imdb_warnings.text

    if conflict and not season_only:
        # The full update schedules a directory rescan. It must reload the stored ID.
        parser = Mock()
        parser.return_value.parse.return_value = SimpleNamespace(season_number=5, episode_numbers=[1])
        monkeypatch.setattr('medusa.tv.series.NameParser', parser)
        monkeypatch.setattr('medusa.tv.series.helpers.is_media_file', Mock(return_value=True))
        library.show.is_anime = False
        scanned = Series.make_ep_from_file(library.show, str(library.media))
        assert scanned is not saved_episode and scanned.indexerid == 101
        assert connection.execute('SELECT indexerid FROM tv_episodes ' + slot).fetchone()[0] == 101
        scanned.get_sql.reset_mock()
        saved_episode = scanned

    # On retry, the first episode has its number back and the second is genuinely gone.
    imdb_warnings.clear()
    refresh([{'id': 'tt0000101', 'series': {'episodeNumber': {'seasonNumber': 5, 'episodeNumber': 1}}}, upcoming])
    assert (INDEXER_IMDB, 12, 5, 1) in saved_rows(library)
    assert (INDEXER_IMDB, 12, 5, 2) not in saved_rows(library)
    saved_episode.load_from_indexer.assert_called_once()
    saved_episode.get_sql.assert_called_once()
    assert not imdb_warnings.records


@pytest.mark.parametrize('season_only', [False, True])
def test_imdb_failed_saved_episode_comparison_aborts_import(library, season_only):
    """A failed comparison must not look like an empty library."""
    library.show.indexer = INDEXER_IMDB
    database = db.DBConnection()
    original = database.select.side_effect
    database.select.side_effect = sqlite3.OperationalError('Interrupted comparison')
    item = update(library, season_only)
    library.show.load_episodes_from_indexer.assert_not_called()
    item.update_cache.finish_update.assert_not_called()
    database.select.side_effect = original
    update(library, season_only)
    library.show.load_episodes_from_indexer.assert_called_once()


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
