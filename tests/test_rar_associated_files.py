# coding=utf-8
"""Regression tests for archive discovery around unreadable files."""

import errno
import logging
import os

from medusa.init.logconfig import standard_logger
from medusa.post_processor import PostProcessor

from mock.mock import MagicMock, Mock

import pytest

import rarfile


def archive_mock(**kwargs):
    """Model a reader whose context manager returns the archive itself."""
    archive = MagicMock(**kwargs)
    archive.__enter__.return_value = archive
    return archive


@pytest.fixture
def capture_warning(caplog, monkeypatch):
    """Capture warnings despite the legacy suite disabling log propagation."""
    log = standard_logger('medusa.post_processor')
    monkeypatch.setattr(log, 'handlers', [caplog.handler])
    caplog.set_level(logging.WARNING, logger=log.name)
    return caplog


def fail_archive_probe(monkeypatch, candidate, error):
    """Make the archive reader encounter a filesystem error for one candidate."""
    def open_file(path, *args):
        if path == str(candidate):
            raise error
        return open(path, *args)

    monkeypatch.setattr(rarfile, 'open', open_file, raising=False)


@pytest.mark.parametrize('stage', ['probe', 'open', 'contents'])
@pytest.mark.parametrize('error_number', [errno.EINVAL, errno.EACCES, errno.ENOENT])
def test_unreadable_candidate_does_not_hide_later_archive(
        tmp_path, monkeypatch, capture_warning, stage, error_number):
    """An invalid, inaccessible or vanished candidate must not abort the archive scan."""
    bad_path = tmp_path / 'unreadable.mkv'
    good_path = tmp_path / 'Release.RAR'
    for path in (bad_path, good_path):
        path.write_bytes(rarfile.RAR_ID)
    bad, good = str(bad_path), str(good_path)
    error = OSError(error_number, os.strerror(error_number), bad)

    match = archive_mock(namelist=Mock(return_value=['Show.S01E04.mkv']))
    if stage == 'probe':
        fail_archive_probe(monkeypatch, bad, error)
        monkeypatch.setattr(rarfile, 'RarFile', Mock(return_value=match))
    else:
        failed_archive = error if stage == 'open' else archive_mock(namelist=Mock(side_effect=error))
        monkeypatch.setattr(rarfile, 'RarFile', Mock(side_effect=[failed_archive, match]))

    assert PostProcessor._rar_basename('Show.S01E04.mkv', [bad, good]) == 'release.'
    if stage == 'probe':
        assert not capture_warning.records
    else:
        assert bad in capture_warning.text
        assert os.strerror(error_number) in capture_warning.text


@pytest.mark.parametrize('subtitles_only', [False, True])
def test_associated_files_survive_unreadable_neighbor(tmp_path, monkeypatch, subtitles_only):
    """Discover matching sidecars even when a neighboring episode cannot be probed."""
    video = tmp_path / 'Show.S01E04.mkv'
    subtitle = tmp_path / 'Show.S01E04.en.srt'
    metadata = tmp_path / 'Show.S01E04.nfo'
    neighbor = tmp_path / 'Show.S01E03.mkv'
    for path in (video, subtitle, metadata, neighbor):
        path.write_bytes(b'content')

    fail_archive_probe(monkeypatch, neighbor, OSError(errno.EINVAL, 'Invalid argument', str(neighbor)))
    processor = PostProcessor(str(video))

    found = processor.list_associated_files(str(video), subtitles_only=subtitles_only)

    assert set(found) == ({str(subtitle)} if subtitles_only else {str(subtitle), str(metadata)})
    assert all(path.read_bytes() == b'content' for path in (video, subtitle, metadata, neighbor))


@pytest.mark.parametrize('error', [rarfile.NeedFirstVolume('Not the first volume', 2), rarfile.BadRarFile('Bad header')])
def test_archive_errors_still_skip_to_next_candidate(tmp_path, monkeypatch, error):
    """Existing multipart and corrupt-archive handling still allows later matches."""
    paths = [tmp_path / 'first.rar', tmp_path / 'second.rar']
    for path in paths:
        path.write_bytes(rarfile.RAR_ID)
    monkeypatch.setattr(rarfile, 'RarFile', Mock(side_effect=[
        error, archive_mock(namelist=Mock(return_value=['Show.mkv'])),
    ]))

    assert PostProcessor._rar_basename('Show.mkv', [str(path) for path in paths]) == 'second.'


def test_non_archives_and_unrelated_archives_do_not_match(tmp_path, monkeypatch):
    """Directories, missing files, plain files and archives for another video are ignored."""
    plain = tmp_path / 'plain.mkv'
    archive = tmp_path / 'other.rar'
    plain.write_bytes(b'not an archive')
    archive.write_bytes(rarfile.RAR_ID)
    open_archive = Mock(return_value=archive_mock(namelist=Mock(return_value=['Other.mkv'])))
    monkeypatch.setattr(rarfile, 'RarFile', open_archive)

    assert PostProcessor._rar_basename('Show.mkv', [
        str(tmp_path), str(tmp_path / 'missing'), str(plain), str(archive),
    ]) is None
    open_archive.assert_called_once_with(str(archive))
