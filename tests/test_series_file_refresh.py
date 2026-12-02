"""Full-refresh reconciliation avoids loading intact episodes and protects failed reads."""

import errno
import os
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa.common import DOWNLOADED, SKIPPED
from medusa.tv import series as series_module

import pytest


@pytest.fixture
def refresh(create_tvshow, tmp_path, monkeypatch):
    show = create_tvshow(indexer=3, indexerid=83)
    show._location = str(tmp_path)
    episodes = {}
    rows = []
    database = Mock()
    database.mass_action.return_value = [True]
    database.select.return_value = rows
    monkeypatch.setattr(series_module.db, 'DBConnection', Mock(return_value=database))
    monkeypatch.setattr(show, 'load_episodes_from_dir', Mock())
    lookup = Mock(side_effect=lambda season, number: episodes.get((season, number)))
    original_get_episode = show.get_episode
    monkeypatch.setattr(show, 'get_episode', lookup)
    cleanup = Mock()
    monkeypatch.setattr(series_module.helpers, 'delete_empty_folders', cleanup)
    invalidate = Mock()
    monkeypatch.setattr(series_module, 'invalidate_local_file_inventory', invalidate)
    associated = Mock()
    associated.return_value.list_associated_files.return_value = []
    monkeypatch.setattr(series_module.post_processor, 'PostProcessor', associated)
    monkeypatch.setattr(app, 'CREATE_MISSING_SHOW_DIRS', False)
    monkeypatch.setattr(app, 'SKIP_REMOVED_FILES', False)
    monkeypatch.setattr(app, 'EP_DEFAULT_DELETED_STATUS', SKIPPED)

    def record(number, path):
        episode = original_get_episode(1, number, initialize=False)
        episode.location = str(path)
        episode.status = DOWNLOADED
        episode.hasnfo = True
        episode.hastbn = True
        episode.release_name = 'Saved.Release'
        episode.subtitles = ['en']
        episode.reset_dirty()
        episodes[(1, number)] = episode
        rows.append(dict(season=1, episode=number, location=str(path)))
        return episode

    return SimpleNamespace(show=show, record=record, root=tmp_path, database=database,
                           lookup=lookup, cleanup=cleanup, invalidate=invalidate, associated=associated)


def test_present_files_do_not_hydrate_episodes_or_write_records(refresh):
    for number in range(50):
        media = refresh.root / f'Show.S01E{number:02}.mkv'
        media.write_bytes(b'media')
        refresh.record(number, media)

    refresh.show.refresh_dir()

    refresh.show.load_episodes_from_dir.assert_called_once_with()
    refresh.lookup.assert_not_called()
    refresh.database.mass_action.assert_not_called()
    refresh.associated.assert_not_called()
    refresh.cleanup.assert_called_once_with(str(refresh.root))
    refresh.invalidate.assert_called_once_with(refresh.show)


def test_file_disappearing_during_loading_is_reconciled(refresh):
    media = refresh.root / 'Show.S01E01.mkv'
    media.write_bytes(b'media')
    episode = refresh.record(1, media)
    refresh.show.load_episodes_from_dir.side_effect = media.unlink

    refresh.show.refresh_dir()

    refresh.lookup.assert_called_once_with(1, 1)
    assert episode.location == ''
    assert episode.file_size == 0
    assert episode.status == SKIPPED
    assert not episode.hasnfo and not episode.hastbn
    assert episode.subtitles == ''
    assert episode.release_name == ''
    refresh.database.mass_action.assert_called_once()
    refresh.associated.assert_called_once_with(str(media))


def test_skip_removed_files_avoids_reconciliation_reads(refresh, monkeypatch):
    media = refresh.root / 'Show.S01E01.mkv'
    media.write_bytes(b'media')
    episode = refresh.record(1, media)
    media.unlink()
    monkeypatch.setattr(app, 'SKIP_REMOVED_FILES', True)
    original_stat = os.stat

    def stat_path(path, *args, **kwargs):
        assert str(path) != str(media), 'Skipped removal check touched the episode file'
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(series_module.os, 'stat', stat_path)
    refresh.show.refresh_dir()
    refresh.lookup.assert_not_called()
    refresh.database.mass_action.assert_not_called()
    assert episode.location == str(media)
    assert not episode.dirty


@pytest.mark.parametrize('error_number', [errno.EACCES, errno.EIO, errno.ESTALE, errno.ETIMEDOUT])
def test_storage_failure_keeps_episode_and_associated_files(refresh, monkeypatch, error_number):
    media = refresh.root / 'Show.S01E01.mkv'
    media.write_bytes(b'media')
    episode = refresh.record(1, media)
    original_stat = os.stat

    def stat_path(path, *args, **kwargs):
        if str(path) == str(media):
            raise OSError(error_number, 'storage unavailable')
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(series_module.os, 'stat', stat_path)
    refresh.show.refresh_dir()
    refresh.lookup.assert_not_called()
    refresh.database.mass_action.assert_not_called()
    refresh.associated.assert_not_called()
    assert episode.location == str(media)
    assert episode.file_size == 5
    assert episode.status == DOWNLOADED
    assert episode.hasnfo and episode.hastbn
    assert not episode.dirty


def test_failed_directory_scan_stops_before_reconciling_or_cleanup(refresh):
    refresh.show.load_episodes_from_dir.side_effect = OSError(errno.EIO, 'storage unavailable')
    with pytest.raises(OSError):
        refresh.show.refresh_dir()
    refresh.database.select.assert_not_called()
    refresh.lookup.assert_not_called()
    refresh.cleanup.assert_not_called()
    refresh.invalidate.assert_not_called()


def test_episode_deleted_during_refresh_is_skipped(refresh):
    refresh.database.select.return_value.append(dict(season=1, episode=1, location=str(refresh.root / 'missing.mkv')))
    refresh.show.refresh_dir()
    refresh.lookup.assert_called_once_with(1, 1)
    refresh.database.mass_action.assert_not_called()


def test_directory_replacing_a_media_file_is_reconciled(refresh):
    media = refresh.root / 'Show.S01E01.mkv'
    media.touch()
    episode = refresh.record(1, media)
    media.unlink()
    media.mkdir()
    refresh.show.refresh_dir()
    assert episode.location == ''
    refresh.database.mass_action.assert_called_once()


def test_present_file_symlink_keeps_episode(refresh):
    target = refresh.root / 'target.mkv'
    target.write_bytes(b'media')
    media = refresh.root / 'Show.S01E01.mkv'
    media.symlink_to(target)
    episode = refresh.record(1, media)
    refresh.show.refresh_dir()
    refresh.lookup.assert_not_called()
    assert episode.location == str(media)
    assert not episode.dirty
