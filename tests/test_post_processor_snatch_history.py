# coding=utf-8
"""A release without a season in its name is processed as the episode it was snatched for."""
from __future__ import unicode_literals

import sqlite3
from collections import OrderedDict

from medusa import db
from medusa.common import DOWNLOADED, SNATCHED, SNATCHED_BEST, SNATCHED_PROPER
from medusa.post_processor import PostProcessor

from mock.mock import Mock

import pytest

SNATCHED_NAME = '[Erai-raws].Tokyo.Revengers:.Santen.Sensou.Hen.-.12.[1080p.DSNP.WEBRip.HEVC.AAC][MultiSub][F8AC1A49]'
FILE_NAME = '[Erai-raws] Tokyo Revengers - Santen Sensou Hen - 12 [1080p DSNP WEBRip HEVC AAC][MultiSub][F8AC1A49].mkv'
INDEXER, SERIES_ID = 1, 393478


class MainDb(object):
    """The part of the main.db that the lookup uses."""

    def __init__(self):
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('CREATE TABLE history (action, date, showid, season, episode, resource, indexer_id)')
        self.connection.execute('CREATE TABLE tv_episodes (showid, indexer, season, episode, status)')

    def snatch(self, season, episode, status=SNATCHED, resource=SNATCHED_NAME, date=20261223154139, action=None):
        self.connection.execute('INSERT INTO history VALUES (?, ?, ?, ?, ?, ?, ?)',
                                [action or status, date, SERIES_ID, season, episode, resource, INDEXER])
        self.connection.execute('INSERT INTO tv_episodes VALUES (?, ?, ?, ?, ?)',
                                [SERIES_ID, INDEXER, season, episode, status])

    def select(self, query, params=None):
        return [dict(row) for row in self.connection.execute(query, params or [])]


@pytest.fixture
def main_db(monkeypatch):
    main_db = MainDb()
    monkeypatch.setattr(db, 'DBConnection', Mock(return_value=main_db))
    return main_db


@pytest.fixture
def lookup():
    processor = PostProcessor.__new__(PostProcessor)
    processor.log = Mock()
    processor.item_resources = OrderedDict([('file name', FILE_NAME), ('folder name', None)])
    series = Mock(indexer=INDEXER, series_id=SERIES_ID)
    series.name = 'Tokyo Revengers'
    return lambda season, episodes: processor._episodes_from_snatch_history(series, season, episodes)


def test_the_snatched_episode_wins_over_the_absolute_number_of_the_name(main_db, lookup):
    main_db.snatch(season=4, episode=12)

    # The name has no season: 'Santen Sensou Hen - 12' is parsed as 1x12.
    assert lookup(1, [12]) == (4, [12])


@pytest.mark.parametrize('status', [SNATCHED, SNATCHED_PROPER, SNATCHED_BEST])
def test_every_snatched_status_counts(main_db, lookup, status):
    main_db.snatch(season=4, episode=12, status=status)

    assert lookup(1, [12]) == (4, [12])


def test_nothing_changes_when_the_name_is_the_snatched_episode(main_db, lookup):
    main_db.snatch(season=4, episode=12)

    assert lookup(4, [12]) is None


def test_a_multi_episode_release_keeps_all_its_episodes(main_db, lookup):
    main_db.snatch(season=4, episode=11)
    main_db.snatch(season=4, episode=12)

    assert lookup(1, [11]) == (4, [11, 12])


def test_a_release_that_was_not_snatched_is_left_to_the_name(main_db, lookup):
    main_db.snatch(season=4, episode=12, resource='[Other-group].Another.Show.-.12.[720p]')

    assert lookup(1, [12]) is None


def test_the_episode_must_still_be_waiting_for_the_download(main_db, lookup):
    # The episode was downloaded already (or snatched again for another release): don't overwrite it
    main_db.snatch(season=4, episode=12, status=DOWNLOADED, action=SNATCHED)

    assert lookup(1, [12]) is None


def test_the_latest_snatch_of_the_release_is_used(main_db, lookup):
    main_db.snatch(season=1, episode=12, date=20261201000000)
    main_db.snatch(season=4, episode=12, date=20261223154139)

    assert lookup(1, [12]) == (4, [12])


def test_no_series_or_names_is_left_alone(main_db):
    processor = PostProcessor.__new__(PostProcessor)
    processor.log = Mock()
    processor.item_resources = OrderedDict([('file name', None)])

    assert processor._episodes_from_snatch_history(None, 1, [12]) is None
    assert processor._episodes_from_snatch_history(Mock(indexer=INDEXER, series_id=SERIES_ID), 1, [12]) is None
