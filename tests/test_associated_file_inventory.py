"""One combined operation shares discovery without retaining stale inventories."""
from pathlib import Path
from unittest.mock import Mock

from medusa import app
from medusa import post_processor as module
from medusa.post_processor import PostProcessor


def test_combined_operation_reads_each_header_once_and_discovers_new_files_next_time(tmp_path, monkeypatch):
    for name in ['Show.mkv', 'Show.nfo', 'Show.en.srt', 'subs/Show.fr.srt', 'subs/Show.nfo']:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()
    monkeypatch.setattr(app, 'ALLOWED_EXTENSIONS', ['nfo', 'srt'])
    monkeypatch.setattr(app, 'POSTPONE_IF_NO_SUBS', False)
    processor = PostProcessor(str(tmp_path / 'Show.mkv'))
    monkeypatch.setattr(processor, '_refine_associated_files', lambda files: files)
    search = Mock(wraps=processor._search_files)
    monkeypatch.setattr(processor, '_search_files', search)
    headers = Mock(return_value=False)
    monkeypatch.setattr(module.rarfile, 'is_rarfile', headers)
    action = Mock()
    processor._combined_file_operation(str(tmp_path / 'Show.mkv'), str(tmp_path), 'New',
                                       associated_files=True, subtitles=True, action=action)
    assert search.call_count == 1
    assert len(headers.call_args_list) == len({call.args[0] for call in headers.call_args_list}) == 5
    assert {Path(call.args[0]).relative_to(tmp_path).as_posix() for call in action.call_args_list} == {
        'Show.mkv', 'Show.nfo', 'Show.en.srt', 'subs/Show.fr.srt'}
    (tmp_path / 'Show.es.srt').touch()
    action.reset_mock()
    processor._combined_file_operation(str(tmp_path / 'Show.mkv'), str(tmp_path), 'New',
                                       associated_files=True, subtitles=True, action=action)
    assert str(tmp_path / 'Show.es.srt') in {call.args[0] for call in action.call_args_list}
    assert search.call_count == 2


def test_unusual_archive_extension_is_detected_and_closed(tmp_path, monkeypatch):
    archive_path = tmp_path / 'release.bin'
    archive_path.touch()
    monkeypatch.setattr(module.rarfile, 'is_rarfile', Mock(return_value=True))
    archive = Mock()
    archive.__enter__ = Mock(return_value=archive)
    archive.__exit__ = Mock()
    archive.namelist.return_value = ['Show.mkv']
    monkeypatch.setattr(module.rarfile, 'RarFile', Mock(return_value=archive))
    cache = {}
    assert PostProcessor._rar_basename('Show.mkv', [str(archive_path)], cache) == 'release.'
    assert PostProcessor._rar_basename('Show.mkv', [str(archive_path)], cache) == 'release.'
    archive.namelist.assert_called_once()
    archive.__exit__.assert_called_once()


def test_removed_inventory_candidate_is_not_returned(tmp_path, monkeypatch):
    video = tmp_path / 'Show.mkv'
    video.touch()
    gone = tmp_path / 'Show.en.srt'
    monkeypatch.setattr(module.rarfile, 'is_rarfile', Mock(return_value=False))
    processor = PostProcessor(str(video))
    assert processor.list_associated_files(str(video), inventory=([str(video), str(gone)], {})) == []
