"""Filesystem behavior of the full-refresh media enumerator."""

import errno
import os
import stat
from unittest.mock import Mock

from medusa import helpers

import pytest


def test_scan_keeps_nested_files_and_existing_exclusion_rules(tmp_path):
    paths = ['Show.S01E01.mkv', 'Season 02/Show.S02E01.mp4', '.hidden.mkv',
             'Extras/Bonus.mkv', '.hidden/Extra.mkv', 'Season 02/subtitle.srt']
    for name in paths:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()

    assert set(helpers.list_media_files(str(tmp_path))) == {
        str(tmp_path / name) for name in paths[:3]
    }


def test_scan_follows_file_and_directory_symlinks(tmp_path):
    library = tmp_path / 'library'
    target = tmp_path / 'target'
    library.mkdir()
    target.mkdir()
    (target / 'Show.S01E01.mkv').touch()
    (library / 'Season 01').symlink_to(target, target_is_directory=True)
    (library / 'Show.S01E02.mkv').symlink_to(target / 'Show.S01E01.mkv')
    (library / 'broken.mkv').symlink_to(target / 'missing.mkv')

    # The enumerator returns candidates; episode loading validates regular files.
    assert set(helpers.list_media_files(str(library))) == {
        str(library / 'Season 01/Show.S01E01.mkv'),
        str(library / 'Show.S01E02.mkv'), str(library / 'broken.mkv'),
    }


@pytest.mark.parametrize('kind', ['missing', 'file', 'empty'])
def test_scan_unavailable_root_returns_no_files(tmp_path, kind):
    root = tmp_path / kind
    if kind == 'file':
        root.touch()
    assert helpers.list_media_files('' if kind == 'empty' else str(root)) == []


def test_scan_does_not_stat_each_ordinary_directory_entry(tmp_path, monkeypatch):
    for number in range(100):
        (tmp_path / f'Show.S01E{number:03}.mkv').touch()
    directory_check = Mock(wraps=os.path.isdir)
    monkeypatch.setattr(helpers.os.path, 'isdir', directory_check)

    assert len(helpers.list_media_files(str(tmp_path))) == 100
    assert directory_check.call_count == 1


def test_scan_supports_entries_requiring_metadata_and_closes_before_recursing(tmp_path, monkeypatch):
    season = tmp_path / 'Season 01'
    season.mkdir()
    media = season / 'Show.S01E01.mkv'
    media.touch()
    original_scandir = os.scandir
    active = []
    lookups = []

    class UnknownTypeEntry:
        def __init__(self, entry):
            self.name, self.path = entry.name, entry.path

        def is_dir(self):
            lookups.append(self.path)
            return stat.S_ISDIR(os.stat(self.path).st_mode)

    class UnknownTypeDirectory:
        def __init__(self, path):
            assert not active, 'Parent directory iterator was left open'
            self.path = path

        def __enter__(self):
            active.append(self.path)
            with original_scandir(self.path) as entries:
                return iter([UnknownTypeEntry(entry) for entry in entries])

        def __exit__(self, *args):
            active.pop()

    monkeypatch.setattr(helpers.os, 'scandir', UnknownTypeDirectory)
    assert helpers.list_media_files(str(tmp_path)) == [str(media)]
    assert lookups == [str(season), str(media)]
    assert not active


@pytest.mark.parametrize('error_number', [errno.EACCES, errno.EIO, errno.ESTALE])
def test_directory_read_failure_is_not_an_empty_scan(tmp_path, monkeypatch, error_number):
    monkeypatch.setattr(helpers.os, 'scandir', Mock(side_effect=OSError(error_number, 'unavailable')))
    with pytest.raises(OSError) as error:
        helpers.list_media_files(str(tmp_path))
    assert error.value.errno == error_number


def test_file_removed_after_enumeration_remains_only_a_candidate(tmp_path, monkeypatch):
    media = tmp_path / 'Show.S01E01.mkv'
    media.touch()
    original_scandir = os.scandir

    class ChangingDirectory:
        def __enter__(self):
            with original_scandir(tmp_path) as entries:
                result = list(entries)
            media.unlink()
            return iter(result)

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(helpers.os, 'scandir', lambda path: ChangingDirectory())
    # No stat result from enumeration is carried into episode loading.
    assert helpers.list_media_files(str(tmp_path)) == [str(media)]
    assert not os.path.isfile(media)
