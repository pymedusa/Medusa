"""Full local refresh with real episodes, sidecars and isolated SQLite."""
import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app, db
from medusa.common import DOWNLOADED, Quality
from medusa.metadata.generic import GenericMetadata
from medusa.tv import series as series_module
from medusa.tv.episode import Episode
from tests.test_episode_write_batching import Database

import pytest


@pytest.fixture
def file_library(tmp_path, create_tvshow, monkeypatch, request):
    database = Database()
    original_mass_action = database.mass_action
    database.mass_action = lambda statements: original_mass_action([query for query in statements if query])
    monkeypatch.setattr(db, 'DBConnection', lambda: database)
    monkeypatch.setattr(app, 'CREATE_MISSING_SHOW_DIRS', False)
    monkeypatch.setattr(app, 'SKIP_REMOVED_FILES', False)
    monkeypatch.setattr(app, 'SUBTITLES_MULTI', True)
    monkeypatch.setattr('medusa.tv.episode.ws.Message', Mock())
    monkeypatch.setattr(Episode, 'to_json', lambda self: {})
    show = create_tvshow(indexer=3, indexerid=83, name='Example')
    show._location = str(tmp_path)
    show.anime = False
    show.subtitles = False
    episodes = []
    for number in range(1, getattr(request, 'param', 20) + 1):
        folder = tmp_path / f'Season {1 + (number - 1) // 5:02}'
        folder.mkdir(exist_ok=True)
        path = folder / f'Example.S01E{number:02}.mkv'
        path.write_bytes(b'media')
        for extension in ('.nfo', '.tbn', '.srt'):
            path.with_suffix(extension).write_text('sidecar')
        episode = show.get_episode(1, number, initialize=False)
        episode.location = str(path)
        episode.status = DOWNLOADED
        episode.quality = Quality.SDTV
        episode.hasnfo = episode.hastbn = True
        episodes.append(episode)
    Episode.save_many(episodes)
    database.batches.clear()
    database.reads.clear()
    provider = GenericMetadata(episode_metadata=True, episode_thumbnails=True)
    provider.has_episode_metadata = Mock(side_effect=lambda ep: os.path.isfile(Path(ep.location).with_suffix('.nfo')))
    provider.has_episode_thumb = Mock(side_effect=lambda ep: os.path.isfile(Path(ep.location).with_suffix('.tbn')))
    provider.write_ep_file = Mock(return_value=False)
    provider.save_thumbnail = Mock(return_value=False)
    monkeypatch.setattr(app, 'metadata_provider_dict', {'fixture': provider})
    # Fix episode identification to isolate file/database work from external indexers.
    parser = Mock()
    parser.parse.side_effect = lambda path: SimpleNamespace(
        episode_numbers=[int(re.search(r'E([0-9]+)', path).group(1))], season_number=1, release_group=None)
    monkeypatch.setattr(series_module, 'NameParser', lambda **kwargs: parser)
    monkeypatch.setattr(series_module, 'invalidate_local_file_inventory', Mock())
    yield SimpleNamespace(show=show, episodes=episodes, database=database, provider=provider)
    database.connection.close()


def test_full_unchanged_refresh_preserves_files_and_avoids_writes(file_library):
    lib = file_library
    lib.show.refresh_dir()
    assert len(list(Path(lib.show.location).rglob('*.mkv'))) == 20
    assert all(ep.hasnfo and ep.hastbn for ep in lib.episodes)
    assert lib.database.batches == []
    # Provider existence check before creation, then final flag reconciliation.
    assert lib.provider.has_episode_metadata.call_count == 40
    assert lib.provider.has_episode_thumb.call_count == 40
    lib.provider.write_ep_file.assert_not_called()
    lib.provider.save_thumbnail.assert_not_called()


def test_full_refresh_detects_removed_sidecar_and_in_place_growth(file_library):
    lib = file_library
    episode = lib.episodes[0]
    Path(episode.location).with_suffix('.nfo').unlink()
    Path(episode.location).write_bytes(b'longer media')
    lib.show.refresh_dir()
    assert not episode.hasnfo and episode.hastbn
    assert episode.file_size == 12
    row = lib.database.connection.execute('SELECT file_size, hasnfo FROM tv_episodes WHERE episode = 1').fetchone()
    assert tuple(row) == (12, 0)


def test_multi_episode_file_updates_related_metadata_flags(file_library, monkeypatch):
    lib = file_library
    root, related = lib.episodes[:2]
    Path(root.location).with_suffix('.nfo').unlink()
    parser = Mock()
    parser.parse.return_value = SimpleNamespace(episode_numbers=[1, 2], season_number=1, release_group=None)
    monkeypatch.setattr(series_module, 'NameParser', lambda **kwargs: parser)
    assert lib.show.make_ep_from_file(root.location) is root
    assert related in root.related_episodes
    assert not root.hasnfo and not related.hasnfo
    assert root.hastbn and related.hastbn


@pytest.mark.parametrize('file_library', [201], indirect=True)
def test_release_name_updates_are_written_in_bounded_batches(file_library, monkeypatch):
    lib = file_library
    parser = Mock()
    parser.parse.side_effect = lambda path: SimpleNamespace(
        episode_numbers=[int(re.search(r'E([0-9]+)', path).group(1))], season_number=1, release_group='Group')
    monkeypatch.setattr(series_module, 'NameParser', lambda **kwargs: parser)
    lib.show.refresh_dir()
    assert [len(batch) for batch in lib.database.batches] == [100, 100, 1]
    assert lib.database.connection.execute("SELECT COUNT(*) FROM tv_episodes WHERE release_name != ''").fetchone()[0] == 201
