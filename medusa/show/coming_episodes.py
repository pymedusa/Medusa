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

from __future__ import unicode_literals

from builtins import object
from builtins import str
from datetime import date, timedelta
from operator import itemgetter

from medusa import app
from medusa.common import (
    ARCHIVED,
    DOWNLOADED,
    IGNORED,
    SNATCHED,
    SNATCHED_BEST,
    SNATCHED_PROPER,
    UNAIRED,
    WANTED
)
from medusa.db import DBConnection
from medusa.helper.common import dateFormat, timeFormat
from medusa.helpers.quality import get_quality_string
from medusa.network_timezones import parse_date_time
from medusa.sbdatetime import sbdatetime
from medusa.tv.series import Series, SeriesIdentifier


class ComingEpisodes(object):
    """
    Missed:   yesterday...(less than 1 week)
    Today:    today
    Soon:     tomorrow till next week
    Later:    later than next week
    """

    categories = ['later', 'missed', 'soon', 'today']
    sorts = {
        'date': itemgetter('localtime'),
        'network': itemgetter('network', 'localtime'),
        'show': itemgetter('show_name', 'localtime'),
    }

    def __init__(self):
        pass

    @staticmethod
    def get_coming_episodes(categories, sort, group, paused=app.COMING_EPS_DISPLAY_PAUSED):
        """
        :param categories: The categories of coming episodes. See ``ComingEpisodes.categories``
        :param sort: The sort to apply to the coming episodes. See ``ComingEpisodes.sorts``
        :param group: ``True`` to group the coming episodes by category, ``False`` otherwise
        :param paused: ``True`` to include paused shows, ``False`` otherwise
        :return: The list of coming episodes
        """
        categories = ComingEpisodes._get_categories(categories)
        sort = ComingEpisodes._get_sort(sort)

        today = date.today().toordinal()
        next_week = (date.today() + timedelta(days=7)).toordinal()
        recently = (date.today() - timedelta(days=app.COMING_EPS_MISSED_RANGE)).toordinal()
        results = select_schedule_candidates(
            DBConnection(), categories, group, paused, today, next_week, recently,
        )

        for index, item in enumerate(results):
            identifier = SeriesIdentifier.from_id(int(item['indexer']), item['indexer_id'])
            show = Series.find_by_identifier(identifier)
            item['series_slug'] = identifier.slug
            results[index]['localtime'] = sbdatetime.convert_to_setting(
                parse_date_time(item['airdate'], item['airs'], item['network']))
            results[index]['externals'] = show.externals

        results.sort(key=ComingEpisodes.sorts[sort])

        if not group:
            return results

        grouped_results = ComingEpisodes._get_categories_map(categories)

        for result in results:
            if result['paused'] and not paused:
                continue

            result['airs'] = str(result['airs']).replace('am', ' AM').replace('pm', ' PM').replace('  ', ' ')
            result['airdate'] = result['localtime'].toordinal()

            if result['airdate'] < today:
                category = 'missed'
            elif result['airdate'] >= next_week:
                category = 'later'
            elif result['airdate'] == today:
                category = 'today'
            else:
                category = 'soon'

            if len(categories) > 0 and category not in categories:
                continue

            if not result['network']:
                result['network'] = ''

            result['qualityValue'] = result['quality']
            result['quality'] = get_quality_string(result['quality'])
            result['localAirTime'] = result['localtime'].replace(microsecond=0).isoformat()
            result['airs'] = sbdatetime.sbftime(result['localtime'], t_preset=timeFormat).lstrip('0').replace(' 0', ' ')
            # Monday - Sunday (0 - 6)
            result['weekday'] = date.fromordinal(result['airdate']).weekday()
            result['tvdbid'] = result['indexer_id']
            result['airdate'] = sbdatetime.sbfdate(result['localtime'], d_preset=dateFormat)
            result['localtime'] = result['localtime'].toordinal()

            grouped_results[category].append(result)

        return grouped_results

    @staticmethod
    def _get_categories(categories):
        if not categories:
            return []

        if not isinstance(categories, list):
            return categories.split('|')

        return categories

    @staticmethod
    def _get_categories_map(categories):
        if not categories:
            return {}

        return {category: [] for category in categories}

    @staticmethod
    def _get_sort(sort):
        sort = sort.lower() if sort else ''

        if sort not in ComingEpisodes.sorts:
            return 'date'

        return sort


def select_schedule_candidates(database, categories, group, paused, today, next_week, recently):
    """Load only possible display dates, retaining timezone-boundary candidates.

    Network and display timezones can differ by up to 26 hours. Two days on
    either side preserve the final Python timezone/category calculation.
    Ungrouped calendar callers retain the complete original candidate set.
    """
    excluded = [DOWNLOADED, SNATCHED, SNATCHED_BEST, SNATCHED_PROPER, ARCHIVED, IGNORED]
    later_excluded = [DOWNLOADED, SNATCHED, SNATCHED_BEST, SNATCHED_PROPER]
    fields = ', '.join([
        'e.airdate', 's.airs', 'e.description as description', 'e.episode', 's.imdb_id', 'e.indexer',
        's.indexer_id', 'e.name', 's.network', 's.paused', 's.quality', 's.runtime', 'e.season',
        's.show_name', 'e.showid', 's.status',
    ])
    windows = {'missed': (None, today + 2), 'today': (today - 2, today + 3),
               'soon': (today - 1, next_week + 2), 'later': (next_week - 2, None)}
    selected = [windows[category] for category in categories if category in windows]
    if group and not selected:
        return []

    def candidates(lower, upper):
        if not group or set(categories) >= set(windows):
            return '', []
        bounds = []
        params = []
        for start, end in selected:
            start = max(lower, start) if start is not None else lower
            end = min(upper, end) if upper is not None and end is not None else upper if end is None else end
            if end is not None and start >= end:
                continue
            condition = 'e.airdate >= ?'
            params.append(start)
            if end is not None:
                condition += ' AND e.airdate < ?'
                params.append(end)
            bounds.append('(' + condition + ')')
        return (' AND (' + ' OR '.join(bounds) + ')' if bounds else None), params

    base = ('SELECT ' + fields + ' FROM tv_episodes e JOIN tv_shows s '
            'ON s.indexer = e.indexer AND s.indexer_id = e.showid WHERE e.season != 0 ')
    if group and not paused:
        base += 'AND NOT COALESCE(s.paused, 0) '
    placeholders = ','.join('?' for _ in excluded)
    results = []
    condition, params = candidates(today, next_week)
    if condition is not None:
        results += database.select(
            base + f'AND e.airdate >= ? AND e.airdate < ? AND e.status NOT IN ({placeholders})'
            + condition + ' ORDER BY e.rowid', [today, next_week] + excluded + params,
        )

    condition, params = candidates(next_week, None)
    if condition is not None:
        # A next date outside every requested window cannot contribute a row.
        # Keep the calendar and open-ended 'later' category unbounded.
        next_date_filter = ''
        next_date_params = [next_week]
        if group and selected and all(end is not None for _, end in selected):
            next_date_filter = ' AND airdate < ?'
            next_date_params.append(max(end for _, end in selected))
        # Find each show's next date once, rather than scanning its episodes
        # inside a correlated lookup for every candidate episode.
        results += database.select(
            'WITH next_dates AS (SELECT indexer, showid, MIN(airdate) AS next_airdate '
            'FROM tv_episodes WHERE season != 0 AND airdate >= ?' + next_date_filter + ' GROUP BY indexer, showid) '
            + base
            + 'AND (e.indexer, e.showid, e.airdate) IN (SELECT indexer, showid, next_airdate FROM next_dates) '
            + f'AND e.status NOT IN ({",".join("?" for _ in later_excluded)}) '
            + 'AND NOT EXISTS (SELECT 1 FROM tv_episodes week WHERE week.indexer = e.indexer '
            + 'AND week.showid = e.showid AND week.season != 0 AND week.airdate >= ? '
            + f'AND week.airdate < ? AND week.status NOT IN ({placeholders}))'
            + condition + ' ORDER BY e.rowid',
            next_date_params + later_excluded + [today, next_week] + excluded + params,
        )

    condition, params = candidates(recently, today)
    if condition is not None:
        results += database.select(
            base + 'AND e.airdate < ? AND e.airdate >= ? AND e.status IN (?, ?)'
            + condition + ' ORDER BY e.rowid', [today, recently, WANTED, UNAIRED] + params,
        )
    return results
