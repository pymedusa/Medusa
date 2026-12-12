# coding=utf-8
"""Regression tests for Synology indexing after episode renames."""

import os
from types import SimpleNamespace

from medusa import app

from mock.mock import Mock

import pytest


@pytest.fixture
def rename_case(tmp_path, monkeypatch, create_tvshow, create_tvepisode):
    """Run the rename against real episode files, without SQLite or a Synology NAS."""
    source = tmp_path / 'old.mkv'
    source.write_bytes(b'episode content')
    show = create_tvshow(indexerid=123)
    show.location = str(tmp_path)
    episode = create_tvepisode(show, 1, 1, filepath=str(source))
    episode.proper_path = lambda: 'renamed'
    connection = Mock()
    connection.select.return_value = []
    connection.mass_action.return_value = []
    monkeypatch.setattr('medusa.tv.episode.db.DBConnection', lambda: connection)
    monkeypatch.setattr(app, 'USE_SYNOINDEX', True)
    monkeypatch.setattr(app, 'SYS_ENCODING', 'utf-8')
    popen = Mock()
    popen.return_value.communicate.return_value = (b'', None)
    monkeypatch.setattr('medusa.notifiers.synoindex.subprocess.Popen', popen)
    return SimpleNamespace(episode=episode, source=source, library=tmp_path, popen=popen)


@pytest.mark.parametrize('enabled', [False, True])
@pytest.mark.parametrize('multi_episode', [False, True])
@pytest.mark.parametrize('destination', ['renamed', os.path.join('Season 01', 'renamed')])
def test_successful_rename_updates_index(rename_case, monkeypatch, create_tvepisode, enabled, multi_episode, destination):
    """Notify once per moved video with the exact old and new paths, including its extension."""
    case = rename_case
    monkeypatch.setattr(app, 'USE_SYNOINDEX', enabled)
    case.episode.proper_path = lambda: destination
    if multi_episode:
        case.episode.related_episodes = [create_tvepisode(case.episode.series, 1, 2, filepath=str(case.source))]
    target = case.library / (destination + '.mkv')

    def run_indexer(command, **kwargs):
        if command[1] == '-N':
            assert not case.source.exists()
            assert target.read_bytes() == b'episode content'
        return case.popen.return_value

    case.popen.side_effect = run_indexer

    case.episode.rename()

    assert target.read_bytes() == b'episode content'
    assert not case.source.exists()
    assert case.episode.location == str(target)
    for related in case.episode.related_episodes:
        assert related.location == str(target)
    if enabled:
        commands = []
        if target.parent != case.library and os.name not in ('nt', 'ce'):
            commands.append(['/usr/syno/bin/synoindex', '-A', str(target.parent)])
        commands.append(['/usr/syno/bin/synoindex', '-N', str(target), str(case.source)])
        assert [args[0] for args, kwargs in case.popen.call_args_list] == commands
    else:
        case.popen.assert_not_called()


def test_failed_rename_does_not_update_index(rename_case, monkeypatch):
    """A failed filesystem move must not tell Synology that the old path has moved."""
    monkeypatch.setattr('medusa.helpers.shutil.move', Mock(side_effect=PermissionError('Access denied')))

    rename_case.episode.rename()

    assert rename_case.source.read_bytes() == b'episode content'
    assert rename_case.episode.location == str(rename_case.source)
    rename_case.popen.assert_not_called()


@pytest.mark.parametrize('destination', ['old', os.path.join('.', 'old')])
def test_unchanged_name_does_not_update_index(rename_case, monkeypatch, destination):
    """Equivalent paths should skip the filesystem move and notification."""
    rename_case.episode.proper_path = lambda: destination
    rename_file = Mock()
    monkeypatch.setattr('medusa.helpers.rename_ep_file', rename_file)

    rename_case.episode.rename()

    assert rename_case.source.read_bytes() == b'episode content'
    rename_file.assert_not_called()
    rename_case.popen.assert_not_called()


def test_missing_file_does_not_update_index(rename_case):
    """A missing source never reaches the notifier."""
    rename_case.source.unlink()
    rename_case.episode.rename()
    rename_case.popen.assert_not_called()


def test_sidecar_rename_does_not_duplicate_video_notification(rename_case):
    """Associated metadata is renamed without sending additional video move commands."""
    sidecar = rename_case.source.with_suffix('.nfo')
    sidecar.write_bytes(b'metadata')

    rename_case.episode.rename()

    assert (rename_case.library / 'renamed.nfo').read_bytes() == b'metadata'
    assert not sidecar.exists()
    rename_case.popen.assert_called_once()


def test_unavailable_indexer_does_not_undo_rename(rename_case):
    """An unavailable synoindex executable uses the notifier's existing error handling."""
    rename_case.popen.side_effect = OSError('synoindex unavailable')

    rename_case.episode.rename()

    target = rename_case.library / 'renamed.mkv'
    assert target.read_bytes() == b'episode content'
    assert rename_case.episode.location == str(target)
    rename_case.popen.assert_called_once()
