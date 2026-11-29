"""Schedule candidate SQL preserves grouping, indexers and timezone boundaries."""
import itertools
import sqlite3
from datetime import date
from types import SimpleNamespace

from medusa.common import ARCHIVED, DOWNLOADED, IGNORED, SNATCHED, SNATCHED_BEST, SNATCHED_PROPER, UNAIRED, WANTED
from medusa.show.coming_episodes import select_schedule_candidates

import pytest


@pytest.fixture
def schedule_database():
    """Create interleaved indexers, paused shows, status/date bounds and specials."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, season INTEGER, episode INTEGER, '
                       'airdate INTEGER, status INTEGER, description TEXT, name TEXT)')
    connection.execute('CREATE TABLE tv_shows (indexer INTEGER, indexer_id INTEGER, airs TEXT, imdb_id TEXT, '
                       'network TEXT, paused INTEGER, quality INTEGER, runtime INTEGER, show_name TEXT, status TEXT)')
    today = date.today().toordinal()
    shows = [(1, 83, 0, range(-10, 16)), (3, 83, 0, (8, 9, 10)),
             (3, 84, 1, range(-10, 16)), (3, 85, 0, (-1, 7, 9)), (3, 86, None, (0,))]
    for indexer, showid, paused, offsets in shows:
        connection.execute('INSERT INTO tv_shows VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (indexer, showid, '20:00', '', f'Network {indexer}', paused, 1, 60, f'Show {showid}', 'Continuing'))
        for number, (offset, status, season) in enumerate(itertools.product(offsets, range(14), (0, 1))):
            connection.execute('INSERT INTO tv_episodes VALUES (?,?,?,?,?,?,?,?)',
                               (indexer, showid, season, number + 1, today + offset, status, 'Plot', f'Episode {number}'))
    calls = []

    def select(query, args=None):
        rows = [dict(row) for row in connection.execute(query, args or [])]
        calls.append((query, len(rows)))
        return rows

    yield SimpleNamespace(connection=connection, select=select, calls=calls, today=today)
    connection.close()


def reference_candidates(database):
    """Model the old candidate rules with the required compound indexer joins."""
    rows = [dict(row) for row in database.connection.execute(
        'SELECT e.*, s.paused FROM tv_episodes e JOIN tv_shows s ON e.indexer=s.indexer AND e.showid=s.indexer_id')]
    today = database.today
    excluded = (DOWNLOADED, SNATCHED, SNATCHED_BEST, SNATCHED_PROPER, ARCHIVED, IGNORED)
    week = [row for row in rows if row['season'] and today <= row['airdate'] < today + 7 and row['status'] not in excluded]
    done = {(row['indexer'], row['showid']) for row in week}
    future = {}
    for row in rows:
        if row['season'] and row['airdate'] >= today + 7:
            key = row['indexer'], row['showid']
            future[key] = min(future.get(key, row['airdate']), row['airdate'])
    later = [row for row in rows if row['season'] and (row['indexer'], row['showid']) not in done
             and row['airdate'] == future.get((row['indexer'], row['showid'])) and row['status'] not in excluded[:4]]
    missed = [row for row in rows if row['season'] and today - 7 <= row['airdate'] < today
              and row['status'] in (WANTED, UNAIRED)]
    return week + later + missed


def identities(rows):
    """Compare identities in display order."""
    return [(row['indexer'], row['showid'], row['season'], row['episode']) for row in rows]


def category(ordinal, today):
    """Apply the existing display-date category boundaries."""
    return 'missed' if ordinal < today else 'today' if ordinal == today else 'soon' if ordinal < today + 7 else 'later'


@pytest.mark.parametrize('categories', [
    list(items) for size in range(1, 5)
    for items in itertools.combinations(('missed', 'today', 'soon', 'later'), size)
])
@pytest.mark.parametrize('paused', [False, True])
def test_schedule_candidate_filters_preserve_timezone_boundaries(schedule_database, categories, paused):
    """All category combinations retain rows shifting across midnight by two days."""
    database = schedule_database
    rows = select_schedule_candidates(database, categories, True, paused, database.today, database.today + 7, database.today - 7)
    original = reference_candidates(database)
    for shift in range(-2, 3):
        expected = [row for row in original if (paused or not row['paused'])
                    and category(row['airdate'] + shift, database.today) in categories]
        actual = [row for row in rows if category(row['airdate'] + shift, database.today) in categories]
        assert identities(actual) == identities(expected)
    assert all(row['network'] == f'Network {row["indexer"]}' for row in rows)


def test_schedule_only_hydrates_relevant_categories_and_keeps_calendar_contract(schedule_database):
    """Today skips the later query; ungrouped calendar calls retain every category."""
    database = schedule_database
    rows = select_schedule_candidates(database, ['today'], True, False, database.today, database.today + 7, database.today - 7)
    assert len(database.calls) == 2
    assert len(rows) < len(reference_candidates(database)) / 2
    database.calls.clear()
    calendar = select_schedule_candidates(database, ['today'], False, False,
                                          database.today, database.today + 7, database.today - 7)
    assert identities(calendar) == identities(reference_candidates(database))
    assert any(row['paused'] for row in calendar)
    assert len(database.calls) == 3
    # A weekly episode for indexer 1 must not suppress indexer 3's next date.
    assert any(row['indexer'] == 3 and row['showid'] == 83 for row in calendar)


def test_schedule_empty_or_invalid_categories_do_not_query(schedule_database):
    """No display categories means no useful candidate rows."""
    for categories in ([], ['invalid']):
        assert select_schedule_candidates(schedule_database, categories, True, True, 10, 17, 3) == []
    assert schedule_database.calls == []


@pytest.mark.parametrize('indexed', [False, True])
@pytest.mark.parametrize('categories', [['soon'], ['today', 'soon'], ['later'], ['soon', 'later']])
def test_next_dates_retain_padding_and_distant_calendar_episodes(schedule_database, indexed, categories):
    """Bounded next-date selection keeps padded rows and leaves calendars unbounded."""
    database = schedule_database
    database.connection.execute("INSERT INTO tv_shows VALUES (3,100,'20:00','','Network 3',0,1,60,'Distant','Continuing')")
    database.connection.execute("INSERT INTO tv_episodes VALUES (3,100,1,1,?,3,'','Distant')", [database.today + 500])
    if indexed:
        database.connection.execute('CREATE INDEX idx_schedule_airdate ON tv_episodes(airdate,indexer,showid) WHERE season != 0')
    original = reference_candidates(database)
    for grouped in (False, True):
        rows = select_schedule_candidates(database, categories, grouped, True,
                                          database.today, database.today + 7, database.today - 7)
        for shift in range(-2, 3):
            def visible(row, grouped=grouped, shift=shift):
                return not grouped or category(row['airdate'] + shift, database.today) in categories
            assert identities(list(filter(visible, rows))) == identities(list(filter(visible, original)))
