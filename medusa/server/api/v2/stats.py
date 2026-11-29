# coding=utf-8
"""Request handler for statistics."""
from __future__ import unicode_literals

from datetime import date
from textwrap import dedent

from medusa import db
from medusa.common import (
    ARCHIVED,
    DOWNLOADED,
    FAILED,
    SKIPPED,
    SNATCHED,
    SNATCHED_BEST,
    SNATCHED_PROPER,
    UNAIRED,
    WANTED
)
from medusa.network_timezones import parse_date_time
from medusa.server.api.v2.base import ApiController, json_default_encoder
from medusa.server.api.v2.response_models import OverallStatistics
from medusa.show.show import Show
from medusa.show.statistics_cache import per_show_statistics, statistics_context
from medusa.tv.series import SeriesIdentifier

from pydantic_core import to_json

from six.moves import map


class StatsHandler(ApiController):
    """Statistics request handler."""

    #: resource name
    name = 'stats'
    #: identifier
    identifier = ('identifier', r'\w+')
    #: path param
    path_param = None
    #: allowed HTTP methods
    allowed_methods = ('GET', )
    response_models = {('GET', 0): OverallStatistics}

    def get(self, identifier):
        """Query statistics.

        :param identifier: The type of statistics to query
        :type identifier: str
        """
        if not identifier or identifier == 'overall':
            data = overall_stats()
        elif identifier == 'show':
            show_slug = self.request.query_params.get('showslug')
            if show_slug is not None and not SeriesIdentifier.from_slug(show_slug):
                return self._bad_request('Invalid series slug')
            data = per_show_stats(show_slug=show_slug)
            # Preserve the public ISO date spelling (including +00:00) before
            # encoding directly to bytes, without a second full JSON string.
            for row in data['stats']:
                for field in ('epAirsNext', 'epAirsPrev'):
                    value = row.get(field)
                    if isinstance(value, date):
                        row[field] = value.isoformat()
            return self.api_response(stream=to_json(data, fallback=json_default_encoder),
                                     content_type='application/json')
        else:
            return self._not_found('Statistics not found')

        # The base route uses FastAPI's response model for validation and JSON
        # serialization; identifier variants retain their existing response types.
        return data if identifier is None else self._ok(data=data)


def overall_stats():
    """Generate overall library statistics."""
    return Show.overall_stats()


def _read_per_show_rows(database, today, show_slug=None):
    """Aggregate raw rows without storing timezone-dependent serialized values."""
    pre_today = [SKIPPED, WANTED, FAILED]
    snatched = [SNATCHED, SNATCHED_PROPER, SNATCHED_BEST]
    downloaded = [DOWNLOADED, ARCHIVED]

    def query_in(items):
        return '({0})'.format(','.join(map(str, items)))

    show_filter = ''
    params = []
    if show_slug is not None:
        series = SeriesIdentifier.from_slug(show_slug)
        if not series:
            raise ValueError('Invalid series slug')
        show_filter = 'WHERE tv_eps.indexer = ? AND tv_eps.showid = ?'
        params = [series.indexer.id, series.id]

    query = dedent("""\
        WITH episode_totals AS (
        SELECT tv_eps.indexer, tv_eps.showid, tv_eps.status,
            SUM(
                season > 0 AND
                episode > 0 AND
                airdate > 1 AND
                tv_eps.status IN {status_quality}
            ) AS epSnatched,
            SUM(
                season > 0 AND
                episode > 0 AND
                airdate > 1 AND
                tv_eps.status IN {status_download}
            ) AS epDownloaded,
            SUM(
                season > 0 AND
                episode > 0 AND
                airdate > 1 AND (
                    (airdate <= {today} AND tv_eps.status IN {status_pre_today}) OR
                    tv_eps.status IN {status_both}
                )
            ) AS epTotal,
            SUM(file_size) AS seriesSize
        FROM tv_episodes tv_eps
        {show_filter}
        GROUP BY tv_eps.showid, tv_eps.indexer
        )
        SELECT tv_eps.indexer AS indexerId, tv_eps.showid AS seriesId,
            SUM(epSnatched) AS epSnatched, SUM(epDownloaded) AS epDownloaded, SUM(epTotal) AS epTotal,
            (SELECT airdate FROM tv_episodes
            WHERE tv_episodes.showid=tv_eps.showid AND
                    tv_episodes.indexer=tv_eps.indexer AND
                    airdate >= {today} AND
                    (tv_eps.status = {unaired} OR tv_eps.status = {wanted})
            ORDER BY airdate ASC
            LIMIT 1
            ) AS epAirsNext,
            (SELECT airdate FROM tv_episodes
            WHERE tv_episodes.showid=tv_eps.showid AND
                    tv_episodes.indexer=tv_eps.indexer AND
                    airdate > {today} AND
                    tv_eps.status <> {unaired}
            ORDER BY airdate DESC
            LIMIT 1
            ) AS epAirsPrev,
            SUM(seriesSize) AS seriesSize,
            tv_shows.airs as airs,
            tv_shows.network as network
        FROM episode_totals tv_eps, tv_shows
        WHERE tv_eps.showid = tv_shows.indexer_id AND tv_eps.indexer = tv_shows.indexer
        GROUP BY tv_eps.showid, tv_eps.indexer;
    """).format(
        status_quality=query_in(snatched),
        status_download=query_in(downloaded),
        status_both=query_in(snatched + downloaded),
        today=today,
        status_pre_today=query_in(pre_today),
        skipped=SKIPPED,
        wanted=WANTED,
        unaired=UNAIRED,
        show_filter=show_filter,
    )

    return database.select(query, params) if params else database.select(query)


def per_show_stats(show_slug=None):
    """Reuse aggregates while converting fresh detached date values per request."""
    database = db.DBConnection()
    if show_slug is not None:
        sql_result = _read_per_show_rows(database, date.today().toordinal(), show_slug)
    else:
        sql_result = per_show_statistics.get_isolated(
            database, lambda: statistics_context(date.today().toordinal()),
            lambda reader: _read_per_show_rows(reader, date.today().toordinal()),
        )

    stats_data = {}
    stats_data['stats'] = []
    stats_data['maxDownloadCount'] = 1000
    for cur_result in sql_result:
        stats_data['stats'].append(cur_result)
        if cur_result['epTotal'] > stats_data['maxDownloadCount']:
            stats_data['maxDownloadCount'] = cur_result['epTotal']
        if cur_result['epAirsNext']:
            cur_result['epAirsNext'] = parse_date_time(cur_result['epAirsNext'], cur_result['airs'], cur_result['network'])
        if cur_result['epAirsPrev']:
            cur_result['epAirsPrev'] = parse_date_time(cur_result['epAirsPrev'], cur_result['airs'], cur_result['network'])

    stats_data['maxDownloadCount'] *= 100
    return stats_data
