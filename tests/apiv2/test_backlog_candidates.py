"""Backlog reads discard impossible rows while retaining quality/timezone rules."""
import itertools
import sqlite3
from datetime import date, timedelta
from types import SimpleNamespace

from medusa.common import Overview, Quality, statusStrings
from medusa.server.api.v2.internal import select_backlog_candidates
from medusa.tv.series import Series

import pytest


@pytest.fixture
def backlog_database():
    """Create statuses, qualities, manual overrides, dates and indexer collisions."""
    connection = sqlite3.connect(':memory:', check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE tv_episodes (indexer INTEGER, showid INTEGER, status INTEGER, quality INTEGER, '
                       'season INTEGER, episode INTEGER, name TEXT, airdate INTEGER, manually_searched INTEGER)')
    today = date.today().toordinal()
    air_dates = (1, date(1960, 1, 1).toordinal(), today - 40, today - 5, today - 3, today - 1, today, today + 1)
    values = itertools.product((1, 3), statusStrings, (Quality.SDTV, Quality.HDTV, Quality.FULLHDTV), (False, True), air_dates)
    connection.executemany('INSERT INTO tv_episodes VALUES (?,?,?,?,?,?,?,?,?)',
                           [(indexer, 83, status, quality, 1, number, f'Episode {number}', airdate, manual)
                            for number, (indexer, status, quality, manual, airdate) in enumerate(values, 1)])
    calls = []

    def select(query, params=None):
        rows = [dict(row) for row in connection.execute(query, params or [])]
        calls.append((query, len(rows)))
        return rows

    yield SimpleNamespace(connection=connection, select=select, calls=calls, today=today)
    connection.close()


@pytest.mark.parametrize('categories', [[Overview.WANTED], [Overview.QUAL], [Overview.WANTED, Overview.QUAL]])
@pytest.mark.parametrize('period', [None, timedelta(days=1), timedelta(days=30)])
@pytest.mark.parametrize('network', ['', 'Network'])
@pytest.mark.parametrize('preferred', [[], [Quality.FULLHDTV]])
def test_backlog_candidates_preserve_quality_and_date_rules(backlog_database, categories, period, network, preferred):
    """Wanted manual overrides survive; quality upgrades retain Python policy."""
    database = backlog_database
    show = SimpleNamespace(indexer=3, series_id=83, network=network, current_qualities=([Quality.HDTV], preferred))
    original = database.select('SELECT * FROM tv_episodes WHERE indexer=3 AND showid=83 ORDER BY season DESC, episode DESC')
    candidates = select_backlog_candidates(database, show, categories, period)

    def eligible(rows, shift):
        result = []
        for row in rows:
            overview = Series.get_overview(show, row['status'], row['quality'], backlog_mode=True,
                                           manually_searched=row['manually_searched'])
            if overview not in categories or row['airdate'] == 1:
                continue
            if period and (network or row['airdate'] >= date(1970, 1, 1).toordinal()):
                if row['airdate'] + shift < database.today - period.days:
                    continue
            result.append(row['episode'])
        return result

    for shift in range(-2, 3):
        assert eligible(candidates, shift) == eligible(original, shift)
    assert len(candidates) < len(original) / 2
    assert database.calls[-1][1] == len(candidates)


def test_backlog_candidate_filter_keeps_show_and_episode_identity(backlog_database):
    """Nullable seasons are excluded, while specials keep existing eligibility."""
    database = backlog_database
    database.connection.execute("INSERT INTO tv_episodes VALUES (3,83,3,1,NULL,9001,'Null',?,0)", (database.today,))
    database.connection.execute("INSERT INTO tv_episodes VALUES (3,83,3,1,0,9002,'Special',?,1)", (database.today,))
    show = SimpleNamespace(indexer=3, series_id=83, network='')
    rows = select_backlog_candidates(database, show, [Overview.WANTED], None)
    assert rows[-1]['episode'] == 9002
    assert not any(row['episode'] == 9001 for row in rows)


@pytest.mark.gen_test
async def test_backlog_api_retains_categories_counts_and_manual_wanted(backlog_database, monkeypatch, perf_client, create_url, auth_headers):
    """Exercise the HTTP response with real SQL and the real quality policy."""
    from types import MethodType

    from medusa import app, db
    from medusa.tv.series import SeriesIdentifier

    show = SimpleNamespace(indexer=3, series_id=83, network='', airs='20:00', paused=False, name='Fixture show',
                           identifier=SeriesIdentifier.from_slug('tvmaze83'), quality=Quality.HDTV,
                           current_qualities=([Quality.HDTV], [Quality.FULLHDTV]))
    show.get_overview = MethodType(Series.get_overview, show)
    monkeypatch.setattr(app, 'showList', [show, SimpleNamespace(paused=True)])
    monkeypatch.setattr(db, 'DBConnection', lambda: backlog_database)
    response = await perf_client.get(create_url('/internal/getEpisodeBacklog', status='all', period='all'), **auth_headers)
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]['slug'] == 'tvmaze83'
    episodes = payload[0]['episodes']
    assert any(row['status'] == 3 and row['manuallySearched'] for row in episodes)
    assert all(row['status'] == 3 or not row['manuallySearched'] for row in episodes)
    assert payload[0]['episodeCount']['wanted'] == sum(row['status'] == 3 for row in episodes)
    assert payload[0]['episodeCount']['allowed'] == sum(row['status'] != 3 for row in episodes)
    assert any(row['airdate'] == '' for row in episodes)
    assert len(backlog_database.calls) == 1
