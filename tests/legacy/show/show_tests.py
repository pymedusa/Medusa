# coding=utf-8
# This file is part of Medusa.
#
# Medusa is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Medusa is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Medusa. If not, see <http://www.gnu.org/licenses/>.

"""Test shows."""
from __future__ import unicode_literals

import unittest
from unittest.mock import Mock, patch

from medusa import app
from medusa.common import Quality
from medusa.helper.exceptions import CantFindShowException, MultipleShowObjectsException
from medusa.show.show import Show
from medusa.tv import Series


class ShowTests(unittest.TestCase):
    """Test shows."""

    def test_validate_indexer_id(self):
        """Reject missing shows and return known shows."""
        app.QUALITY_DEFAULT = Quality.FULLHDTV

        app.showList = []

        show123 = TestTVShow(1, 123)
        show789 = TestTVShow(1, 789)
        app.showList = [
            show123,
            show789,
        ]

        for series_id in (None, '', 999):
            with self.assertRaises(CantFindShowException) as raised:
                Show.validate_indexer_id(1, series_id)
            self.assertEqual(raised.exception.args[-1], (1, series_id))

        self.assertIs(Show.validate_indexer_id(1, 789), show789)
        self.assertIs(Show.validate_indexer_id(1, 123), show123)

    def test_validate_indexer_id_reports_duplicate_shows(self):
        """Include the matching IDs in the duplicate-show error."""
        shows = [Mock(indexer=1, indexerid=123), Mock(indexer=1, indexerid=123)]
        with self.assertRaises(MultipleShowObjectsException) as raised:
            Show.find_by_id(shows, 1, 123)
        self.assertEqual(raised.exception.args, ((1, 123),))

        with patch.object(app, 'showList', shows):
            for indexer in (1, '1', 'tvdb'):
                with self.subTest(indexer=indexer):
                    with self.assertRaises(MultipleShowObjectsException) as raised:
                        Show.validate_indexer_id(indexer, 123)
                    self.assertEqual(raised.exception.args, ((1, 123),))


class TestTVShow(Series):
    """A test `Series` object that does not need DB access."""

    def __init__(self, indexer, indexer_id):
        super(TestTVShow, self).__init__(indexer, indexer_id)

    def _load_from_db(self):
        """Override Series._load_from_db to avoid DB access during testing."""
        pass
