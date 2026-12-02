# coding=utf-8
"""Request handler for searches."""
from __future__ import unicode_literals

from collections import defaultdict

from medusa import app, db, ws
from medusa.common import WANTED
from medusa.search.manual import collect_episodes_from_search_thread
from medusa.search.queue import (
    BacklogQueueItem,
    FailedQueueItem,
    ManualSearchQueueItem
)
from medusa.server.api.v2.base import BaseRequestHandler
from medusa.tv.episode import Episode, EpisodeNumber
from medusa.tv.series import Series, SeriesIdentifier, commit_episode_changes

from six import itervalues

from tornado.escape import json_decode


class SearchHandler(BaseRequestHandler):
    """Search queue request handler."""

    #: resource name
    name = 'search'
    #: identifier
    identifier = ('identifier', r'\w+')
    #: allowed HTTP methods
    allowed_methods = ('GET', 'PUT',)

    def get(self, identifier):
        """Collect ran, running and queued searches for a specific show.

        :param identifier:
        """
        if not identifier:
            return self._bad_request('You need to add the show slug to the route')

        series = SeriesIdentifier.from_slug(identifier)
        if not series:
            return self._bad_request('Invalid series slug')

        series_obj = Series.find_by_identifier(series)
        if not series_obj:
            return self._not_found('Series not found')

        return {
            'results': collect_episodes_from_search_thread(series_obj)
        }

    def put(self, identifier):
        """Queue a search for a range of episodes or a season.

        :param identifier: The search type from the URL.
        :example:
            Start a backlog search for episodes s01e01, s01e02, and s03e03 of show tvdb1234.

            PUT /api/v2/search/backlog
            {
                "showSlug": "tvdb1234",
                "episodes": ["s01e01", "s01e02", "s03e03"]
            }
        """
        if not self.request.body:
            if identifier == 'daily':
                return self._search_daily()
            if identifier == 'backlog':
                return self._search_backlog()
            if identifier == 'proper':
                return self._search_proper()
            if identifier == 'subtitles':
                return self._search_subtitles()

            return self._bad_request("Body required for search type '{0}'".format(identifier))

        try:
            data = json_decode(self.request.body)
        except ValueError:
            return self._bad_request('Search body must be a valid JSON object')
        if not isinstance(data, dict):
            return self._bad_request('Search body must be a JSON object')

        episode_slugs = data.get('episodes', [])
        if not isinstance(episode_slugs, list):
            return self._bad_request('The episodes field must be a list of episode identifiers')
        episode_numbers = []
        for index, slug in enumerate(episode_slugs):
            number = EpisodeNumber.from_slug(slug, strict=True)
            if number is None:
                return self._bad_request(
                    'Invalid episodes[{0}]: expected an episode identifier such as '
                    's01e02, e123 or 2024-02-29'.format(index)
                )
            episode_numbers.append(number)

        show_slug = data.get('showSlug')
        seasons = data.get('season') or ()
        if identifier == 'backlog':
            return self._search_backlog(show_slug, episode_numbers, seasons, data.get('options'))
        if identifier == 'failed':
            return self._search_failed(show_slug, episode_numbers)
        if identifier == 'manual':
            return self._search_manual(show_slug, episode_numbers, seasons)

        return self._bad_request("Invalid search type '{0}'".format(identifier))

    def _search_backlog(self, show_slug=None, episode_numbers=(), seasons=(), options=None):
        """Queue a targeted search or control the full backlog."""
        if not show_slug:
            if episode_numbers or seasons:
                return self._bad_request('You need to provide a show slug for an episode or season search')

            if options:
                if options.get('paused', False):
                    app.search_queue_scheduler.action.pause_backlog()
                    return self._accepted('Backlog search paused')
                app.search_queue_scheduler.action.unpause_backlog()
                return self._accepted('Backlog search continued')

            # Trigger a full backlog search
            if app.backlog_search_scheduler.forceRun():
                return self._accepted('Full backlog search started')

            return self._bad_request('Triggering a full backlog search failed')

        identifier = SeriesIdentifier.from_slug(show_slug)
        if not identifier:
            return self._bad_request('Invalid series slug')

        series = Series.find_by_identifier(identifier)
        if not series:
            return self._not_found('Series not found')

        if not episode_numbers and not seasons:
            # Queue a backlog search for a show.
            app.backlog_search_scheduler.action.search_backlog([series])
            return self._accepted('Backlog search for {0} started'.format(show_slug))

        episode_segments = self._get_episode_segments(series, episode_numbers)

        # Backlog searches need every episode in a requested season to choose between individual releases and packs.
        for season_slug in seasons:
            season = int(season_slug[1:])
            for episode in series.get_all_episodes(season):
                if episode not in episode_segments[season]:
                    episode_segments[season].append(episode)

        if not episode_segments:
            return self._not_found('Could not find any episode for show {show}. Did you provide the correct format?'
                                   .format(show=series.name))

        main_db_con = db.DBConnection()
        for segment in itervalues(episode_segments):
            # Change the status for the searched eps to 'Wanted'
            ep_sql_l = []
            episode_updates = []
            for episode in segment:
                ep_sql = episode.mass_update_episode_status(WANTED)
                if ep_sql:
                    ep_sql_l.append(ep_sql)
                    episode_updates.append(episode.to_json())

            if ep_sql_l:
                if commit_episode_changes(main_db_con, ep_sql_l, [series]):
                    for episode_data in episode_updates:
                        ws.Message('episodeUpdated', episode_data).push()

            cur_backlog_queue_item = BacklogQueueItem(series, segment)
            app.forced_search_queue_scheduler.action.add_item(cur_backlog_queue_item)

        return self._accepted('Backlog search for {0} started'.format(show_slug))

    def _search_daily(self):
        """Queue a daily search.

        :return:
        """
        if app.daily_search_scheduler.forceRun():
            return self._accepted('Daily search started')

        return self._bad_request('Daily search already running')

    def _search_proper(self):
        """Queue a proper search.

        :return:
        """
        if app.proper_finder_scheduler.forceRun():
            return self._accepted('Proper search started')

        return self._bad_request('Proper search already running')

    def _search_subtitles(self):
        """Queue a subtitle search.

        :return:
        """
        if app.subtitles_finder_scheduler.forceRun():
            return self._accepted('Subtitle search started')

        return self._bad_request('Subtitle search already running')

    def _search_failed(self, show_slug, episode_numbers):
        """Queue a failed search for the selected episodes."""
        if not show_slug:
            return self._bad_request('For a failed search you need to provide a show slug')

        if not episode_numbers:
            return self._bad_request('For a failed search you need to provide a list of episodes')

        identifier = SeriesIdentifier.from_slug(show_slug)
        if not identifier:
            return self._bad_request('Invalid series slug')

        series = Series.find_by_identifier(identifier)
        if not series:
            return self._not_found('Series not found')

        season_segments = self._get_episode_segments(series, episode_numbers)
        if not season_segments:
            return self._not_found('Could not find any episode for show {show}. Did you provide the correct format?'
                                   .format(show=series.name))

        for segment in itervalues(season_segments):
            cur_failed_queue_item = FailedQueueItem(series, segment)
            app.forced_search_queue_scheduler.action.add_item(cur_failed_queue_item)

        return self._accepted('Failed search for {0} started'.format(show_slug))

    def _search_manual(self, show_slug, episode_numbers, seasons):
        """Queue a manual search for the selected episodes or seasons."""
        if not show_slug:
            return self._bad_request('For a manual search you need to provide a show slug')

        if not episode_numbers and not seasons:
            return self._bad_request('For a manual search you need to provide a list of episodes or seasons')

        identifier = SeriesIdentifier.from_slug(show_slug)
        if not identifier:
            return self._bad_request('Invalid series slug')

        series = Series.find_by_identifier(identifier)
        if not series:
            return self._not_found('Series not found')

        episode_segments = self._get_episode_segments(series, episode_numbers)
        season_segments = self._get_season_segments(series, seasons)

        for segments in ({'segment': episode_segments, 'manual_search_type': 'episode'},
                         {'segment': season_segments, 'manual_search_type': 'season'}):
            for segment in itervalues(segments['segment']):
                cur_manual_search_queue_item = ManualSearchQueueItem(series, segment, manual_search_type=segments['manual_search_type'])
                app.forced_search_queue_scheduler.action.add_item(cur_manual_search_queue_item)

        if not episode_segments and not season_segments:
            return self._not_found('Could not find any episode for show {show}. Did you provide the correct format?'
                                   .format(show=series.name))

        return self._accepted('Manual search for {0} started'.format(show_slug))

    @staticmethod
    def _get_episode_segments(series, episode_numbers):
        """Group selected library episodes by season."""
        episode_segments = defaultdict(list)
        for number in episode_numbers:
            episode = Episode.find_by_series_and_episode(series, number)
            if episode:
                episode_segments[episode.season].append(episode)
        return episode_segments

    @staticmethod
    def _get_season_segments(series, seasons):
        """Group the representative episodes used for season-pack searches."""
        season_segments = defaultdict(list)
        for season_slug in seasons:
            episode_number = EpisodeNumber.from_slug('{0}e01'.format(season_slug))
            if not episode_number:
                continue
            episode = Episode.find_by_series_and_episode(series, episode_number)
            if episode:
                season_segments[episode.season].append(episode)
        return season_segments
