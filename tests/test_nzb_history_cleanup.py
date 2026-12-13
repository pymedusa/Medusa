"""Post-processing success is required before NZB history cleanup."""
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa.clients.nzb import sab
from medusa.clients.nzb.tracking import task_prefix
from medusa.process_tv import PostProcessQueueItem
from medusa.schedulers.download_handler import DownloadHandler

import pytest


@pytest.fixture
def history(monkeypatch):
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE history (info_hash TEXT, resource TEXT, provider_type TEXT, '
                       'client_status INTEGER, part_of_batch INTEGER)')
    database = SimpleNamespace(action=connection.execute,
                               select=lambda sql, params: connection.execute(sql, params).fetchall())
    monkeypatch.setattr('medusa.schedulers.download_handler.db.DBConnection', lambda: database)
    monkeypatch.setattr(app, 'NZB_REMOVE_FROM_HISTORY', True)
    task = task_prefix('sabnzbd') + 'SABnzbd_nzo_123'
    connection.execute('INSERT INTO history VALUES (?, ?, ?, ?, ?)', (task, 'episode', 'nzb', 128, 0))
    yield connection, task
    connection.close()


@pytest.mark.parametrize('outcome', ['success', 'failure', 'skipped', 'postponed'])
def test_only_successful_postprocessing_removes_history(history, monkeypatch, outcome):
    connection, task = history
    item = PostProcessQueueItem(info_hash=task, client_type='nzb')
    result = SimpleNamespace(skipped=outcome == 'skipped', postpone_any=outcome == 'postponed',
                             result=outcome == 'success', succeeded=outcome == 'success',
                             failed=outcome == 'failure')
    item.update_history_processed(result)
    remove = Mock(return_value=True)
    monkeypatch.setattr(sab, 'remove_history', remove)
    worker = DownloadHandler()
    worker._remove_nzb_history(sab)
    status = connection.execute('SELECT client_status FROM history').fetchone()[0]
    assert status == {'success': 1408, 'failure': 272, 'skipped': 128, 'postponed': 128}[outcome]
    assert remove.call_count == (1 if outcome == 'success' else 0)
    worker._remove_nzb_history(sab)
    assert remove.call_count == (1 if outcome == 'success' else 0)


def test_disabled_failure_retry_and_changed_server(history, monkeypatch):
    connection, task = history
    connection.execute('UPDATE history SET client_status = 384')
    remove = Mock(side_effect=[False, True])
    monkeypatch.setattr(sab, 'remove_history', remove)
    worker = DownloadHandler()
    monkeypatch.setattr(app, 'NZB_REMOVE_FROM_HISTORY', False)
    worker._remove_nzb_history(sab)
    remove.assert_not_called()
    monkeypatch.setattr(app, 'NZB_REMOVE_FROM_HISTORY', True)
    original = app.SAB_HOST
    monkeypatch.setattr(app, 'SAB_HOST', 'https://other.example/')
    worker._remove_nzb_history(sab)
    remove.assert_not_called()
    monkeypatch.setattr(app, 'SAB_HOST', original)
    worker._remove_nzb_history(sab)
    assert connection.execute('SELECT client_status FROM history').fetchone()[0] == 384
    worker._remove_nzb_history(sab)
    assert connection.execute('SELECT client_status FROM history').fetchone()[0] == 1408
