"""Folder-size caching preserves filesystem semantics and bounded freshness."""
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import helpers
from medusa.media import folder_size
from medusa.media.folder_size import FolderSizeCache, invalidates_folder_size

import pytest


def test_sizes_include_sidecars_and_refresh_external_edits(tmp_path, monkeypatch):
    """Count actual files once, including sidecars, and expire external edits."""
    now = [10]
    monkeypatch.setattr(folder_size, 'monotonic', lambda: now[0])
    cache = FolderSizeCache()
    season = tmp_path / 'season'
    season.mkdir()
    media = season / 'episode.mkv'
    media.write_bytes(b'12345')
    (season / 'episode.nfo').write_bytes(b'abc')
    loader = Mock(wraps=helpers.get_size)
    assert cache.get(str(tmp_path), loader) == 8
    media.write_bytes(b'1234567890')
    assert cache.get(str(tmp_path), loader) == 8
    assert loader.call_count == 1
    now[0] += 30
    assert cache.get(str(tmp_path), loader) == 13
    assert loader.call_count == 2


def test_missing_empty_and_changed_paths_are_independent(tmp_path):
    """Preserve the -1 missing-folder sentinel and distinguish empty paths from cwd."""
    cache = FolderSizeCache()
    assert cache.get('', helpers.get_size) == -1
    assert cache.get(str(tmp_path / 'missing'), helpers.get_size) == -1
    assert cache.get(str(tmp_path), helpers.get_size) == 0


def test_explicit_invalidation_discards_inflight_result(tmp_path):
    """A scan started before a file mutation must not poison the next read."""
    cache = FolderSizeCache()
    entered, release = threading.Event(), threading.Event()

    def scan(path):
        entered.set()
        assert release.wait(2)
        return 10

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(cache.get, str(tmp_path), scan)
        assert entered.wait(2)
        cache.invalidate(str(tmp_path))
        release.set()
        assert first.result(timeout=2) == 10
    assert cache.get(str(tmp_path), lambda _: 20) == 20


def test_simultaneous_requests_share_one_scan(tmp_path):
    """Do not multiply expensive walks when multiple users request the same show."""
    cache = FolderSizeCache()
    entered, release = threading.Event(), threading.Event()

    def scan(path):
        entered.set()
        assert release.wait(2)
        return 7

    loader = Mock(side_effect=scan)
    with ThreadPoolExecutor(max_workers=4) as executor:
        requests = [executor.submit(cache.get, str(tmp_path), loader) for _ in range(4)]
        assert entered.wait(2)
        release.set()
        assert [request.result(timeout=2) for request in requests] == [7] * 4
    assert loader.call_count == 1


def test_cache_is_bounded_and_errors_are_not_cached():
    """Visited paths cannot accumulate forever and a failed walk can be retried."""
    cache = FolderSizeCache(capacity=2)
    for path in ('one', 'two', 'three'):
        cache.get(path, lambda _: 1)
    assert len(cache._values) == 2
    assert cache.get('one', lambda _: 2) == 2
    with pytest.raises(OSError):
        cache.get('error', Mock(side_effect=OSError('unavailable')))
    assert not cache._inflight
    assert cache.get('error', lambda _: 3) == 3


def test_mutations_invalidate_old_and_new_locations_even_on_failure(monkeypatch):
    """Partial moves and metadata failures still invalidate both affected folders."""
    cache = FolderSizeCache()
    monkeypatch.setattr(folder_size, 'folder_sizes', cache)
    series = SimpleNamespace(location='old')
    episode = SimpleNamespace(series=series)
    cache.get('old', lambda _: 1)
    cache.get('new', lambda _: 2)

    @invalidates_folder_size
    def move(item):
        assert cache.get('old', lambda _: 3) == 3
        item.series.location = 'new'
        raise OSError('partial move')

    with pytest.raises(OSError):
        move(episode)
    assert cache.get('old', lambda _: 4) == 4
    assert cache.get('new', lambda _: 5) == 5


def test_series_size_cache_is_invalidated_by_episode_metadata(tmp_path, create_tvshow, monkeypatch):
    """Actual metadata generation makes a freshly cached folder total immediately stale."""
    from medusa import app
    from medusa.tv.episode import Episode
    series = create_tvshow(indexer=3, indexerid=712)
    series._location = str(tmp_path)
    (tmp_path / 'episode.mkv').write_bytes(b'12345')
    episode = Episode(series, 1, 1, initialize=False)
    monkeypatch.setattr(episode, 'check_for_meta_files', lambda: False)
    provider = SimpleNamespace(
        create_episode_metadata=lambda item: (tmp_path / 'episode.nfo').write_bytes(b'abc'),
        create_episode_thumb=lambda item: False,
    )
    monkeypatch.setattr(app, 'metadata_provider_dict', {'fixture': provider})
    assert series.folder_size == 5
    episode.create_meta_files()
    assert series.folder_size == 8


def test_series_location_changes_invalidate_previous_folder(tmp_path, create_tvshow, monkeypatch):
    """Moving a series invalidates its old path even if another series shares it."""
    from medusa import app
    series = create_tvshow(indexer=3, indexerid=713)
    series._location = str(tmp_path)
    assert series.folder_size == 0
    (tmp_path / 'added.nfo').write_bytes(b'abc')
    new = tmp_path / 'new'
    new.mkdir()
    monkeypatch.setattr(app, 'ADD_SHOWS_WO_DIR', True)
    series.location = str(new)
    assert series.folder_size == 0
    series._location = str(tmp_path)
    assert series.folder_size == 3
