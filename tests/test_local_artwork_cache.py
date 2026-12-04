# coding=utf-8
"""Regression tests for local artwork and its displayed thumbnails (#11866)."""

import struct
import zlib
from pathlib import Path
from types import SimpleNamespace

from medusa import app, image_cache
from medusa.media.banner import ShowBanner
from medusa.media.poster import ShowPoster
from medusa.metadata.generic import GenericMetadata
from medusa.metadata.kodi import KODIMetadata

from mock import Mock, call

import pytest


def image_bytes(width, height, color):
    """Build a small valid PNG so tests exercise real image classification and copying."""
    def chunk(kind, data):
        return (struct.pack('!I', len(data)) + kind + data
                + struct.pack('!I', zlib.crc32(kind + data)))

    pixels = (b'\0' + bytes(color) * width) * height
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


@pytest.fixture(params=['poster', 'banner'])
def artwork(request, tmp_path, monkeypatch):
    """Use Kodi's local artwork layout and stub only remote image retrieval."""
    folder = tmp_path / 'show'
    folder.mkdir()
    width = 68 if request.param == 'poster' else 540
    local = image_bytes(width, 100, (255, 0, 0))
    remote = image_bytes(width, 100, (0, 0, 255))
    series = SimpleNamespace(series_id=123, indexer_name='test', name='Test show', validate_location=str(folder))
    monkeypatch.setattr(app, 'CACHE_DIR', str(tmp_path / 'cache'))
    monkeypatch.setattr(app, 'SYS_ENCODING', 'utf-8')
    monkeypatch.setattr(app, 'metadata_provider_dict', {'kodi': KODIMetadata()})
    kinds = (request.param, request.param + '_thumb')
    retrieve = Mock(side_effect=lambda kind, series: remote if kind in kinds else None)
    monkeypatch.setattr(GenericMetadata, '_retrieve_show_image', retrieve)
    media = ShowPoster if request.param == 'poster' else ShowBanner
    return SimpleNamespace(series=series, path=folder / 'folder.jpg', local=local, remote=remote,
                           normal=media(series, 'normal', False), thumb=media(series, 'thumb', False),
                           retrieve=retrieve, kinds=kinds)


@pytest.mark.parametrize('refresh', [False, True])
def test_local_artwork_is_used_for_both_display_sizes(artwork, refresh):
    """Initial caching and explicit refresh must display the user's artwork in both sizes."""
    if refresh:
        image_cache.fill_cache(artwork.series)
        assert artwork.normal.media == artwork.remote
        assert artwork.thumb.media == artwork.remote
    artwork.retrieve.reset_mock()
    artwork.path.write_bytes(artwork.local)

    if refresh:
        image_cache.replace_images(artwork.series)
    else:
        image_cache.fill_cache(artwork.series)

    assert artwork.normal.media == artwork.local
    assert artwork.thumb.media == artwork.local
    for kind in artwork.kinds:
        assert call(kind, artwork.series) not in artwork.retrieve.call_args_list


@pytest.mark.parametrize('missing', ['normal', 'thumb'])
def test_partial_cache_keeps_artwork_variants_consistent(artwork, missing):
    """Filling a missing variant must not pair local artwork with an older indexer image."""
    image_cache.fill_cache(artwork.series)
    Path(getattr(artwork, missing).media_path).unlink()
    artwork.path.write_bytes(artwork.local)
    artwork.retrieve.reset_mock()

    image_cache.fill_cache(artwork.series)

    assert artwork.normal.media == artwork.local
    assert artwork.thumb.media == artwork.local
    for kind in artwork.kinds:
        assert call(kind, artwork.series) not in artwork.retrieve.call_args_list


@pytest.mark.parametrize('local_file', [
    None, b'not an image', b'', b'\xff\xd8' + b'\xff' * 22,
    b'\xff\xd8\xff\xe0\x00\x10' + bytes(14) + b'\xff\xc0\x00\x11',
], ids=['missing', 'invalid', 'empty', 'truncated-marker', 'truncated-dimensions'])
def test_indexer_fallback_without_valid_local_artwork(artwork, local_file):
    """Missing or unreadable image metadata must still allow indexer artwork."""
    if local_file is not None:
        artwork.path.write_bytes(local_file)

    image_cache.fill_cache(artwork.series)

    assert artwork.normal.media == artwork.remote
    assert artwork.thumb.media == artwork.remote
    artwork.retrieve.assert_has_calls([call(kind, artwork.series) for kind in artwork.kinds], any_order=True)


def test_refresh_after_local_artwork_is_removed(artwork):
    """Refreshing after removal must restore indexer images for both variants."""
    artwork.path.write_bytes(artwork.local)
    image_cache.fill_cache(artwork.series)
    artwork.path.unlink()

    image_cache.replace_images(artwork.series)

    assert artwork.normal.media == artwork.remote
    assert artwork.thumb.media == artwork.remote


@pytest.mark.parametrize('missing', ['normal', 'thumb'])
@pytest.mark.parametrize('failed_copy', [1, 2])
def test_interrupted_local_copy_is_retryable(artwork, missing, failed_copy, monkeypatch):
    """A failed repair must leave the missing variant eligible for the next cache fill."""
    image_cache.fill_cache(artwork.series)
    missing_path = Path(getattr(artwork, missing).media_path)
    missing_path.unlink()
    artwork.path.write_bytes(artwork.local)

    copy_file = image_cache.copy_file

    def interrupt(source, destination):
        if copy.call_count != failed_copy:
            return copy_file(source, destination)
        Path(destination).write_bytes(b'incomplete')
        raise OSError('copy interrupted')

    with monkeypatch.context() as patch:
        copy = Mock(side_effect=interrupt)
        patch.setattr(image_cache, 'copy_file', copy)
        with pytest.raises(OSError, match='copy interrupted'):
            image_cache.fill_cache(artwork.series)

    assert not missing_path.exists()
    existing = artwork.thumb if missing == 'normal' else artwork.normal
    assert existing.media == (artwork.remote if failed_copy == 1 else artwork.local)
    image_cache.fill_cache(artwork.series)
    assert artwork.normal.media == artwork.thumb.media == artwork.local
