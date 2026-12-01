# coding=utf-8
"""Regression tests for archive discovery around unreadable files."""

import errno
import logging
import os

from medusa.init.logconfig import standard_logger
from medusa.post_processor import PostProcessor

from mock.mock import Mock

import pytest

import rarfile


@pytest.fixture
def capture_warning(caplog, monkeypatch):
    """Capture warnings despite the legacy suite disabling log propagation."""
    log = standard_logger('medusa.post_processor')
    monkeypatch.setattr(log, 'handlers', [caplog.handler])
    caplog.set_level(logging.WARNING, logger=log.name)
    return caplog


@pytest.mark.parametrize('stage', ['probe', 'open', 'contents'])
@pytest.mark.parametrize('error_number', [errno.EINVAL, errno.EACCES, errno.ENOENT])
def test_unreadable_candidate_does_not_hide_later_archive(
        tmp_path, monkeypatch, capture_warning, stage, error_number):
    """An invalid, inaccessible or vanished candidate must not abort the archive scan."""
    bad = str(tmp_path / 'unreadable.mkv')
    good = str(tmp_path / 'Release.RAR')
    for path in (bad, good):
        with open(path, 'wb') as stream:
            stream.write(rarfile.RAR_ID)
    error = OSError(error_number, os.strerror(error_number), bad)
    original_probe = rarfile.is_rarfile

    def probe(path):
        if path == bad and stage == 'probe':
            raise error
        return original_probe(path)

    def archive(path):
        if path == bad:
            if stage == 'open':
                raise error
            return Mock(namelist=Mock(side_effect=error))
        return Mock(namelist=Mock(return_value=['Show.S01E04.mkv']))

    monkeypatch.setattr(rarfile, 'is_rarfile', probe)
    monkeypatch.setattr(rarfile, 'RarFile', archive)

    assert PostProcessor._rar_basename('Show.S01E04.mkv', [bad, good]) == 'release.'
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
    original_probe = rarfile.is_rarfile

    def probe(path):
        if path == str(neighbor):
            raise OSError(errno.EINVAL, 'Invalid argument', path)
        return original_probe(path)

    monkeypatch.setattr(rarfile, 'is_rarfile', probe)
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
        error, Mock(namelist=Mock(return_value=['Show.mkv'])),
    ]))

    assert PostProcessor._rar_basename('Show.mkv', [str(path) for path in paths]) == 'second.'


def test_non_archives_and_unrelated_archives_do_not_match(tmp_path, monkeypatch):
    """Directories, missing files, plain files and archives for another video are ignored."""
    plain = tmp_path / 'plain.mkv'
    archive = tmp_path / 'other.rar'
    plain.write_bytes(b'not an archive')
    archive.write_bytes(rarfile.RAR_ID)
    open_archive = Mock(return_value=Mock(namelist=Mock(return_value=['Other.mkv'])))
    monkeypatch.setattr(rarfile, 'RarFile', open_archive)

    assert PostProcessor._rar_basename('Show.mkv', [
        str(tmp_path), str(tmp_path / 'missing'), str(plain), str(archive),
    ]) is None
    open_archive.assert_called_once_with(str(archive))
