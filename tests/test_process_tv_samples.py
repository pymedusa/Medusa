# coding=utf-8
"""Keep release preview clips out of episode post-processing."""

import os
from unittest.mock import Mock

from medusa import app
from medusa.process_tv import ProcessResult

import pytest


@pytest.fixture
def processing_settings(monkeypatch, tmp_path):
    for setting, value in {
        'TV_DOWNLOAD_DIR': str(tmp_path), 'UNPACK': False,
        'POSTPONE_IF_NO_SUBS': False, 'POSTPONE_IF_SYNC_FILES': False,
        'USE_TORRENTS': False, 'KODI_LIBRARY_CLEAN_PENDING': False,
        'NO_DELETE': False, 'ALLOWED_EXTENSIONS': ['srt', 'nfo'],
    }.items():
        monkeypatch.setattr(app, setting, value)


@pytest.mark.parametrize('folder', ['Sample', 'sample', 'SAMPLE', 'Sample1'])
@pytest.mark.parametrize('resource', [False, True])
def test_directory_scan_selects_only_full_episode(tmp_path, processing_settings, folder, resource):
    release = tmp_path / 'The.Mandalorian.S01E08.HDR.2160p.WEBRiP.x265-PETRiFiED'
    preview = release / folder / 'the.mandalorian.s01e08.hdr.2160p.webrip.x265-petrified.s.mkv'
    preview.parent.mkdir(parents=True)
    preview.write_bytes(b'one minute preview')
    episode = release / 'The.Mandalorian.S01E08.HDR.2160p.WEBRiP.x265-PETRiFiED.mkv'
    episode.write_bytes(b'full episode content')
    result = ProcessResult(str(tmp_path), process_method='copy')
    if resource:
        result.resource_name = release.name

    selected = []
    for path in result.paths:
        if result.should_process(path):
            for directory, files in result._get_files(path):
                result.prepare_files(directory, files)
                selected.extend(os.path.join(directory, name) for name in result.video_files)

    assert selected == [str(episode)]
    assert preview.read_bytes() == b'one minute preview'
    assert episode.read_bytes() == b'full episode content'


@pytest.mark.parametrize('selection', ['directory', 'direct_file', 'resource'])
def test_preview_only_request_is_a_noop(tmp_path, processing_settings, monkeypatch, selection):
    directory = tmp_path / 'Release' / 'Sample'
    directory.mkdir(parents=True)
    preview = directory / 'Example.S01E01.s.mkv'
    preview.write_bytes(b'preview')
    result = ProcessResult(str(preview if selection == 'direct_file' else directory), process_method='move')
    processor = Mock(side_effect=AssertionError('A preview must not reach episode processing'))
    monkeypatch.setattr('medusa.process_tv.post_processor.PostProcessor', processor)
    monkeypatch.setattr(result, 'already_postprocessed', lambda name: False)

    result.process(resource_name=preview.name if selection == 'resource' else None, proc_type='manual', delete_on=True)

    assert result.result is False
    assert result.failed is False
    assert preview.read_bytes() == b'preview'
    processor.assert_not_called()


@pytest.mark.parametrize('folder,expected', [('Sample', False), ('Shomin.Sample', True), ('Season 01', True)])
@pytest.mark.parametrize('extracted', [False, True])
def test_file_classification_retains_directory_and_basename_rules(
        tmp_path, processing_settings, monkeypatch, folder, expected, extracted):
    directory = tmp_path / folder
    directory.mkdir()
    episode = directory / 'Example.S01E01.mkv'
    episode.write_bytes(b'episode')
    excluded = ['RARBG.mp4', '._episode.mkv', 'Example.S01E01.sample.mkv']
    for name in excluded:
        (directory / name).write_bytes(b'excluded')
    names = [episode.name] + excluded
    result = ProcessResult(str(directory))
    if extracted:
        # The extractor returns paths relative to its destination directory.
        monkeypatch.setattr(result, 'unrar', Mock(return_value=names[:]))
        files = ['release.rar']
    else:
        files = names[:]

    result.prepare_files(str(directory), files)

    expected_videos = [episode.name] if expected else []
    assert result.video_files == expected_videos
    assert result.video_in_rar == (expected_videos if extracted else [])
    assert episode.read_bytes() == b'episode'
    assert all((directory / name).read_bytes() == b'excluded' for name in excluded)


def test_nested_archive_members_keep_their_relative_paths(tmp_path, processing_settings, monkeypatch):
    directory = tmp_path / 'Release'
    directory.mkdir()
    main = os.path.join('Season 01', 'Example.S01E01.mkv')
    preview = os.path.join('Sample', 'Example.S01E01.s.mkv')
    result = ProcessResult(str(directory))
    monkeypatch.setattr(result, 'unrar', Mock(return_value=[preview, main]))

    result.prepare_files(str(directory), ['release.rar'])

    assert result.video_files == [main]
    assert result.video_in_rar == [main]


def test_disabled_unpacking_is_not_bypassed_by_preview(tmp_path, processing_settings, monkeypatch):
    directory = tmp_path / 'Release' / 'Sample'
    directory.mkdir(parents=True)
    archive = directory / 'release.rar'
    archive.write_bytes(b'archive awaiting extraction')
    preview = directory / 'Example.S01E01.s.mkv'
    preview.write_bytes(b'preview')
    result = ProcessResult(str(directory), process_method='move')
    processor = Mock(side_effect=AssertionError('Unpacking must remain postponed'))
    monkeypatch.setattr('medusa.process_tv.post_processor.PostProcessor', processor)
    monkeypatch.setattr(result, 'already_postprocessed', lambda name: False)

    result.process(proc_type='manual', delete_on=True)

    assert result.postpone_any is True
    assert archive.read_bytes() == b'archive awaiting extraction'
    assert preview.read_bytes() == b'preview'
    processor.assert_not_called()
