"""History batching preserves persisted values and WebSocket events without rereads."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import common, history, providers
from medusa.tv.series import Series
from medusa.ws import Message as LiveMessage

import pytest


@pytest.fixture
def history_writer(monkeypatch):
    """Provide history writer."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute("""CREATE TABLE history (action INTEGER, date NUMERIC, indexer_id INTEGER,
        showid INTEGER, season INTEGER, episode INTEGER, quality INTEGER, resource TEXT,
        provider TEXT, version INTEGER, proper_tags TEXT, manually_searched INTEGER,
        info_hash TEXT, size INTEGER, provider_type TEXT, client_status INTEGER, part_of_batch INTEGER)""")
    batches = []

    def write(statements):
        """Provide write."""
        batches.append(statements)
        with connection:
            for sql, values in statements:
                connection.execute(sql, values)

    monkeypatch.setattr(history.db, 'DBConnection', lambda: SimpleNamespace(mass_action=write))
    monkeypatch.setattr(Series, 'find_by_identifier', lambda *args: SimpleNamespace(title='Fixture'))
    monkeypatch.setattr(providers, 'get_provider_class', lambda _: None)
    message = Mock()
    message.lazy.side_effect = lambda event, factory: message(event, factory())
    monkeypatch.setattr(history.ws, 'Message', message)
    yield connection, batches, message
    connection.close()


def episode(number=1):
    """Provide episode."""
    return SimpleNamespace(series=SimpleNamespace(indexer=3, series_id=42), season=1, episode=number,
                           quality=common.Quality.HDTV, version=1, file_size=123, status=common.DOWNLOADED)


def test_season_snatch_batches_commits_but_preserves_each_episode_event(history_writer):
    """Verify season snatch batches commits but preserves each episode event."""
    connection, batches, message = history_writer
    result = SimpleNamespace(episodes=[episode(number) for number in range(1, 206)],
                             quality=common.Quality.FULLHDTV, name='Fixture.Season.One', version=2,
                             proper_tags=['repack'], manually_searched=True, size=999,
                             provider=SimpleNamespace(name='Fixture Provider', provider_type='torrent'),
                             result_type='torrent', hash='ABCDEF')
    history.log_snatch(result)
    assert [len(batch) for batch in batches] == [100, 100, 5]
    rows = [dict(row) for row in connection.execute('SELECT * FROM history ORDER BY episode')]
    assert len(rows) == 205
    assert {row['info_hash'] for row in rows} == {'abcdef'}
    assert all(row['part_of_batch'] == 1 and row['manually_searched'] == 1 for row in rows)
    assert len(message.call_args_list) == 205
    for row, call in zip(rows, message.call_args_list):
        assert call.args == ('historyUpdate', history.create_history_item(row))


@pytest.mark.parametrize('release_group', ['group', None])
def test_single_download_publishes_exactly_the_persisted_event(history_writer, release_group):
    """Verify single download publishes exactly the persisted event."""
    connection, batches, message = history_writer
    history.log_download(episode(), '/fixture/episode.mkv', release_group=release_group)
    row = dict(connection.execute('SELECT * FROM history').fetchone())
    assert len(batches) == 1
    assert isinstance(row['date'], int)
    assert row['resource'] == '/fixture/episode.mkv'
    assert row['provider'] == (release_group or '-1')
    message.assert_called_once_with('historyUpdate', history.create_history_item(row))


def test_unobserved_history_commits_without_hydrating_notifications(history_writer, monkeypatch):
    """No UI listeners means no show lookups or history event transformation."""
    from medusa.ws import handler

    connection, batches, _ = history_writer
    monkeypatch.setattr(handler, 'clients', [])
    monkeypatch.setattr(history.ws, 'Message', LiveMessage)
    payload = Mock(side_effect=AssertionError('Notification payload is unnecessary'))
    monkeypatch.setattr(history, 'create_history_item', payload)
    history.log_download(episode(), '/fixture/episode.mkv', release_group='group')
    assert len(batches) == 1
    assert connection.execute('SELECT COUNT(*) FROM history').fetchone()[0] == 1
    payload.assert_not_called()
