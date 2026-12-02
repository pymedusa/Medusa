# coding=utf-8
# This file is part of Medusa.
#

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

from __future__ import unicode_literals

from builtins import object
from datetime import date

from medusa import app
from medusa.common import (
    ARCHIVED,
    DOWNLOADED,
    SKIPPED,
    SNATCHED,
    SNATCHED_BEST,
    SNATCHED_PROPER,
    WANTED,
)
from medusa.db import DBConnection
from medusa.helper.exceptions import (
    CantFindShowException,
    MultipleShowObjectsException,
)
from medusa.show.statistics_cache import overall_statistics, statistics_context


class Show(object):
    def __init__(self):
        pass

    @staticmethod
    def delete(indexer_id, series_id, remove_files=False):
        """
        Try to delete a show.

        :param indexer_id: The unique id of the indexer, used to add the show.
        :param series_id: The unique id of the series.
        :param remove_files: ``True`` to remove the files associated with the show, ``False`` otherwise
        :return: The matching show.
        """
        show = Show.validate_indexer_id(indexer_id, series_id)
        app.show_queue_scheduler.action.removeShow(show, bool(remove_files))
        return show

    @staticmethod
    def find_by_id(series, indexer_id, series_id):
        """
        Find a show by its indexer id in the provided list of shows.

        :param series: The list of shows to search in
        :param indexer_id: shows indexer
        :param series_id: The indexers show id of the desired show
        :return: The matching show, or ``None`` if there is no match
        :throw: ``MultipleShowObjectsException`` if multiple shows match the indexer and series ID
        """
        from medusa.indexers.utils import indexer_name_to_id
        if not indexer_id or not series_id:
            return None

        try:
            indexer_id = int(indexer_id)
        except ValueError:
            indexer_id = indexer_name_to_id(indexer_id)

        if series_id is None or series is None or len(series) == 0:
            return None

        # indexer_ids = [show_id] if not isinstance(show_id, list) else show_id
        results = [show for show in series if show.indexer == indexer_id and show.indexerid == series_id]

        if not results:
            return None

        if len(results) == 1:
            return results[0]

        raise MultipleShowObjectsException((indexer_id, series_id))

    @staticmethod
    def overall_stats():
        """Aggregate episode counters in SQLite without materializing episode rows."""
        database = DBConnection()

        def load(reader):
            today = date.today().toordinal()
            downloaded = (DOWNLOADED, ARCHIVED)
            snatched = (SNATCHED, SNATCHED_PROPER, SNATCHED_BEST)
            counted = downloaded + snatched

            def placeholders(values):
                return ','.join('?' for _ in values)

            totals = reader.select(
                'SELECT '
                f'COALESCE(SUM(status IN ({placeholders(downloaded)})), 0) AS downloaded, '
                f'COALESCE(SUM(status IN ({placeholders(snatched)})), 0) AS snatched, '
                f'COALESCE(SUM(status IN ({placeholders(counted)}) OR '
                '(airdate <= ? AND status IN (?, ?))), 0) AS total '
                'FROM tv_episodes WHERE season > 0 AND episode > 0 AND airdate > 1',
                list(downloaded + snatched + counted) + [today, SKIPPED, WANTED],
            )[0]
            return {
                'episodes': totals,
                'shows': {
                    'active': sum(show.paused == 0 and show.status == 'Continuing' for show in app.showList),
                    'total': len(app.showList),
                },
            }

        return overall_statistics.get_isolated(database, lambda: statistics_context(date.today().toordinal()), load)

    @staticmethod
    def pause(indexer_id, series_id, pause=None):
        """
        Change the pause state of a show.

        :param indexer_id: The unique id of the show to update
        :param pause: ``True`` to pause the show, ``False`` to resume the show, ``None`` to toggle the pause state
        :return: The matching show.
        """
        show = Show.validate_indexer_id(indexer_id, series_id)

        if pause is None:
            show.paused = not show.paused
        else:
            show.paused = pause

        show.save_to_db()

        return show

    @staticmethod
    def refresh(indexer_id, series_id, force=False):
        """
        Try to refresh a show.

        :param indexer_id: The unique id of the show to refresh
        :return: The matching show.
        """
        show = Show.validate_indexer_id(indexer_id, series_id)
        app.show_queue_scheduler.action.refreshShow(show, force=force)
        return show

    @staticmethod
    def validate_indexer_id(indexer_id, series_id):
        """Return the matching show or raise CantFindShowException."""
        series = Show.find_by_id(app.showList, indexer_id, series_id)
        if series is None:
            raise CantFindShowException('Unable to find the specified show', (indexer_id, series_id))
        return series
