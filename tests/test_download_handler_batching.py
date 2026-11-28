"""Download passes use isolated history and fake clients; no actual downloads/jobs."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa.schedulers import download_handler as module

import pytest


class HistoryDatabase:
    """Isolated SQLite fixture with query and transaction tracking."""

    def __init__(self):
        """Create an isolated database fixture."""
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("""CREATE TABLE history (info_hash TEXT, resource TEXT, client_status INTEGER,
            provider_type TEXT, provider TEXT, part_of_batch INTEGER,
            indexer_id INTEGER, showid INTEGER, season INTEGER, episode INTEGER)""")
        self.reads = []
        self.batches = []

    def add(self, info_hash, status=0, resource='release', episode=1):
        """Provide add."""
        self.connection.execute("INSERT INTO history VALUES(?,?,?,'torrent','fixture',1,3,42,1,?)",
                                (info_hash, resource, status, episode))
        self.connection.commit()

    def select(self, sql, args=()):
        """Read rows and record the query."""
        self.reads.append((sql, args))
        return [dict(row) for row in self.connection.execute(sql, args)]

    def mass_action(self, statements):
        """Commit statements in one recorded transaction."""
        self.batches.append(statements)
        with self.connection:
            return [self.connection.execute(sql, args) for sql, args in statements]


@pytest.fixture
def handler(monkeypatch):
    """Provide handler."""
    database = HistoryDatabase()
    monkeypatch.setattr(module.db, 'DBConnection', lambda: database)
    monkeypatch.setattr(module.app, 'TORRENT_SEED_ACTION', '')
    instance = module.DownloadHandler()
    instance._postprocess = Mock()
    yield instance, database
    database.connection.close()


def client_status(name):
    """Provide client status."""
    result = module.ClientStatus(status_string=name)
    result.destination = '/fixture/download'
    return result


def fake_client(responses):
    """Provide fake client."""
    client = Mock(spec=module.GenericClient)
    client.name = 'Fixture'
    client.get_status = Mock(side_effect=lambda key: responses[key])
    client.remove_torrent = Mock()
    return client


def test_one_history_snapshot_and_one_client_request_per_download(handler):
    """Verify one history snapshot and one client request per download."""
    instance, database = handler
    for number in range(1, 4):
        database.add('batch', episode=number)
    database.add('batch', resource='alias', episode=4)
    database.add('other')
    database.add('gone')
    database.add('removed', status=1024)
    database.add('finished', status=384)
    client = fake_client({'batch': client_status('Completed'), 'other': client_status('Downloading'),
                          'gone': None, 'finished': client_status('Completed')})
    instance._run_client(client, 'torrent')
    assert len(database.reads) == 1
    assert sorted(call.args[0] for call in client.get_status.call_args_list) == ['batch', 'finished', 'gone', 'other']
    instance._postprocess.assert_called_once()
    assert instance._postprocess.call_args.args[1] == 'batch'
    rows = database.select('SELECT info_hash, client_status FROM history')
    assert {r['client_status'] for r in rows if r['info_hash'] == 'batch'} == {128}
    assert {r['client_status'] for r in rows if r['info_hash'] == 'finished'} == {384}
    assert {r['client_status'] for r in rows if r['info_hash'] == 'gone'} == {1024}
    assert len(database.batches) == 2  # Completion batch before queueing; removed batch afterwards.
    assert instance._history_rows is None and instance._client_statuses is None


def test_batches_are_bounded_and_concurrent_postprocessing_status_is_not_overwritten(handler):
    """Verify batches are bounded and concurrent postprocessing status is not overwritten."""
    instance, database = handler
    for number in range(205):
        database.add('batch', episode=number)
    status = client_status('Downloading')
    client = fake_client({'batch': status})

    def concurrently_processed(_):
        """Provide concurrently processed."""
        database.connection.execute('UPDATE history SET client_status=384 WHERE rowid=1')
        database.connection.commit()
        return status

    client.get_status.side_effect = concurrently_processed
    instance._run_client(client, 'torrent')
    assert [len(batch) for batch in database.batches] == [100, 100, 5]
    assert database.connection.execute('SELECT client_status FROM history WHERE rowid=1').fetchone()[0] == 384
    assert database.connection.execute('SELECT COUNT(*) FROM history WHERE client_status=2').fetchone()[0] == 204
    client.get_status.assert_called_once_with('batch')


def test_missing_client_and_connection_errors_are_distinct_and_cached(handler):
    """Verify missing client and connection errors are distinct and cached."""
    instance, database = handler
    database.add('error')
    client = fake_client({})
    client.get_status.side_effect = module.DownloadClientConnectionException('offline')
    instance._run_client(client, 'torrent')
    client.get_status.assert_called_once_with('error')
    assert database.batches == []
    instance._postprocess.assert_not_called()


def test_seed_action_invalidates_status_cache_before_cleanup(handler, monkeypatch):
    """Verify seed action invalidates status cache before cleanup."""
    from medusa import providers
    instance, database = handler
    database.add('seeded', status=384)
    monkeypatch.setattr(module.app, 'TORRENT_SEED_ACTION', 'remove')
    monkeypatch.setattr(providers, 'get_provider_class', lambda _: SimpleNamespace(ratio=1))
    status = client_status('Completed')
    status.ratio = 2
    client = fake_client({})
    client.get_status.side_effect = [status, None]
    instance._run_client(client, 'torrent')
    client.remove_torrent.assert_called_once_with('seeded')
    assert client.get_status.call_count == 2
    assert database.connection.execute('SELECT client_status FROM history').fetchone()[0] == 1536


def test_postprocess_episode_lookup_deduplicates_history_rows(handler, monkeypatch):
    """Verify postprocess episode lookup deduplicates history rows."""
    instance, database = handler
    for episode in [1, 1, 2]:
        database.add('batch', episode=episode)
    show = SimpleNamespace(get_episode=lambda season, episode: (season, episode))
    monkeypatch.setattr(module.Show, 'find_by_id', lambda *args: show)
    create_item = Mock(return_value=object())
    monkeypatch.setattr(module, 'PostProcessQueueItem', create_item)
    queue = Mock()
    monkeypatch.setattr(module.app, 'post_processor_queue_scheduler', SimpleNamespace(action=queue))
    module.DownloadHandler._postprocess(instance, '/fixture', 'batch', 'release')
    assert create_item.call_args.kwargs['episodes'] == [(1, 1), (1, 2)]
    queue.add_item.assert_called_once()


def test_concurrent_completion_refreshes_snapshot_before_queueing(handler):
    """Verify concurrent completion refreshes snapshot before queueing."""
    instance, database = handler
    database.add('completed')
    client = fake_client({})

    def finish_in_other_worker(_):
        """Provide finish in other worker."""
        database.connection.execute('UPDATE history SET client_status=384')
        database.connection.commit()
        return client_status('Completed')

    client.get_status.side_effect = finish_in_other_worker
    instance._run_client(client, 'torrent')
    instance._postprocess.assert_not_called()
    assert len(database.reads) == 2  # Snapshot + conflict-only refresh, not four full scans.
    assert database.connection.execute('SELECT client_status FROM history').fetchone()[0] == 384
