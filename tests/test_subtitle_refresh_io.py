"""External-only refresh reads current subtitle names without inspecting videos."""
from types import SimpleNamespace
from unittest.mock import Mock

from babelfish import Language
from medusa import app, subtitles
import pytest


@pytest.mark.parametrize('subdirectory', ['', 'subs'])
def test_external_only_refresh_sees_additions_and_removals(tmp_path, monkeypatch, subdirectory):
    video = tmp_path / 'Show.S01E01.mkv'
    video.touch()
    directory = tmp_path / subdirectory
    directory.mkdir(exist_ok=True)
    english = directory / 'Show.S01E01.en.srt'
    english.touch()
    episode = SimpleNamespace(location=str(video))
    monkeypatch.setattr(app, 'IGNORE_EMBEDDED_SUBS', True)
    monkeypatch.setattr(app, 'SUBTITLES_DIR', subdirectory)
    monkeypatch.setattr(app, 'SYS_ENCODING', 'utf-8')
    monkeypatch.setattr(app, 'ALLOWED_EXTENSIONS', ['srt'])
    monkeypatch.setattr(subtitles, 'get_video', Mock(side_effect=AssertionError('Unnecessary video inspection')))
    assert subtitles.get_current_subtitles(episode) == ['eng']
    english.unlink()
    (directory / 'Show.S01E01.fr.srt').touch()
    assert subtitles.get_current_subtitles(episode) == ['fre']


def test_embedded_tracks_still_use_video_inspection(tmp_path, monkeypatch):
    video = tmp_path / 'Show.mkv'
    video.touch()
    episode = SimpleNamespace(location=str(video))
    monkeypatch.setattr(app, 'IGNORE_EMBEDDED_SUBS', False)
    scan = Mock(return_value=SimpleNamespace(subtitle_languages={Language('eng')}))
    monkeypatch.setattr(subtitles, 'get_video', scan)
    assert subtitles.get_current_subtitles(episode) == ['eng']
    scan.assert_called_once_with(episode, str(video))


def test_missing_video_does_not_report_sidecars_as_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(app, 'IGNORE_EMBEDDED_SUBS', True)
    scan = Mock(return_value=None)
    monkeypatch.setattr(subtitles, 'get_video', scan)
    episode = SimpleNamespace(location=str(tmp_path / 'missing.mkv'))
    assert subtitles.get_current_subtitles(episode) is None
    scan.assert_called_once()
