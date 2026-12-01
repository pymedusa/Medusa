# coding=utf-8
"""Exercise AniDB lookups when optional DBM storage fails (#11986)."""

import errno
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from dogpile import lock as dogpile_lock
from dogpile.cache import region as dogpile_region
from dogpile.cache.api import NO_VALUE
from dogpile.cache.backends.file import DBMBackend

from medusa import app, cache
from medusa.helper.exceptions import AnidbAdbaConnectionException
from medusa.helpers import anidb

from mock import Mock

import pytest


@pytest.fixture
def configure_anidb(tmp_path, monkeypatch):
    """Configure the region captured by the real AniDB function decorators."""
    region = anidb.anidb_cache
    monkeypatch.setattr(region, '__dict__', region.__dict__.copy())
    monkeypatch.setattr(cache, 'anidb_cache', region)
    monkeypatch.setattr(cache, 'log', Mock())
    monkeypatch.setattr(app, 'CACHE_DIR', str(tmp_path))
    filename = tmp_path / 'anidb.dbm'

    def configure():
        cache._configure_persistent_cache(region, str(filename), timedelta(days=3), replace=True)
        return region

    return filename, configure


@pytest.fixture
def anime_lookup(monkeypatch):
    """Supply AniDB results without network access."""
    monkeypatch.setattr(anidb, 'set_up_anidb_connection', Mock(return_value=True))
    anime = Mock()
    anime.get_groups.return_value = ['Example Fansubs']
    monkeypatch.setattr(anidb.adba, 'Anime', Mock(return_value=anime))
    return anime.get_groups


def test_corrupt_cache_does_not_block_release_groups(configure_anidb, anime_lookup):
    """An unreadable DBM must leave its file intact and cache the fresh result in memory."""
    filename, configure = configure_anidb
    original = b'unrecognized DBM contents'
    filename.write_bytes(original)
    region = configure()

    assert anidb.get_release_groups_for_anime('Example Anime') == ['Example Fansubs']
    assert anidb.get_release_groups_for_anime('Example Anime') == ['Example Fansubs']
    anime_lookup.assert_called_once()
    cache.log.warning.assert_called_once()
    assert filename.read_bytes() == original
    assert region.expiration_time == 3 * 86400
    assert not filename.with_name('anidb.dbm.sqlite').exists()


def test_failed_write_keeps_result_without_repeating_lookup(configure_anidb, anime_lookup, monkeypatch):
    """A cache write failure must not discard or fetch the successful AniDB response again."""
    _, configure = configure_anidb
    region = configure()
    write = Mock(side_effect=OSError(errno.ENOTTY, 'Not a tty'))
    monkeypatch.setattr(DBMBackend, 'set_serialized', write)

    assert anidb.get_release_groups_for_anime('Example Anime') == ['Example Fansubs']
    assert anidb.get_release_groups_for_anime('Example Anime') == ['Example Fansubs']
    anime_lookup.assert_called_once()
    write.assert_called_once()
    cache.log.warning.assert_called_once()
    assert region.expiration_time == 3 * 86400


def test_reported_read_error_uses_memory_until_reconfigured(configure_anidb, monkeypatch):
    """Do not repeatedly read failed storage or flood the log for each lookup."""
    _, configure = configure_anidb
    region = configure()
    read = Mock(side_effect=OSError(errno.ENOTTY, 'Not a tty'))
    with monkeypatch.context() as patch:
        patch.setattr(DBMBackend, 'get_serialized', read)
        assert region.get('first') is NO_VALUE
        region.set('first', ['cached'])
        assert region.get('first') == ['cached']
        assert region.get('second') is NO_VALUE
    read.assert_called_once()
    cache.log.warning.assert_called_once()

    configure()
    assert region.get('first') is NO_VALUE
    region.set('durable', ['saved'])
    configure()
    assert region.get('durable') == ['saved']


def test_short_group_names_recover(configure_anidb, monkeypatch):
    """The other AniDB cached lookup must also survive a corrupt DBM."""
    filename, configure = configure_anidb
    filename.write_bytes(b'broken cache')
    configure()
    connection = Mock()
    connection.group.return_value.datalines = [{'shortname': 'EF'}]
    monkeypatch.setattr(app, 'ADBA_CONNECTION', connection)
    monkeypatch.setattr(anidb, 'set_up_anidb_connection', Mock(return_value=True))

    assert anidb.short_group_names(['Example Fansubs']) == ['EF']
    assert anidb.short_group_names(['Example Fansubs']) == ['EF']
    connection.group.assert_called_once_with(gname='Example Fansubs')


def test_anidb_errors_still_propagate(configure_anidb, anime_lookup):
    """Storage recovery must not turn an upstream failure into a successful empty result."""
    filename, configure = configure_anidb
    filename.write_bytes(b'broken cache')
    configure()
    anime_lookup.side_effect = OSError('AniDB unavailable')

    with pytest.raises(AnidbAdbaConnectionException, match='AniDB unavailable'):
        anidb.get_release_groups_for_anime('Example Anime')
    anime_lookup.assert_called_once()


def test_memory_fallback_honors_expiration(configure_anidb, monkeypatch):
    """Retain Dogpile expiry semantics after losing persistent storage."""
    filename, configure = configure_anidb
    filename.write_bytes(b'broken cache')
    region = configure()
    creator = Mock(side_effect=['first', 'refreshed'])
    clock = Mock()
    clock.time.return_value = 1000
    monkeypatch.setattr(dogpile_region, 'time', clock)
    monkeypatch.setattr(dogpile_lock, 'time', clock)

    assert region.get_or_create('key', creator) == 'first'
    # Advance a controlled clock instead of relying on platform clock resolution.
    clock.time.return_value += region.expiration_time - 1
    assert region.get_or_create('key', creator) == 'first'
    clock.time.return_value += 2
    assert region.get_or_create('key', creator) == 'refreshed'
    assert creator.call_count == 2


@pytest.mark.parametrize('operation', ['get_serialized_multi', 'set_serialized_multi', 'delete', 'delete_multi'])
def test_batch_and_invalidation_recovery(configure_anidb, monkeypatch, operation):
    """All backend entry points remain usable after a storage failure."""
    _, configure = configure_anidb
    region = configure()
    region.set_multi({'one': 1, 'two': 2})
    # DBM batch reads delegate to get_serialized, unlike batch writes/deletes.
    method = 'get_serialized' if operation == 'get_serialized_multi' else operation
    monkeypatch.setattr(DBMBackend, method, Mock(side_effect=OSError(errno.ENOTTY, 'Not a tty')))
    if operation == 'get_serialized_multi':
        assert region.get_multi(['one', 'two']) == [NO_VALUE, NO_VALUE]
    elif operation == 'set_serialized_multi':
        region.set_multi({'one': 3, 'two': 4})
        assert region.get_multi(['one', 'two']) == [3, 4]
    elif operation == 'delete':
        region.delete('one')
    else:
        region.delete_multi(['one', 'two'])

    region.set_multi({'new': 5, 'other': 6})
    region.delete('new')
    region.delete_multi(['other'])
    assert region.get_multi(['new', 'other']) == [NO_VALUE, NO_VALUE]
    cache.log.warning.assert_called_once()


def test_unrelated_backend_error_is_not_hidden(configure_anidb, monkeypatch):
    """Only DBM/storage errors should activate recovery."""
    _, configure = configure_anidb
    region = configure()
    monkeypatch.setattr(DBMBackend, 'get_serialized', Mock(side_effect=RuntimeError('unexpected bug')))

    with pytest.raises(RuntimeError, match='unexpected bug'):
        region.get('key')
    cache.log.warning.assert_not_called()


def test_initial_creation_failure_uses_memory(configure_anidb, monkeypatch):
    """An unwritable AniDB cache directory must not prevent region initialization."""
    _, configure = configure_anidb
    monkeypatch.setattr(DBMBackend, '_init_dbm_file', Mock(side_effect=PermissionError(errno.EACCES, 'Permission denied')))

    region = configure()
    region.set('key', ['value'])
    assert region.get('key') == ['value']
    cache.log.warning.assert_called_once()


def test_concurrent_lookups_share_one_fallback(configure_anidb, monkeypatch):
    """Concurrent reads must neither reset the fallback nor repeat the same lookup."""
    _, configure = configure_anidb
    region = configure()
    read = Mock(side_effect=OSError(errno.ENOTTY, 'Not a tty'))
    monkeypatch.setattr(DBMBackend, 'get_serialized', read)
    barrier = Barrier(2)
    creator = Mock(return_value=['group'])

    def lookup():
        barrier.wait(timeout=5)
        return region.get_or_create('shared', creator)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(lookup) for _ in range(2)]
        assert [future.result(timeout=5) for future in futures] == [['group'], ['group']]
    read.assert_called_once()
    creator.assert_called_once()
    cache.log.warning.assert_called_once()
