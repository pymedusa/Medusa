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

from mock import Mock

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
    assert not any(call.args[0] in artwork.kinds for call in artwork.retrieve.call_args_list)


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
    assert not any(call.args[0] in artwork.kinds for call in artwork.retrieve.call_args_list)


@pytest.mark.parametrize('local_file', ['missing', 'invalid'])
def test_indexer_fallback_without_valid_local_artwork(artwork, local_file):
    """Missing or unreadable image metadata must still allow indexer artwork."""
    if local_file == 'invalid':
        artwork.path.write_bytes(b'not an image')

    image_cache.fill_cache(artwork.series)

    assert artwork.normal.media == artwork.remote
    assert artwork.thumb.media == artwork.remote
    assert all(any(call.args[0] == kind for call in artwork.retrieve.call_args_list) for kind in artwork.kinds)


def test_refresh_after_local_artwork_is_removed(artwork):
    """Refreshing after removal must restore indexer images for both variants."""
    artwork.path.write_bytes(artwork.local)
    image_cache.fill_cache(artwork.series)
    artwork.path.unlink()

    image_cache.replace_images(artwork.series)

    assert artwork.normal.media == artwork.remote
    assert artwork.thumb.media == artwork.remote
