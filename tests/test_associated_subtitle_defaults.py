"""Preserve anime subtitle sidecars with the default post-processing settings."""
from configobj import ConfigObj
from medusa import app, helpers, subtitles
from medusa.app import MedusaApp
from medusa.config import check_setting_list
from medusa.helper.exceptions import EpisodePostProcessingFailedException
from medusa.post_processor import PostProcessor
from medusa.process_tv import ProcessResult

import pytest


@pytest.fixture
def subtitle_settings(monkeypatch):
    monkeypatch.setattr(app, 'ALLOWED_EXTENSIONS', list(MedusaApp().ALLOWED_EXTENSIONS))
    monkeypatch.setattr(app, 'MOVE_ASSOCIATED_FILES', True)
    monkeypatch.setattr(app, 'SUBTITLES_DIR', '')
    monkeypatch.setattr(app, 'POSTPONE_IF_NO_SUBS', False)
    monkeypatch.setattr(app, 'UNPACK', False)
    monkeypatch.setattr(app, 'SYS_ENCODING', 'utf-8')


@pytest.mark.parametrize('extension', ['ass', 'ssa', 'pgs', 'ASS', 'SSA', 'PGS', 'srt', 'sub', 'idx'])
@pytest.mark.parametrize('method', ['copy', 'move'])
def test_default_processing_keeps_subtitle_contents_and_language(tmp_path, subtitle_settings, extension, method):
    source = tmp_path / 'downloads'
    target = tmp_path / 'library'
    source.mkdir()
    target.mkdir()
    video = source / 'Example.S01E01.mkv'
    video.write_bytes(b'video content')
    subtitle = source / ('Example.S01E01.en.' + extension)
    subtitle.write_bytes(b'subtitle content')
    unrelated = source / ('Other.S01E01.en.' + extension)
    unrelated.write_bytes(b'unrelated subtitle')
    processor = PostProcessor(str(video), process_method=method)

    processor.post_process_action(str(video), str(target), 'Example - S01E01', associated_files=True, subtitles=True)

    assert (target / 'Example - S01E01.mkv').read_bytes() == b'video content'
    assert (target / ('Example - S01E01.en.' + extension)).read_bytes() == b'subtitle content'
    assert unrelated.read_bytes() == b'unrelated subtitle'
    assert video.exists() is (method == 'copy')
    assert subtitle.exists() is (method == 'copy')


@pytest.mark.parametrize('extension', ['ass', 'ssa', 'pgs', 'ASS', 'SSA', 'PGS'])
def test_subtitle_only_processing_from_subfolder(tmp_path, subtitle_settings, monkeypatch, extension):
    monkeypatch.setattr(app, 'MOVE_ASSOCIATED_FILES', False)
    source = tmp_path / 'downloads'
    source.mkdir()
    (source / 'Subs').mkdir()
    target = tmp_path / 'library'
    target.mkdir()
    video = source / 'Example.S01E01.mkv'
    video.write_bytes(b'video')
    subtitle = source / 'Subs' / ('Example.S01E01.en.' + extension)
    subtitle.write_bytes(b'subtitle')
    processor = PostProcessor(str(video), process_method='copy')

    processor.post_process_action(str(video), str(target), 'Renamed', subtitles=True)

    assert (target / ('Renamed.en.' + extension)).read_bytes() == b'subtitle'
    assert subtitle.read_bytes() == b'subtitle'


def test_cleanup_does_not_classify_default_subtitles_as_unwanted(tmp_path, subtitle_settings):
    video = tmp_path / 'Example.mkv'
    video.write_bytes(b'video')
    subtitles = [tmp_path / ('Example.en.' + ext) for ext in ('ass', 'ssa', 'pgs', 'ASS', 'SSA', 'PGS')]
    for subtitle in subtitles:
        subtitle.write_bytes(b'subtitle')
    unwanted = tmp_path / 'Example.sfv'
    unwanted.write_bytes(b'checksum')
    result = ProcessResult(str(tmp_path))

    result.prepare_files(str(tmp_path), [str(p) for p in [video] + subtitles + [unwanted]])

    assert result.unwanted_files == [str(unwanted)]
    assert all(subtitle.read_bytes() == b'subtitle' for subtitle in subtitles)


@pytest.mark.parametrize('extension', ['pgs', 'PGS', 'ASS', 'SSA'])
def test_episode_rename_retains_subtitle_language(tmp_path, subtitle_settings, extension):
    subtitle = tmp_path / ('Example.eng.' + extension)
    subtitle.write_bytes(b'subtitle')
    assert helpers.rename_ep_file(str(subtitle), str(tmp_path / 'Renamed'))
    assert (tmp_path / ('Renamed.eng.' + extension)).read_bytes() == b'subtitle'


@pytest.mark.parametrize('configured', [None, ['srt', 'nfo'], []])
def test_missing_setting_uses_defaults_but_explicit_lists_survive(tmp_path, subtitle_settings, configured):
    path = str(tmp_path / 'config.ini')
    settings = ConfigObj(encoding='UTF-8')
    settings.filename = path
    settings['General'] = {}
    if configured is not None:
        settings['General']['allowed_extensions'] = configured
    settings.write()
    loaded = ConfigObj(path, encoding='UTF-8')
    extensions = check_setting_list(loaded, 'General', 'allowed_extensions', app.ALLOWED_EXTENSIONS)
    if configured is None:
        assert {'ass', 'ssa', 'pgs', 'srt', 'nfo', 'sub', 'idx'} <= set(extensions)
    else:
        assert extensions == configured


def test_explicit_keep_list_still_controls_deletion(tmp_path, subtitle_settings, monkeypatch):
    monkeypatch.setattr(app, 'ALLOWED_EXTENSIONS', ['ass'])
    video = tmp_path / 'Example.mkv'
    video.write_bytes(b'video')
    kept = tmp_path / 'Example.en.ass'
    kept.write_bytes(b'keep')
    removed = tmp_path / 'Example.en.ssa'
    removed.write_bytes(b'delete')
    found = PostProcessor(str(video)).list_associated_files(str(video), refine=True)
    assert set(found) == {str(kept)}
    assert kept.read_bytes() == b'keep'
    assert not removed.exists()
    assert video.read_bytes() == b'video'


@pytest.mark.parametrize('extension', ['ass', 'ssa', 'pgs', 'ASS', 'SSA', 'PGS'])
def test_language_detection_uses_expanded_default_keep_list(tmp_path, subtitle_settings, extension):
    video = tmp_path / 'Example.mkv'
    video.write_bytes(b'video')
    subtitle = tmp_path / ('Example.en.' + extension)
    subtitle.write_bytes(b'subtitle')
    detected = subtitles.search_external_subtitles(str(video))
    assert set(detected) == {subtitle.name}
    assert detected[subtitle.name].alpha3 == 'eng'


@pytest.mark.parametrize('failure', [False, True])
def test_unprocessed_subtitles_stay_in_source(tmp_path, subtitle_settings, monkeypatch, failure):
    source = tmp_path / 'downloads'
    source.mkdir()
    target = tmp_path / 'library'
    target.mkdir()
    video = source / 'Example.mkv'
    video.write_bytes(b'video')
    sidecars = [source / ('Example.en.' + extension) for extension in ('ass', 'ssa', 'pgs')]
    for sidecar in sidecars:
        sidecar.write_bytes(b'subtitle')
    processor = PostProcessor(str(video), process_method='copy')
    if failure:
        def fail_copy(source, destination):
            raise OSError('copy failed')
        monkeypatch.setattr(helpers.shutil, 'copyfile', fail_copy)
        with pytest.raises(EpisodePostProcessingFailedException):
            processor.post_process_action(str(video), str(target), 'Renamed', associated_files=True, subtitles=True)
        assert not list(target.iterdir())
    else:
        processor.post_process_action(str(video), str(target), 'Renamed', associated_files=False, subtitles=False)
        assert sorted(path.name for path in target.iterdir()) == ['Renamed.mkv']
    assert video.read_bytes() == b'video'
    assert all(sidecar.read_bytes() == b'subtitle' for sidecar in sidecars)
