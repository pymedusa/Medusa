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
from medusa.indexers.config import INDEXER_IMDB
from medusa.indexers.exceptions import IndexerException, IndexerSeasonUpdatesNotSupported, IndexerShowUpdatesNotSupported, IndexerUnavailable
from medusa.scene_exceptions import refresh_exceptions_cache
from medusa.session.core import MedusaSession

from requests.exceptions import RequestException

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

    def _indexer_updates(self, indexer, started, weeks):
        """Open one client and fetch one change list per indexer for this run."""
        client = indexer.indexer(**indexer.api_params.copy())
        since = self.update_cache.get_last_indexer_update(indexer.name)
        if not since:
            since = started - 86400
        elif since < started - 604800 * weeks:
            since = started - 604800

        try:
            changed = set(client.get_last_updated_series(since, weeks))
        except IndexerShowUpdatesNotSupported:
            changed = None
        except IndexerUnavailable:
            logger.warning('Could not get changes for {indexer}. Checking individual shows instead.',
                           indexer=indexer.name)
            changed = None
        return client, since, changed

    def _run_updates(self):
        """Schedule metadata updates and local file checks."""
        refresh_shows = []
        season_updates = []
        update_max_weeks = 12

        network_timezones.update_network_dict()
        refresh_exceptions_cache()
        logger.info('Started periodic show updates')

        started = int(time.time())
        oldest = started - 604800 * update_max_weeks
        pending = self.update_cache.get_pending_updates()
        new_updates = {}
        indexers = {}

        for show in app.showList:
            if show.paused or show.status == 'Ended':
                logger.debug('The show {show} is paused or ended, skipping metadata updates.', show=show.name)
                continue

            if show.indexer not in indexers:
                indexer = indexerApi(show.indexer)
                indexers[show.indexer] = None
                try:
                    indexers[show.indexer] = self._indexer_updates(indexer, started, update_max_weeks)
                except (IndexerException, RequestException) as error:
                    logger.warning('Could not check {indexer} for updates: {error}', indexer=indexer.name, error=error)
                except Exception:
                    logger.exception('Could not check {indexer} for updates.', indexer=indexer.name)

            if indexers[show.indexer] is None:
                continue
            client, since, changed = indexers[show.indexer]
            key = show.indexer, show.series_id
            if key in pending:
                since = max(pending[key], oldest)
            elif changed is not None:
                if show.series_id in changed:
                    new_updates[key] = since
                elif show.last_update_indexer > oldest:
                    continue
                else:
                    since = oldest

            try:
                updated = client.get_last_updated_seasons(
                    [show.series_id], from_time=since, weeks=update_max_weeks, cache=self.update_cache
                )
            except IndexerSeasonUpdatesNotSupported:
                refresh_shows.append(show)
                continue
            except (IndexerException, RequestException) as error:
                logger.warning('Could not check seasons for {show} ({key}): {error}', show=show.name, key=key, error=error)
                continue
            except Exception:
                logger.exception('Could not check seasons for {show} ({key}).', show=show.name, key=key)
                continue

            seasons = updated.get(show.series_id) if isinstance(updated, dict) else None
            if seasons is NO_SERIES_CHANGES:
                new_updates.pop(key, None)
                if key in pending:
                    self.update_cache.finish_update(show, {})
            elif not isinstance(seasons, list):
                logger.warning('Missing or invalid season updates for {show} ({key}).', show=show.name, key=key)
            elif seasons:
                season_updates.append((show, seasons))
                if key not in pending and show.indexer != INDEXER_IMDB:
                    new_updates[key] = since
            elif key in new_updates or key in pending:
                # The series changed without a season edit.
                refresh_shows.append(show)

        # A feed is shared by many shows. Keep each outstanding change retryable
        # even if a different show advances the feed while this job is waiting.
        if new_updates:
            self.update_cache.start_updates(new_updates)
        pi_list = []
        scheduled_indexers = set()
        season_shows = set()
        queue = app.show_queue_scheduler.action
        # Full refreshes
        for show in refresh_shows:
            logger.info('Full update on show: {show}', show=show.name)
            try:
                pi_list.append(queue.updateShow(show, update_cache=self.update_cache))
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
                self.update_cache.set_last_indexer_update(indexer_api.name, started)
                logger.info('Updated lastUpdate timestamp for {indexer_name}', indexer_name=indexer_api.name)
            logger.info('Completed scheduling show updates and file rescans')
        else:
            logger.info('Completed scheduling file rescans; no metadata updates were needed')


class UpdateCache(db.DBConnection):
    """Show updater update cache class."""

    def __init__(self):
        """Show updater update cache constructor."""
        super(UpdateCache, self).__init__('cache.db')
        self._episode_differences = {}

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

    def set_last_indexer_update(self, indexer, timestamp=None):
        """Resume from the start of the lookup so edits during the run are included."""
        return self.upsert('lastUpdate',
                           {'time': int(time.time()) if timestamp is None else timestamp},
                           {'provider': indexer})

    def get_pending_updates(self):
        """Rows without a season hold the original feed cutoff for unfinished series."""
        rows = self.select('SELECT indexer, series_id, time FROM season_updates WHERE season IS NULL')
        return {(row['indexer'], row['series_id']): row['time'] for row in rows}

    def start_updates(self, updates):
        """Save pending series in one transaction before publishing work to the queue."""
        self.mass_action([
            ('INSERT INTO season_updates (indexer, series_id, time) VALUES (?, ?, ?)', (indexer, series_id, since))
            for (indexer, series_id), since in updates.items()
        ])

    def finish_update(self, show, episodes):
        """Record imported IMDb seasons or clear a completed change from a series feed."""
        if show.indexer == INDEXER_IMDB:
            for season, imported in episodes.items():
                if imported:
                    self.set_last_update_season(show.indexer, show.series_id, season)
            return

        self.action('DELETE FROM season_updates WHERE indexer = ? AND series_id = ? AND season IS NULL',
                    [show.indexer, show.series_id])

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

    def season_update_due(self, indexer, series_id, season, local, remote, interval):
        """Check the refresh interval and allow new episode changes immediately."""
        key = indexer, series_id, season
        last_success = self.get_last_update_season(*key)
        expired = last_success <= time.time() - interval
        if remote == local:
            self._episode_differences.pop(key, None)
            return expired

        difference = remote - local, local - remote
        previous, before_import = self._episode_differences.get(key, (None, 0))
        if not expired and difference == previous and last_success > before_import:
            return False

        # Until the queue saves the season, last_success stays at this value.
        self._episode_differences[key] = difference, last_success
        return True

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
