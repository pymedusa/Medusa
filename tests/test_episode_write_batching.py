"""Episode indexer imports batch real SQLite writes without invoking any provider."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db
from medusa.common import SKIPPED
from medusa.tv import series as series_module
from medusa.tv.episode import Episode

import pytest


class Database:
    """Isolated SQLite fixture with query and transaction tracking."""

    def __init__(self):
        """Create an isolated database fixture."""
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        integer_columns = ('indexerid indexer season episode showid airdate hasnfo hastbn status quality file_size '
                           'is_proper absolute_number version manually_searched watched subtitles_searchcount '
                           'scene_season scene_episode scene_absolute_number').split()
        text_columns = ('name description subtitles subtitles_lastsearch location release_name release_group').split()
        columns = ['episode_id INTEGER PRIMARY KEY']
        columns += [column + ' INTEGER DEFAULT 0' for column in integer_columns]
        columns += [column + " TEXT DEFAULT ''" for column in text_columns]
        self.connection.execute('CREATE TABLE tv_episodes ({})'.format(','.join(columns)))
        self.reads = []
        self.batches = []
        self.fail = False
        self.upserts = 0

    def select(self, sql, args=()):
        """Read rows and record the query."""
        self.reads.append((sql, args))
        return [dict(row) for row in self.connection.execute(sql, args)]

    def mass_action(self, statements):
        """Commit statements in one recorded transaction."""
        self.batches.append(statements)
        with self.connection:
            for sql, args in statements:
                self.connection.execute(sql, args)
                if self.fail:
                    raise sqlite3.OperationalError('isolated transaction failure')

    def upsert(self, table, values, keys):
        """Persist a standalone episode using the original save contract."""
        self.upserts += 1
        with self.connection:
            cursor = self.connection.execute(
                'UPDATE {} SET {} WHERE {}'.format(table, ','.join(key + '=?' for key in values),
                                                   ' AND '.join(key + '=?' for key in keys)),
                list(values.values()) + list(keys.values()))
            if not cursor.rowcount:
                values = {**values, **keys}
                self.connection.execute('INSERT INTO {} ({}) VALUES ({})'.format(
                    table, ','.join(values), ','.join('?' for _ in values)), list(values.values()))


@pytest.fixture
def episode_writer(monkeypatch, create_tvshow):
    """Provide episode writer."""
    database = Database()
    monkeypatch.setattr(db, 'DBConnection', lambda: database)
    show = create_tvshow(indexer=3, indexerid=83, name='Fixture')
    show.default_ep_status = SKIPPED
    monkeypatch.setattr(show, 'save_to_db', Mock())
    numbering = SimpleNamespace(absolute=lambda number: number, relative=lambda *args: (None, None))
    monkeypatch.setattr(series_module, 'SceneNumberingContext', lambda _: numbering)
    monkeypatch.setattr(Episode, 'to_json', lambda episode: {'episode': episode.episode, 'title': episode.name})
    events = []

    def publish(name, event):
        # Data is visible before the WebSocket update and dirty flags are cleared.
        """Provide publish."""
        row = database.connection.execute('SELECT name FROM tv_episodes WHERE episode=?', [event['episode']]).fetchone()
        assert row['name'] == event['title']
        if database.upserts == 0:
            assert not show.episodes[1][event['episode']].dirty
        events.append((name, event))
        return SimpleNamespace(push=lambda: None)

    monkeypatch.setattr('medusa.tv.episode.ws.Message', publish)
    monkeypatch.setattr('medusa.tv.episode.ws.has_clients', lambda: True)
    yield show, database, events, numbering
    database.connection.close()


def metadata(count):
    """Provide indexer records without calling a metadata service."""
    episodes = {
        number: SimpleNamespace(id=number + 500, episodename='Episode {}'.format(number),
                                overview='Description', firstaired='2020-01-01', absolute_number=None)
        for number in range(1, count + 1)
    }
    return {83: {1: episodes}}


def test_import_batches_new_episodes_and_unchanged_refresh_writes_nothing(episode_writer):
    """Verify import batches new episodes and unchanged refresh writes nothing."""
    show, database, events, _ = episode_writer
    indexed = metadata(205)
    scanned = show.load_episodes_from_indexer(tvapi=indexed)
    assert len(scanned[1]) == 205
    assert [len(batch) for batch in database.batches] == [200, 200, 10]
    assert database.upserts == 0  # No hidden constructor/individual episode saves.
    assert len(database.reads) == 1  # Initial hydration; guarded inserts need no separate existence reads.
    assert len(events) == 205
    assert database.connection.execute('SELECT COUNT(*) FROM tv_episodes WHERE status=?', [SKIPPED]).fetchone()[0] == 205
    database.batches.clear()
    events.clear()
    show.load_episodes_from_indexer(tvapi=indexed)
    assert database.batches == [] and events == []


def test_failed_batch_rolls_back_keeps_dirty_and_emits_no_events_then_retries(episode_writer):
    """Verify failed batch rolls back keeps dirty and emits no events then retries."""
    show, database, events, _ = episode_writer
    database.fail = True
    with pytest.raises(sqlite3.OperationalError, match='isolated transaction failure'):
        show.load_episodes_from_indexer(tvapi=metadata(2))
    assert database.connection.execute('SELECT COUNT(*) FROM tv_episodes').fetchone()[0] == 0
    assert all(episode.dirty for episode in show.episodes[1].values())
    assert events == []
    show.save_to_db.assert_not_called()
    database.fail = False
    show.load_episodes_from_indexer(tvapi=metadata(2))
    assert len(events) == 2
    assert all(not episode.dirty for episode in show.episodes[1].values())


def test_batched_updates_match_standalone_subtitle_persistence(episode_writer, monkeypatch):
    """Verify batched updates match standalone subtitle persistence."""
    show, database, events, _ = episode_writer
    indexed = metadata(2)
    show.load_episodes_from_indexer(tvapi=indexed)
    monkeypatch.setattr(app, 'SUBTITLES_MULTI', False)
    first, second = show.get_all_episodes()
    first.subtitles = second.subtitles = ['en']
    Episode.save_many([first, second])
    first.subtitles = second.subtitles = ['fr']
    first.save_to_db()
    Episode.save_many([second])
    assert [row[0] for row in database.connection.execute('SELECT subtitles FROM tv_episodes ORDER BY episode')] == ['fr', 'fr']
    assert database.upserts == 1


def test_standalone_indexer_load_keeps_immediate_save_behavior(episode_writer):
    """Verify standalone indexer load keeps immediate save behavior."""
    show, database, events, numbering = episode_writer
    show.indexer_api = metadata(1)
    episode = show.get_episode(1, 1, initialize=False)
    episode.load_from_indexer(numbering=numbering)
    assert database.upserts == 1 and len(events) == 1
    assert not episode.dirty


def test_cold_refresh_hydrates_once_and_updates_existing_records_without_constructor_saves(episode_writer):
    """Verify cold refresh hydrates once and updates existing records without constructor saves."""
    show, database, events, _ = episode_writer
    show.load_episodes_from_indexer(tvapi=metadata(2))
    show.episodes.clear()
    indexed = metadata(2)
    indexed[83][1][1].episodename = 'Changed title'
    database.reads.clear()
    database.batches.clear()
    events.clear()
    show.load_episodes_from_indexer(tvapi=indexed)
    assert database.upserts == 0
    assert len(database.reads) == 1
    assert [len(batch) for batch in database.batches] == [2]
    assert len(events) == 1 and events[0][1]['title'] == 'Changed title'
    assert database.connection.execute('SELECT COUNT(*) FROM tv_episodes').fetchone()[0] == 2


def test_batch_holds_episode_locks_and_does_not_deadlock_duplicate_objects(episode_writer, monkeypatch):
    """Verify batch holds episode locks and does not deadlock duplicate objects."""
    show, database, _, _ = episode_writer
    show.load_episodes_from_indexer(tvapi=metadata(2))
    episodes = show.get_all_episodes()
    for episode in episodes:
        episode.name += ' changed'
    write = database.mass_action

    def check_locks(statements):
        """Provide check locks."""
        assert all(episode.lock.locked() for episode in episodes)
        return write(statements)

    monkeypatch.setattr(database, 'mass_action', check_locks)
    Episode.save_many([*episodes, episodes[0]])
    assert all(not episode.lock.locked() and not episode.dirty for episode in episodes)


def test_guarded_insert_preserves_identity_when_another_writer_created_it(episode_writer, monkeypatch):
    """Verify guarded insert preserves identity when another writer created it."""
    show, database, _, _ = episode_writer
    write = database.mass_action

    def insert_before_transaction(statements):
        """Provide insert before transaction."""
        database.connection.execute("INSERT INTO tv_episodes(indexer,showid,season,episode,name) VALUES(3,83,1,1,'Other writer')")
        database.connection.commit()
        return write(statements)

    monkeypatch.setattr(database, 'mass_action', insert_before_transaction)
    show.load_episodes_from_indexer(tvapi=metadata(1))
    rows = database.connection.execute('SELECT name FROM tv_episodes').fetchall()
    assert len(rows) == 1 and rows[0]['name'] == 'Episode 1'


def test_indexer_load_does_not_hold_lock_around_file_quality_inspection(episode_writer, monkeypatch, tmp_path):
    """Verify indexer load does not hold lock around file quality inspection."""
    show, database, _, _ = episode_writer
    show.load_episodes_from_indexer(tvapi=metadata(1))
    episode = show.get_all_episodes()[0]
    path = tmp_path / 'fixture.mkv'
    path.write_bytes(b'fixture')
    episode._location = str(path)

    def update_quality(self, filepath):
        # The real method acquires this non-reentrant lock internally.
        """Provide update quality."""
        assert not self.lock.locked()
        with self.lock:
            self.name = 'Quality inspected'

    monkeypatch.setattr(Episode, 'update_status_quality', update_quality)
    show.load_episodes_from_indexer(tvapi=metadata(1))
    assert database.connection.execute('SELECT name FROM tv_episodes').fetchone()['name'] == 'Quality inspected'


def test_unobserved_episode_writes_skip_payload_hydration(episode_writer, monkeypatch):
    """Persist both standalone and batch changes without building unused events."""
    show, database, events, _ = episode_writer
    monkeypatch.setattr('medusa.tv.episode.ws.has_clients', lambda: False)
    serialization = Mock(side_effect=AssertionError('Unobserved payload was built'))
    monkeypatch.setattr(Episode, 'to_json', serialization)
    show.load_episodes_from_indexer(tvapi=metadata(2))
    episode = show.get_all_episodes()[0]
    episode.name = 'Saved without subscribers'
    episode.save_to_db()
    assert not episode.dirty
    assert database.connection.execute('SELECT name FROM tv_episodes WHERE episode=1').fetchone()['name'] == episode.name
    serialization.assert_not_called()
    assert not events
