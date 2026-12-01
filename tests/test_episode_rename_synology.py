# coding=utf-8
"""Regression tests for Synology indexing after episode renames."""

import os
import subprocess
from threading import RLock
from types import SimpleNamespace

from medusa import app, notifiers
from medusa.notifiers.synoindex import Notifier
from medusa.tv.episode import Episode

from mock.mock import Mock, call

import pytest


@pytest.fixture
def rename_case(tmp_path, monkeypatch):
    """Use real file moves while isolating episode metadata and the external indexer."""
    library = tmp_path / 'library'
    library.mkdir()
    source = library / 'old.mkv'
    source.write_bytes(b'episode content')
    episode = SimpleNamespace(
        location=str(source), series=SimpleNamespace(location=str(library), subtitles=False),
        indexerid=123, related_episodes=[], lock=RLock(),
        is_location_valid=lambda: os.path.isfile(episode.location),
        proper_path=lambda: 'renamed', check_for_meta_files=Mock(),
        get_sql=Mock(return_value=['SELECT 1']),
    )
    associated = Mock(return_value=[])
    monkeypatch.setattr('medusa.tv.episode.post_processor.PostProcessor',
                        Mock(return_value=Mock(list_associated_files=associated)))
    monkeypatch.setattr('medusa.tv.episode.db.DBConnection', Mock())
    monkeypatch.setattr(notifiers, 'synoindex_notifier', Notifier())
    monkeypatch.setattr(app, 'USE_SYNOINDEX', True)
    monkeypatch.setattr(app, 'SYS_ENCODING', 'utf-8')
    monkeypatch.setattr(app, 'PROG_DIR', str(tmp_path))
    process = Mock(communicate=Mock(return_value=(b'', None)))
    popen = Mock(return_value=process)
    monkeypatch.setattr('medusa.notifiers.synoindex.subprocess.Popen', popen)
    return SimpleNamespace(episode=episode, source=source, library=library, popen=popen, associated=associated)


@pytest.mark.parametrize('enabled', [False, True])
@pytest.mark.parametrize('multi_episode', [False, True])
@pytest.mark.parametrize('destination', ['renamed', os.path.join('Season 01', 'renamed')])
def test_successful_rename_updates_index(rename_case, monkeypatch, enabled, multi_episode, destination):
    """Notify once per moved video with the exact old and new paths, including its extension."""
    case = rename_case
    monkeypatch.setattr(app, 'USE_SYNOINDEX', enabled)
    case.episode.proper_path = lambda: destination
    if multi_episode:
        case.episode.related_episodes = [SimpleNamespace(
            location=str(case.source), check_for_meta_files=Mock(), get_sql=Mock(return_value=['SELECT 1']))]
    target = case.library / (destination + '.mkv')

    def run_indexer(command, **kwargs):
        if command[1] == '-N':
            assert not case.source.exists()
            assert target.read_bytes() == b'episode content'
        return Mock(communicate=Mock(return_value=(b'', None)))

    case.popen.side_effect = run_indexer

    Episode.rename(case.episode)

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
        assert case.popen.call_args_list == [
            call(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=app.PROG_DIR)
            for command in commands]
    else:
        case.popen.assert_not_called()


def test_failed_rename_does_not_update_index(rename_case, monkeypatch):
    """A failed filesystem move must not tell Synology that the old path has moved."""
    monkeypatch.setattr('medusa.helpers.shutil.move', Mock(side_effect=PermissionError('Access denied')))

    Episode.rename(rename_case.episode)

    assert rename_case.source.read_bytes() == b'episode content'
    assert rename_case.episode.location == str(rename_case.source)
    rename_case.popen.assert_not_called()


@pytest.mark.parametrize('trailing_separator', [False, True])
def test_unchanged_name_does_not_update_index(rename_case, trailing_separator):
    """Skip notification for an unchanged name, including a successful no-op helper call."""
    rename_case.episode.proper_path = lambda: 'old'
    if trailing_separator:
        rename_case.episode.series.location += os.sep

    Episode.rename(rename_case.episode)

    assert rename_case.source.read_bytes() == b'episode content'
    rename_case.popen.assert_not_called()


def test_missing_file_does_not_update_index(rename_case):
    """A missing source never reaches the notifier."""
    rename_case.source.unlink()
    Episode.rename(rename_case.episode)
    rename_case.popen.assert_not_called()


def test_sidecar_rename_does_not_duplicate_video_notification(rename_case):
    """Associated metadata is renamed without sending additional video move commands."""
    sidecar = rename_case.source.with_suffix('.nfo')
    sidecar.write_bytes(b'metadata')
    rename_case.associated.return_value = [str(sidecar)]

    Episode.rename(rename_case.episode)

    assert (rename_case.library / 'renamed.nfo').read_bytes() == b'metadata'
    assert not sidecar.exists()
    rename_case.popen.assert_called_once()


def test_unavailable_indexer_does_not_undo_rename(rename_case):
    """An unavailable synoindex executable uses the notifier's existing error handling."""
    rename_case.popen.side_effect = OSError('synoindex unavailable')

    Episode.rename(rename_case.episode)

    target = rename_case.library / 'renamed.mkv'
    assert target.read_bytes() == b'episode content'
    assert rename_case.episode.location == str(target)
    rename_case.popen.assert_called_once()
