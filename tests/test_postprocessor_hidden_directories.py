# coding=utf-8
"""Protect hidden directories during associated-file discovery and deletion."""

import os
import subprocess

from medusa import notifiers
from medusa.post_processor import PostProcessor

import pytest


@pytest.fixture
def episode_files(tmp_path):
    """Create an episode under a hidden library root, with visible sidecars and hidden backups."""
    season = tmp_path / '.library' / 'Season 01'
    episode = season / 'Example.Show.S01E01.mkv'
    metadata = episode.with_suffix('.nfo')
    subtitle = season / 'subs' / 'Example.Show.S01E01.en.srt'
    unrelated = season / 'Other.Show.S01E01.mkv'
    hidden = [
        season / directory / filename
        for directory in ('.extras', 'subs/.backup')
        for filename in (episode.name, metadata.name, subtitle.name)
    ]
    for path in [episode, metadata, subtitle, unrelated] + hidden:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('Keep this file', encoding='utf-8')
    return episode, metadata, subtitle, unrelated, hidden


@pytest.mark.parametrize('subfolders', [False, True])
@pytest.mark.parametrize('subtitles_only', [False, True])
def test_associated_files_exclude_hidden_directories(episode_files, subfolders, subtitles_only):
    """Return only the visible sidecars selected by the search options."""
    episode, metadata, subtitle, _, _ = episode_files
    processor = PostProcessor(str(episode))

    found = processor.list_associated_files(str(episode), subfolders=subfolders, subtitles_only=subtitles_only)

    expected = set()
    if not subtitles_only:
        expected.add(str(metadata))
    if subfolders:
        expected.add(str(subtitle))
    assert set(found) == expected


@pytest.mark.skipif(os.name != 'nt', reason='Requires the Windows hidden directory attribute')
def test_associated_files_skip_windows_hidden_directory(tmp_path):
    """Skip a backup directory marked hidden even when its name has no leading dot."""
    episode = tmp_path / 'Example.Show.S01E01.mkv'
    metadata = episode.with_suffix('.nfo')
    metadata.touch()
    backup = tmp_path / 'Extras'
    backup.mkdir()
    (backup / episode.name).touch()
    subprocess.run(['attrib', '+H', str(backup)], check=True)

    processor = PostProcessor(str(episode))
    assert processor.list_associated_files(str(episode), subfolders=True) == [str(metadata)]


@pytest.mark.parametrize('original_exists', [False, True])
def test_replacement_cleanup_preserves_hidden_backups(episode_files, original_exists, monkeypatch):
    """Preserve backups when replacing an episode or cleaning up its old location."""
    episode, metadata, subtitle, unrelated, hidden = episode_files
    if not original_exists:
        # The reported case moved the old video into .extras before processing.
        episode.unlink()
    monkeypatch.setattr(notifiers.synoindex_notifier, 'deleteFile', lambda filename: None)
    processor = PostProcessor(str(episode))

    processor._delete(str(episode), associated_files=True)

    assert not episode.exists()
    assert not metadata.exists()
    assert not subtitle.exists()
    assert unrelated.read_text(encoding='utf-8') == 'Keep this file'
    assert all(path.read_text(encoding='utf-8') == 'Keep this file' for path in hidden)
