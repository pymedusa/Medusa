# coding=utf-8
"""Show updater module."""

from __future__ import unicode_literals

import hashlib
import logging
import threading
import time
from builtins import object
from datetime import datetime

from medusa import app, db, network_timezones, ui
from medusa.helper.exceptions import CantRefreshShowException, CantUpdateShowException
from medusa.indexers.api import indexerApi
from medusa.indexers.base import NO_SERIES_CHANGES
from medusa.indexers.exceptions import IndexerException, IndexerSeasonUpdatesNotSupported, IndexerShowUpdatesNotSupported, IndexerUnavailable
from medusa.scene_exceptions import refresh_exceptions_cache
from medusa.session.core import MedusaSession

from requests.exceptions import HTTPError, RequestException

logger = logging.getLogger(__name__)


def local_file_check_due(show, now):
    """Check active shows nightly and paused/ended shows on their assigned weekday.

    The stable weekly assignment survives restarts. Missed weekdays wait until
    their next normal slot; the nightly updater queues today's batch immediately.
    """
    if not show.paused and show.status != 'Ended':
        return True

    identity = '{0}:{1}'.format(show.indexer, show.series_id).encode('utf-8')
    digest = hashlib.sha256(identity).digest()
    weekday = int.from_bytes(digest[:8], 'big') % 7

    return weekday == datetime.fromtimestamp(now).weekday()


class ShowUpdater(object):
    """Show updater class."""

    def __init__(self):
        """Show updatere constructor."""
        self.lock = threading.Lock()
        self.amActive = False
        self.session = MedusaSession()
        self.update_cache = UpdateCache()

    def run(self, force=False):
        """Start show updater."""
        self.amActive = True
        try:
            self._run_updates()
        finally:
            self.amActive = False

    def _run_updates(self):
        """Schedule metadata updates and local file checks."""
        refresh_shows = []  # A list of shows, that need to be refreshed
        season_updates = []  # A list of show seasons that have passed their next_update timestamp
        update_max_weeks = 12

        network_timezones.update_network_dict()

        # Refresh the exceptions_cache from db.
        refresh_exceptions_cache()

        logger.info('Started periodic show updates')

        # Cache for the indexers list of updated show
        indexer_updated_shows = {}
        # Cache for the last indexer update timestamp
        last_updates = {}

        # Loop through the list of shows, and per show evaluate if we can use the .get_last_updated_seasons()
        for show in app.showList:
            show_updates_supported = True

            if show.paused or show.status == 'Ended':
                logger.debug('The show {show} is paused or ended, skipping metadata updates.', show=show.name)
                continue

            indexer_name = indexerApi(show.indexer).name
            indexer_api_params = indexerApi(show.indexer).api_params.copy()
            try:
                indexer_api = indexerApi(show.indexer).indexer(**indexer_api_params)
            except IndexerUnavailable:
                logger.warning('Problem running show_updater, Indexer {indexer_name} seems to be having '
                               'connectivity issues. While trying to look for show updates on show: {show}',
                               indexer_name=indexer_name, show=show.name)
                continue

            # Get the lastUpdate timestamp for this indexer.
            if indexer_name not in last_updates:
                last_indexer_update = self.update_cache.get_last_indexer_update(indexer_name)
                if not last_indexer_update:
                    last_updates[indexer_name] = int(time.time() - 86400)  # 1 day ago
                elif last_indexer_update < time.time() - 604800 * update_max_weeks:
                    last_updates[indexer_name] = int(time.time() - 604800)  # 1 week ago
                else:
                    last_updates[indexer_name] = last_indexer_update

            # Get a list of updated shows from the indexer, since last update.
            if show.indexer not in indexer_updated_shows:
                try:
                    indexer_updated_shows[show.indexer] = indexer_api.get_last_updated_series(
                        last_updates[indexer_name], update_max_weeks
                    )
                except IndexerShowUpdatesNotSupported:
                    logger.info('Could not get a list with updated shows from indexer {indexer_name},'
                                ' as this is not supported. Attempting a regular update for show: {show}',
                                indexer_name=indexer_name, show=show.name)
                    show_updates_supported = False
                except IndexerUnavailable:
                    logger.warning('Problem running show_updater, Indexer {indexer_name} seems to be having '
                                   'connectivity issues while trying to look for show updates on show: {show}. '
                                   'Attempting a regular update for show instead.',
                                   indexer_name=indexer_name, show=show.name)
                    show_updates_supported = False
                except IndexerException as error:
                    logger.warning('Problem running show_updater, Indexer {indexer_name} seems to be having '
                                   'issues while trying to get updates for show {show}. Cause: {cause!r}',
                                   indexer_name=indexer_name, show=show.name, cause=error)
                    continue
                except RequestException as error:
                    logger.warning('Problem running show_updater, Indexer {indexer_name} seems to be having '
                                   'issues while trying to get updates for show {show}. Cause: {cause!r}',
                                   indexer_name=indexer_name, show=show.name, cause=error)

                    if isinstance(error, HTTPError):
                        if error.response.status_code == 503:
                            logger.warning('API Service offline: '
                                           'This service is temporarily offline, try again later.')
                        elif error.response.status_code == 429:
                            logger.warning('Your request count (#) is over the allowed limit of (40).')
                    continue
                except Exception as error:
                    logger.exception('Problem running show_updater, Indexer {indexer_name} seems to be having '
                                     'issues while trying to get updates for show {show}. Cause: {cause!r}.',
                                     indexer_name=indexer_name, show=show.name, cause=error)
                    continue

            # Update shows that were updated in the last X weeks
            # or were not updated within the last X weeks
            series_changed = show.indexerid in indexer_updated_shows.get(show.indexer, [])
            if not series_changed and show_updates_supported:
                if show.last_update_indexer > time.time() - 604800 * update_max_weeks:
                    logger.debug('Skipping show update for {show}. Show was not in the '
                                 'indexers {indexer_name} list with updated shows and it '
                                 'was updated within the last {weeks} weeks.', show=show.name,
                                 indexer_name=indexer_name, weeks=update_max_weeks)
                    continue

            try:
                # Get updated seasons and add them to the season update list.
                try:
                    since = last_updates[indexer_name] if series_changed else show.last_update_indexer
                    updated_seasons = indexer_api.get_last_updated_seasons(
                        [show.indexerid], from_time=since, weeks=update_max_weeks, cache=self.update_cache
                    )
                except IndexerSeasonUpdatesNotSupported:
                    raise
                except IndexerUnavailable:
                    logger.warning('Problem get_last_updated_seasonsrunning show_updater, Indexer {indexer_name} seems to be having '
                                   'connectivity issues while trying to look for show updates for show: {show}',
                                   indexer_name=indexer_name, show=show.name)
                    continue
                except IndexerException as error:
                    logger.warning('Problem running show_updater, Indexer {indexer_name} seems to be having '
                                   'issues while trying to get updates for show {show}. Cause: {cause!r}',
                                   indexer_name=indexer_name, show=show.name, cause=error)
                    continue
                except Exception as error:
                    logger.exception('Problem running show_updater, Indexer {indexer_name} seems to be having '
                                     'issues while trying to get updates for show {show}. Cause: {cause!r}',
                                     indexer_name=indexer_name, show=show.name, cause=error)
                    continue

                seasons = updated_seasons.get(show.indexerid) if isinstance(updated_seasons, dict) else None
                if seasons is NO_SERIES_CHANGES:
                    continue
                if not isinstance(seasons, list):
                    logger.warning('Indexer {indexer_name} returned missing or invalid season updates for {show}; '
                                   'skipping its metadata update.', indexer_name=indexer_name, show=show.name)
                    continue

                if seasons:
                    logger.info('{show_name}: Adding the following seasons for update to queue: {seasons}',
                                show_name=show.name, seasons=seasons)
                    season_updates.append((show, seasons))
                elif series_changed:
                    # This show was marked to have an update, but it didn't get a season update. Let's fully
                    # update the show anyway.
                    logger.debug('Could not detect a season update, but an update is required. \n'
                                 'Adding the following show for full update to queue: {show}', show=show.name)
                    refresh_shows.append(show)
            except IndexerSeasonUpdatesNotSupported:
                logger.debug('Adding the following show for full update to queue: {show}', show=show.name)
                refresh_shows.append(show)

        pi_list = []
        scheduled_indexers = set()
        season_shows = set()
        queue = app.show_queue_scheduler.action
        # Full refreshes
        for show in refresh_shows:
            logger.info('Full update on show: {show}', show=show.name)
            try:
                pi_list.append(queue.updateShow(show))
                scheduled_indexers.add(show.indexer)
            except (CantUpdateShowException, CantRefreshShowException) as e:
                logger.warning('Automatic update failed. Error: {error}', error=e)
            except Exception as e:
                logger.error('Automatic update failed: Error: {error}', error=e)

        for show, seasons in season_updates:
            logger.info('Updating season {season} for show: {show}.', season=seasons, show=show.name)
            try:
                pi_list.append(queue.updateShow(show, season=seasons, update_cache=self.update_cache))
                scheduled_indexers.add(show.indexer)
                season_shows.add(show)
            except CantUpdateShowException as e:
                logger.warning('Automatic update failed. Error: {error}', error=e)
            except Exception as e:
                logger.error('Automatic update failed: Error: {error}', error=e)

        ui.ProgressIndicators.setIndicator('dailyUpdate', ui.QueueProgressIndicator('Daily Update', pi_list))

        # Season updates retain their full rescan. Other shows receive local-only checks.
        # A previous automatic pass must drain before another whole-library pass starts.
        file_check_pass_pending = queue.hasPendingFileChecks()
        file_check_time = time.time()
        file_check_day = datetime.fromtimestamp(file_check_time).date()
        for show in app.showList:
            try:
                if show in season_shows:
                    if not queue.isBeingRefreshed(show) or queue.current_item.local_only:
                        queue.refreshShow(show, True)
                elif not file_check_pass_pending and show.last_file_check != file_check_day:
                    if local_file_check_due(show, file_check_time):
                        queue.refreshShow(show, local_only=True)
            except CantRefreshShowException as e:
                logger.warning('Show rescan on show {show_name} failed. Error: {error}',
                               show_name=show.name, error=e)
            except Exception as e:
                logger.error('Show rescan on show {show_name} failed: Unexpected Error: {error}',
                             show_name=show.name, error=e)

        if scheduled_indexers:
            for indexer in scheduled_indexers:
                indexer_api = indexerApi(indexer)
                self.update_cache.set_last_indexer_update(indexer_api.name)
                logger.info('Updated lastUpdate timestamp for {indexer_name}', indexer_name=indexer_api.name)
            logger.info('Completed scheduling show updates and file rescans')
        else:
            logger.info('Completed scheduling file rescans; no metadata updates were needed')


class UpdateCache(db.DBConnection):
    """Show updater update cache class."""

    def __init__(self):
        """Show updater update cache constructor."""
        super(UpdateCache, self).__init__('cache.db')

    def get_last_indexer_update(self, indexer):
        """Get the last update timestamp from the lastUpdate table.

        :param indexer:
        :type indexer: Indexer name from indexer_config's name attribute.
        :return: epoch timestamp
        :rtype: int
        """
        last_indexer_update = self.select(
            'SELECT time '
            'FROM lastUpdate '
            'WHERE provider = ?',
            [indexer]
        )
        return last_indexer_update[0]['time'] if last_indexer_update else None

    def set_last_indexer_update(self, indexer):
        """Set the last update timestamp from the lastUpdate table.

        :param indexer:
        :type indexer: string, name respresentation, like 'theTVDB'. Check the indexer_config's name attribute.
        :return: epoch timestamp
        :rtype: int
        """
        return self.upsert('lastUpdate',
                           {'time': int(time.time())},
                           {'provider': indexer})

    def get_last_update_season(self, indexer, series_id, season):
        """Get the last update timestamp from the season_updates table.

        :param indexer: Indexer id. 1 for TheTvdb.
        :type indexer: int
        :param series: Indexers series id.
        :type indexer: int
        :param season: Season
        """
        last_season_update = self.select(
            'SELECT time '
            'FROM season_updates '
            'WHERE indexer = ? AND series_id = ? AND season = ?',
            [indexer, series_id, season]
        )
        return last_season_update[0]['time'] if last_season_update else 0

    def set_last_update_season(self, indexer, series_id, season):
        """Set the last update timestamp from the season_updates table.

        :param indexer: Indexer id. 1 for TheTvdb.
        :type indexer: int
        :param series: Indexers series id.
        :type indexer: int
        :param season: Season
        """
        return self.upsert('season_updates',
                           {'time': int(time.time())},
                           {'indexer': indexer, 'series_id': series_id, 'season': season})
