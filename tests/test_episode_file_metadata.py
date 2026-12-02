"""Location updates use a fresh metadata observation without redundant reads."""

import errno
import os
from unittest.mock import Mock

from medusa.tv import episode as episode_module

import pytest


@pytest.fixture
def episode(create_tvshow):
    show = create_tvshow(indexer=3, indexerid=83)
    return show.get_episode(1, 1, initialize=False)


def test_location_reads_file_type_and_size_once(episode, tmp_path, monkeypatch):
    media = tmp_path / 'Show.S01E01.mkv'
    media.write_bytes(b'media')
    read = Mock(wraps=os.stat)
    monkeypatch.setattr(episode_module.os, 'stat', read)

    episode.location = str(media)

    assert episode.location == str(media)
    assert episode.file_size == 5
    read.assert_called_once_with(str(media))


def test_same_path_refresh_sees_in_place_size_changes(episode, tmp_path):
    media = tmp_path / 'Show.S01E01.mkv'
    media.write_bytes(b'media')
    episode.location = str(media)
    media.write_bytes(b'replaced media')
    episode.location = str(media)
    assert episode.file_size == 14


@pytest.mark.parametrize('kind', ['missing', 'directory', 'empty', 'broken_symlink', 'not_directory'])
def test_absent_or_non_file_location_clears_saved_size(episode, tmp_path, kind):
    original = tmp_path / 'Show.S01E01.mkv'
    original.write_bytes(b'media')
    episode.location = str(original)
    candidate = tmp_path / 'candidate.mkv'
    if kind == 'directory':
        candidate.mkdir()
    elif kind == 'broken_symlink':
        candidate.symlink_to(tmp_path / 'missing')
    elif kind == 'not_directory':
        candidate = original / 'child.mkv'

    episode.location = '' if kind == 'empty' else str(candidate)
    assert episode.location == ''
    assert episode.file_size == 0


def test_file_symlink_retains_link_location_and_target_size(episode, tmp_path):
    target = tmp_path / 'target.mkv'
    target.write_bytes(b'media')
    link = tmp_path / 'Show.S01E01.mkv'
    link.symlink_to(target)
    episode.location = str(link)
    assert episode.location == str(link)
    assert episode.file_size == 5


def test_zero_length_regular_file_is_a_valid_location(episode, tmp_path):
    media = tmp_path / 'Show.S01E01.mkv'
    media.touch()
    episode.location = str(media)
    assert episode.location == str(media)
    assert episode.file_size == 0


@pytest.mark.parametrize('error_number', [errno.EACCES, errno.EIO, errno.ESTALE, errno.ETIMEDOUT])
def test_transient_storage_failure_preserves_record(episode, tmp_path, monkeypatch, error_number):
    media = tmp_path / 'Show.S01E01.mkv'
    media.write_bytes(b'media')
    episode.location = str(media)
    episode.reset_dirty()
    with monkeypatch.context() as patch:
        patch.setattr(episode_module.os, 'stat', Mock(side_effect=OSError(error_number, 'unavailable')))
        with pytest.raises(OSError) as error:
            episode.location = str(media)
        assert error.value.errno == error_number
    assert episode.location == str(media)
    assert episode.file_size == 5
    assert not episode.dirty
