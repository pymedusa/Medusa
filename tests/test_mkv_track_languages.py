# coding=utf-8
"""Exercise Matroska language defaults and precedence through real EBML parsing."""

from io import BytesIO
from types import SimpleNamespace

from babelfish import Language

from enzyme import MKV

import pytest

from subliminal.refiners.metadata import refine


def element(identifier, payload):
    """Encode a small EBML element for the test container."""
    size_bytes = next(n for n in range(1, 9) if len(payload) < (1 << (7 * n)) - 1)
    size = ((1 << (7 * size_bytes)) | len(payload)).to_bytes(size_bytes, 'big')
    return bytes.fromhex(identifier) + size + payload


def mkv_bytes(legacy=None, ietf=None, name=None):
    """Build audio and subtitle tracks with optional language elements."""
    fields = b''
    for identifier, value in [('22b59c', legacy), ('22b59d', ietf), ('536e', name)]:
        if value is not None:
            fields += element(identifier, value.encode('utf-8'))
    tracks = element('1654ae6b', b''.join(
        element('ae', element('d7', bytes([number])) + element('83', bytes([kind]))
                + fields + extra)
        for number, kind, extra in [(1, 2, element('e1', element('9f', b'\x02'))), (2, 17, b'')]
    ))

    def seekhead(position):
        seek = element('53ab', bytes.fromhex('1654ae6b')) + element('53ac', position.to_bytes(4, 'big'))
        return element('114d9b74', element('4dbb', seek))

    head = seekhead(len(seekhead(0)))
    return element('18538067', head + tracks)


@pytest.mark.parametrize('legacy, ietf, name, expected', [
    (None, None, None, 'en'),
    ('eng', None, None, 'en'),
    ('fre', None, None, 'fr'),
    ('und', None, 'English', 'und'),
    (None, 'fr', 'French', 'fr'),
    (None, 'fr', None, 'fr'),
    ('eng', 'fr', 'English', 'fr'),
    ('fre', 'und', 'French', 'und'),
    (None, 'pt-BR', None, 'pt-BR'),
    ('eng', 'zh-Hant', None, 'zh-Hant'),
    (None, 'fra', None, 'fr'),
    ('eng', 'not-a-language', 'English', 'und'),
    ('fre', '', 'French', 'und'),
    ('', None, 'French', 'fr'),
    ('invalid', None, 'English', 'und'),
])
def test_embedded_language_detection(tmp_path, legacy, ietf, name, expected):
    """Modern tags take precedence without changing explicit legacy or undefined languages."""
    contents = mkv_bytes(legacy, ietf, name)
    parsed = MKV(BytesIO(contents))
    for track in (parsed.audio_tracks[0], parsed.subtitle_tracks[0]):
        assert track.language == ('eng' if legacy is None else legacy)
        assert getattr(track, 'language_ietf', None) == ietf

    path = tmp_path / 'episode.mkv'
    path.write_bytes(contents)
    video = SimpleNamespace(exists=True, name=str(path), subtitle_languages=set())
    refine(video)
    assert video.subtitle_languages == {Language.fromietf(expected)}


def test_embedded_detection_disabled(tmp_path):
    """Language metadata must not add embedded subtitles when detection is disabled."""
    path = tmp_path / 'episode.mkv'
    path.write_bytes(mkv_bytes(ietf='fr'))
    video = SimpleNamespace(exists=True, name=str(path), subtitle_languages={Language('deu')})
    refine(video, embedded_subtitles=False)
    assert video.subtitle_languages == {Language('deu')}
