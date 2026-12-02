"""Date serialization reads each ordinal once and skips duplicate broadcast dates."""
import datetime
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

from medusa import db, network_timezones
from medusa.tv.series import Series

import pytest


@pytest.mark.parametrize('prefix', ['prev', 'next'])
def test_cached_airdate_reads_ordinal_once(monkeypatch, prefix):
    """Avoid a second SQL-backed property access when converting an ordinal."""
    show = Mock(airs='20:00', network='Example')
    ordinal = PropertyMock(return_value=datetime.date.today().toordinal())
    setattr(type(show), prefix + '_aired', ordinal)
    instant = datetime.datetime.now(datetime.timezone.utc)
    parse = Mock(return_value=instant)
    monkeypatch.setattr(network_timezones, 'parse_date_time', parse)
    assert getattr(Series, '_' + prefix + '_airdate')(show) == instant
    ordinal.assert_called_once_with()
    parse.assert_called_once_with(ordinal.return_value, '20:00', 'Example')


def test_next_episode_fetches_distinct_dates_and_keeps_airtime_filter(monkeypatch):
    """Episodes sharing an air date need one comparison against the current time."""
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.execute('CREATE TABLE tv_episodes (indexer,showid,season,airdate)')
    today = datetime.date.today()
    yesterday = today - datetime.timedelta(days=1)
    tomorrow = today + datetime.timedelta(days=1)
    connection.executemany('INSERT INTO tv_episodes VALUES (3,83,1,?)',
                           [(date.toordinal(),) for date in [yesterday, tomorrow] for _ in range(50)])
    selected = []

    def select(query, args):
        rows = [dict(row) for row in connection.execute(query, args)]
        selected.extend(rows)
        return rows

    monkeypatch.setattr(db, 'DBConnection', lambda: SimpleNamespace(select=select))
    monkeypatch.setattr(network_timezones, 'parse_date_time',
                        lambda ordinal, *_: datetime.datetime.combine(datetime.date.fromordinal(ordinal),
                                                                     datetime.time(), datetime.timezone.utc))
    show = SimpleNamespace(indexer=3, series_id=83, name='Example', airs='00:00', network='Example', _next_aired=0)
    try:
        assert Series.next_episode(show) == tomorrow.toordinal()
        assert selected == [{'airdate': yesterday.toordinal()}, {'airdate': tomorrow.toordinal()}]
    finally:
        connection.close()
