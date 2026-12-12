# coding=utf-8
"""Regression tests for AniDB XML cache downloads and recovery."""

import os
import threading
from concurrent.futures import ThreadPoolExecutor

from adba import aniDBfileInfo as file_info  # noqa: N813 - legacy module name

from mock.mock import MagicMock, Mock

import pytest

from requests.exceptions import HTTPError, ReadTimeout


MAPPING = b'<anime-list><anime anidbid="1" tvdbid="2"/></anime-list>'
TITLES = b'<animetitles><anime aid="1"><title>Example</title></anime></animetitles>'


@pytest.fixture
def response(monkeypatch):
    """Provide a streamed response without making network requests."""
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_content.return_value = [MAPPING]
    monkeypatch.setattr(file_info.requests, 'get', Mock(return_value=response))
    return response


@pytest.mark.parametrize('reader, filename, content, expected_root', [
    (file_info.read_tvdb_map_xml, 'anime-list.xml', MAPPING, 'anime-list'),
    (file_info.read_anidb_xml, 'animetitles.xml', TITLES, 'animetitles'),
])
@pytest.mark.parametrize('initial', ['missing', 'stale', 'truncated', 'wrong-root', 'fresh'])
def test_xml_cache_selects_source_and_recovers(tmp_path, response, reader, filename, content, expected_root, initial):
    """Each cache uses its own source and repairs invalid files regardless of age."""
    path = tmp_path / filename
    if initial != 'missing':
        cached = b'<broken>' if initial == 'truncated' else b'<other/>' if initial == 'wrong-root' else content
        path.write_bytes(cached)
        if initial == 'stale':
            os.utime(str(path), (1, 1))
    response.iter_content.return_value = [content]

    result = reader(str(tmp_path))

    assert result.tag == expected_root
    assert path.read_bytes() == content
    assert list(tmp_path.glob('*.tmp')) == []
    if initial == 'fresh':
        file_info.requests.get.assert_not_called()
    else:
        file_info.requests.get.assert_called_once_with(
            'https://raw.githubusercontent.com/ScudLee/anime-lists/master/' + filename,
            stream=True, verify=False, timeout=30)
        response.__exit__.assert_called_once()


@pytest.mark.parametrize('failure', ['timeout', 'http-error', 'malformed', 'wrong-root', 'replace-error'])
def test_failed_refresh_preserves_valid_cache(tmp_path, monkeypatch, response, failure):
    """Failed refreshes retain the last good file and clean up temporary downloads."""
    path = tmp_path / 'anime-list.xml'
    path.write_bytes(MAPPING)
    os.utime(str(path), (1, 1))
    if failure == 'timeout':
        def chunks(**kwargs):
            yield b'<anime-list>'
            raise ReadTimeout('Interrupted download')
        response.iter_content.side_effect = chunks
    elif failure == 'http-error':
        response.raise_for_status.side_effect = HTTPError('Unavailable')
    elif failure == 'malformed':
        response.iter_content.return_value = [b'<anime-list>']
    elif failure == 'wrong-root':
        response.iter_content.return_value = [TITLES]
    else:
        monkeypatch.setattr(file_info.os, 'replace', Mock(side_effect=OSError('Cannot replace cache')))

    result = file_info.read_tvdb_map_xml(str(path))

    assert result.tag == 'anime-list'
    assert result.find('anime').get('tvdbid') == '2'
    assert path.read_bytes() == MAPPING
    assert path.stat().st_mtime == 1
    assert list(tmp_path.glob('*.tmp')) == []
    response.__exit__.assert_called_once()


@pytest.mark.parametrize('initial', [None, b'<anime-list>'])
def test_failed_recovery_without_valid_cache_returns_none(tmp_path, response, initial):
    """Unavailable or corrupt downloads do not leak XML parser errors to callers."""
    path = tmp_path / 'anime-list.xml'
    if initial is not None:
        path.write_bytes(initial)
    response.iter_content.return_value = [b'<anime-list>']

    assert file_info.read_tvdb_map_xml(str(path)) is None

    if initial is None:
        assert not path.exists()
    else:
        assert path.read_bytes() == initial
    assert list(tmp_path.glob('*.tmp')) == []


def test_readers_never_see_partial_download(tmp_path, response):
    """A reader sees the old complete XML until the new file is atomically published."""
    path = tmp_path / 'anime-list.xml'
    path.write_bytes(MAPPING)
    partial = threading.Event()
    finish = threading.Event()
    updated = b'<anime-list><anime anidbid="1" tvdbid="3"/></anime-list>'

    def chunks(**kwargs):
        yield updated[:20]
        partial.set()
        if not finish.wait(5):
            raise RuntimeError('Download test timed out')
        yield updated[20:]

    response.iter_content.side_effect = chunks
    with ThreadPoolExecutor(max_workers=1) as executor:
        download = executor.submit(file_info.get_anime_list_xml, str(path))
        try:
            assert partial.wait(5)
            assert path.read_bytes() == MAPPING
            # Bypass only the in-memory TTL cache to inspect each on-disk version.
            root = file_info.read_xml_into_etree.__wrapped__(str(path), is_mapping=True)
            assert root.find('anime').get('tvdbid') == '2'
        finally:
            finish.set()
        assert download.result(timeout=5) is True

    root = file_info.read_xml_into_etree.__wrapped__(str(path), is_mapping=True)
    assert root.find('anime').get('tvdbid') == '3'
    assert path.read_bytes() == updated
    assert list(tmp_path.glob('*.tmp')) == []
