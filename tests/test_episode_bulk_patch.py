"""Bulk edits hydrate bounded records and atomically persist each bounded chunk."""
import gc
import json
import sqlite3
import weakref
from datetime import date

from medusa.common import SKIPPED, WANTED
from medusa.server.api.v2.episodes import EpisodeHandler
from medusa.tv.episode import Episode

import pytest

from types import SimpleNamespace

from tests import test_episode_write_batching as writers


_episode_writer = writers.episode_writer
metadata = writers.metadata


@pytest.fixture
def patch_writer(_episode_writer, monkeypatch):
    """Use an isolated database and the numbering fixture without indexer jobs."""
    monkeypatch.setattr('medusa.server.api.v2.episode_patching.SceneNumberingContext', lambda _: _episode_writer[3])
    return _episode_writer


def patch(show, body):
    """Exercise the real controller and native multi-status response."""
    controller = object.__new__(EpisodeHandler)
    controller.set_header = lambda *args: None
    status = []
    controller.set_status = status.append
    body = controller._patch_multi(show, body)
    return SimpleNamespace(status_code=status[-1], body=body)


def test_bulk_edit_batches_reads_and_transactions_and_releases_objects(patch_writer, monkeypatch):
    """205 cold edits use three reads/commits and do not retain clean episodes."""
    show, database, events, _ = patch_writer
    show.load_episodes_from_indexer(tvapi=metadata(205))
    database.reads.clear()
    database.batches.clear()
    events.clear()
    references = []
    original = Episode.__init__

    def track(self, *args, **kwargs):
        """Observe real hydration without replacing persistence behavior."""
        original(self, *args, **kwargs)
        references.append(weakref.ref(self))

    monkeypatch.setattr(Episode, '__init__', track)
    body = {'s01e{:02d}'.format(number): {'status': WANTED, 'watched': True} for number in range(1, 206)}
    response = patch(show, body)
    assert response.status_code == 207
    assert all(item['status'] == 200 for item in json.loads(response.body).values())
    assert [len(batch) for batch in database.batches] == [200, 200, 10]
    assert len(database.reads) == 3
    assert len(references) == 205
    assert database.upserts == 0 and len(events) == 205
    assert database.connection.execute('SELECT COUNT(*) FROM tv_episodes WHERE status=? AND watched=1', [WANTED]).fetchone()[0] == 205
    gc.collect()
    assert all(reference() is None for reference in references)


def test_bulk_edit_preserves_aliases_errors_ignored_fields_and_indexer_scope(patch_writer):
    """Mixed identifiers retain per-item outcomes without changing other indexers."""
    show, database, events, _ = patch_writer
    show.load_episodes_from_indexer(tvapi=metadata(3))
    show.anime = True
    database.connection.execute('UPDATE tv_episodes SET absolute_number=episode, airdate=?', [date(2020, 1, 1).toordinal()])
    database.connection.execute('UPDATE tv_episodes SET airdate=? WHERE episode=3', [date(2020, 1, 2).toordinal()])
    database.connection.execute('INSERT INTO tv_episodes(indexer,showid,season,episode,status) VALUES(1,83,1,1,?)', [SKIPPED])
    database.connection.commit()
    response = patch(show, {
        's01e01': {'watched': True, 'title': 'Must be ignored'},
        'e02': {'status': WANTED},
        '2020-01-02': {'watched': True},
        '2020-01-01': {'watched': True},  # Ambiguous dates remain unresolved.
        's99e99': {'status': WANTED},
        'invalid': {'status': WANTED},
    })
    statuses = json.loads(response.body)
    assert statuses == {slug: {'status': status} for slug, status in [
        ('s01e01', 200), ('e02', 200), ('2020-01-02', 200),
        ('2020-01-01', 404), ('s99e99', 404), ('invalid', 400)]}
    rows = database.connection.execute('SELECT episode,name,status,watched FROM tv_episodes WHERE indexer=3 ORDER BY episode').fetchall()
    assert rows[0]['name'] == 'Episode 1' and rows[0]['watched'] == 1
    assert rows[1]['status'] == WANTED and rows[2]['watched'] == 1
    assert database.connection.execute('SELECT status FROM tv_episodes WHERE indexer=1').fetchone()[0] == SKIPPED


def test_bulk_edit_preserves_active_dirty_objects_and_alias_order(patch_writer):
    """Multiple slugs share the active worker object and the last supplied value wins."""
    show, database, events, _ = patch_writer
    show.load_episodes_from_indexer(tvapi=metadata(1))
    database.connection.execute('UPDATE tv_episodes SET absolute_number=1')
    database.connection.commit()
    show.anime = True
    episode = show.get_all_episodes()[0]
    episode.name = 'Pending worker title'
    response = patch(show, {'s01e01': {'status': WANTED}, 'e01': {'status': SKIPPED, 'watched': True}})
    assert response.status_code == 207
    assert show.get_episode(1, 1) is episode
    assert episode.name == 'Pending worker title' and not episode.dirty
    assert episode.status == SKIPPED and episode.watched
    row = database.connection.execute('SELECT name,status,watched FROM tv_episodes').fetchone()
    assert tuple(row) == ('Pending worker title', SKIPPED, 1)


def test_failed_bulk_chunk_keeps_dirty_state_and_emits_no_false_success(patch_writer):
    """A rejected transaction rolls back all changes and leaves episodes recoverable."""
    show, database, events, _ = patch_writer
    show.load_episodes_from_indexer(tvapi=metadata(2))
    events.clear()
    database.fail = True
    with pytest.raises(sqlite3.OperationalError, match='isolated transaction failure'):
        patch(show, {'s01e01': {'status': WANTED}, 's01e02': {'status': WANTED}})
    assert not events
    assert all(episode.dirty for episode in show.episodes[1].values())
    assert database.connection.execute('SELECT COUNT(*) FROM tv_episodes WHERE status=?', [SKIPPED]).fetchone()[0] == 2
    database.fail = False
    response = patch(show, {'s01e01': {'status': WANTED}, 's01e02': {'status': WANTED}})
    assert response.status_code == 207 and len(events) == 2
