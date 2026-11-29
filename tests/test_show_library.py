"""Live library indexes preserve list behavior and follow edits and membership."""
from copy import copy
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import app
from medusa.show.library import ShowList
from medusa.show.show import Show
from medusa.tv.series import Series

import pytest


@pytest.fixture
def library(monkeypatch):
    """Exercise real Series setters without database or metadata requests."""
    monkeypatch.setattr(app, 'showList', ShowList())
    monkeypatch.setattr(app, 'QUALITY_DEFAULT', 1)
    monkeypatch.setattr(app, 'SUBTITLES_DEFAULT', 0)
    monkeypatch.setattr(Series, '_load_from_db', Mock())
    shows = [Series(1, number) for number in range(1, 4)]
    app.showList.extend(shows)
    return app.showList


def find(identifier, indexer=1):
    """Use the public lookup, including its indexer normalization."""
    return Show.find_by_id(app.showList, indexer, identifier)


def test_live_lookup_reuses_index_and_follows_identity_edits(library):
    """Warm reads reuse the index and in-place identity edits invalidate it."""
    show = library[0]
    assert find(1) is show
    index = library._index
    assert find(1, 'tvdb') is show
    assert library._index is index
    show.indexerid = 99
    assert find(1) is None
    assert find(99) is show
    show.indexer = 3
    assert find(99) is None
    assert find(99, 3) is show


@pytest.mark.parametrize('mutate', [
    lambda rows: rows.append(copy(rows[0])),
    lambda rows: rows.extend([copy(rows[0])]),
    lambda rows: rows.insert(1, copy(rows[0])),
    lambda rows: rows.remove(rows[0]),
    lambda rows: rows.pop(),
    lambda rows: rows.clear(),
    lambda rows: rows.__setitem__(0, copy(rows[1])),
    lambda rows: rows.__setitem__(slice(0, 2), [copy(rows[2]), copy(rows[2])]),
    lambda rows: rows.__delitem__(slice(0, 2)),
    lambda rows: rows.__iadd__([copy(rows[0])]),
    lambda rows: rows.__imul__(2),
    lambda rows: rows.reverse(),
    lambda rows: rows.sort(key=lambda show: show.indexerid, reverse=True),
])
def test_all_list_mutations_preserve_lookup_semantics(library, mutate):
    """Including duplicates, same-length replacements and in-place operators."""
    find(1)
    before = library.token
    mutate(library)
    assert library.token != before
    for identifier in range(1, 4):
        matches = [show for show in library if show.indexerid == identifier]
        assert find(identifier) is (matches[0] if len(matches) == 1 else None)


def test_partial_iterator_failure_invalidates_membership(library):
    """Failed list.extend may still append elements before raising."""
    find(1)

    def values():
        yield copy(library[0])
        raise ValueError('broken iterator')

    with pytest.raises(ValueError, match='broken iterator'):
        library.extend(values())
    assert find(1) is None
    library.pop()
    assert find(1) is library[0]


def test_removed_and_unrelated_objects_do_not_change_revision(library):
    """Do not keep removed objects subscribed to the current library."""
    removed = library.pop()
    token = library.token
    removed.name = 'Gone'
    Series(3, 99).name = 'Not added'
    assert library.token == token
    library[0].paused = 1
    assert library.token != token


def test_untracked_and_arbitrary_lists_keep_scan_behavior(library, monkeypatch):
    """Foreign mutable objects and non-application collections cannot go stale."""
    plain = list(library)
    library[0].indexerid = 44
    assert Show.find_by_id(plain, 1, 44) is library[0]
    foreign = SimpleNamespace(indexer=1, indexerid=1)
    monkeypatch.setattr(app, 'showList', ShowList([foreign]))
    assert app.showList.token is None
    assert find(1) is foreign
    foreign.indexerid = 77
    assert find(1) is None
    assert find(77) is foreign


def test_collection_copy_has_independent_generation_and_membership(library):
    """Copy only list data; locks and retained indexes belong to each list."""
    find(1)
    duplicate = copy(library)
    assert duplicate == library
    assert duplicate.token != library.token
    duplicate.clear()
    assert len(library) == 3
    assert find(1) is library[0]


def test_statistics_context_does_not_scan_tracked_library(library, monkeypatch):
    """Repeated validation has constant cost and no per-show tuple allocations."""
    from medusa.show.statistics_cache import statistics_context

    before = statistics_context(700000)
    monkeypatch.setattr(ShowList, '__iter__', Mock(side_effect=AssertionError('cache hit scanned shows')))
    assert statistics_context(700000) == before
    assert statistics_context(700001) != before


def test_statistics_snapshot_tracks_unsaved_edits_and_library_replacement(library, monkeypatch):
    """Relevant field edits, membership and generation changes refresh snapshots."""
    from medusa.show.statistics_cache import StatisticsCache, statistics_context

    cache = StatisticsCache()
    database = SimpleNamespace(change_token=1)
    loads = []

    def read():
        return cache.get(database, lambda: statistics_context(700000), lambda: loads.append(True) or {'count': len(loads)})

    assert read() == read() == {'count': 1}
    for field, value in [('paused', 1), ('status', 'Ended'), ('airs', '21:00'),
                         ('network', 'Other'), ('indexerid', 99), ('indexer', 3)]:
        before = len(loads)
        setattr(library[0], field, value)
        assert read() == read() == {'count': before + 1}
    library[:] = list(reversed(library))
    before = read()
    monkeypatch.setattr(app, 'showList', ShowList(library))
    assert read()['count'] == before['count'] + 1


def test_cached_pages_are_bounded_and_invalidate_on_edits_and_order(library):
    """Reuse views across pages while preserving stable ordering and filtering."""
    library[0].name, library[1].name, library[2].name = 'Zulu', 'Alpha', 'Alpha'
    def page(start=0):
        return library.page([('name', False)], None, start, 1, False)
    assert page()[0] == (library[1],)
    cached = next(iter(library._ordered.values()))
    assert page(1)[0] == (library[2],)
    assert next(iter(library._ordered.values())) is cached
    library.reverse()
    assert page()[0] == (library[0],)  # Equal titles keep library order.
    library[2].name = 'Aardvark'
    assert page()[0] == (library[2],)
    library[2].paused = 1
    assert library.page([('name', False)], False, 0, 1, False)[1] == 2
    for field in ['name', 'network', 'lang', 'indexer', 'status', 'classification']:
        library.page([(field, False)], None, 0, 1, False)
    assert len(library._ordered) == 4
    assert library.page([('name', False)], None, 0, 1000, False) is None


def test_title_setting_changes_get_distinct_cached_views(library, monkeypatch):
    """The global title/year setting changes sort keys without editing shows."""
    for show, year in zip(library, [2005, 2000, 2010], strict=True):
        show.name, show.start_year = 'Same', year
    monkeypatch.setattr(app, 'ADD_TITLE_WITH_YEAR', False)
    assert library.page([('title', False)], None, 0, 1, False)[0] == (library[0],)
    monkeypatch.setattr(app, 'ADD_TITLE_WITH_YEAR', True)
    assert library.page([('title', False)], None, 0, 1, True)[0] == (library[1],)
    library[0].start_year = 1990
    assert library.page([('title', False)], None, 0, 1, True)[0] == (library[0],)


@pytest.mark.parametrize('identifier', [[1], {'id': 1}])
def test_unhashable_lookup_arguments_preserve_scan_behavior(library, identifier):
    """Invalid identifiers previously returned no match rather than raising."""
    assert Show.find_by_id(list(library), 1, identifier) is None
    assert find(identifier) is None
