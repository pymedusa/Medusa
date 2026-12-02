# coding=utf-8
# Author: fernandog
#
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
"""Download handler module."""
from __future__ import unicode_literals

import datetime
import logging
from builtins import object
from collections import defaultdict
from enum import Enum
from uuid import uuid4

from medusa import app, db, ws
from medusa.clients import torrent
from medusa.clients.nzb import nzbget, sab
from medusa.clients.torrent.generic import GenericClient
from medusa.helper.common import ConstsBitwize
from medusa.helper.exceptions import DownloadClientConnectionException
from medusa.logger.adapters.style import BraceAdapter
from medusa.process_tv import PostProcessQueueItem
from medusa.show.show import Show

from requests import RequestException

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class ClientStatusEnum(Enum):
    """Enum to keep track of all the client statusses."""

    SNATCHED = 0  # 0
    PAUSED = 1  # 1
    DOWNLOADING = 1 << 1  # 2
    DOWNLOADED = 1 << 2  # 4
    SEEDED = 1 << 3  # 8
    # Can trigger a new snatch if configured.
    FAILED = 1 << 4  # 16
    # Failed, but won't trigger a new snatch.
    # Can be manually aborted, or Failed by client because it's a Dupe (see nzbget)
    ABORTED = 1 << 5  # 32
    EXTRACTING = 1 << 6  # 64
    COMPLETED = 1 << 7  # 128
    POSTPROCESSED = 1 << 8  # 256
    SEEDACTION = 1 << 9  # 512
    REMOVED = 1 << 10  # 1024


status_strings = {
    ClientStatusEnum.SNATCHED: 'Snatched',
    ClientStatusEnum.PAUSED: 'Paused',
    ClientStatusEnum.DOWNLOADING: 'Downloading',
    ClientStatusEnum.DOWNLOADED: 'Downloaded',
    ClientStatusEnum.SEEDED: 'Seeded',
    ClientStatusEnum.FAILED: 'Failed',
    ClientStatusEnum.ABORTED: 'Aborted',
    ClientStatusEnum.EXTRACTING: 'Extracting',
    ClientStatusEnum.COMPLETED: 'Completed',
    # Reserved for the Medusa postprocessing (not that of the client!).
    ClientStatusEnum.POSTPROCESSED: 'Postprocessed',
    ClientStatusEnum.SEEDACTION: 'SeededAction',
    ClientStatusEnum.REMOVED: 'Removed'
}


class ClientStatus(ConstsBitwize):
    """ClientStatus Class."""

    CONSTANTS = ClientStatusEnum
    STRINGS = status_strings

    def __init__(self, status=0, status_string=None):
        """Initialize ClientStatus object."""
        super(ClientStatus, self).__init__(status)
        self.ratio = 0.0
        self.progress = 0
        self.destination = ''
        self.resource = ''

        # Overwrite the default set status using a string.
        if status_string:
            self.set_status_string(status_string)

    @property
    def download_finished(self):
        """Return whether the client currently reports a finished download."""
        if self.status & (ClientStatusEnum.DOWNLOADING.value | ClientStatusEnum.EXTRACTING.value |
                          ClientStatusEnum.FAILED.value):
            return False
        # Deluge can report Seeded as soon as the ratio is met, even during a download.
        return ClientStatusEnum.COMPLETED in self or (ClientStatusEnum.SEEDED in self and self.progress == 100)


class DownloadHandler(object):
    """Download handler checker class."""

    def __init__(self):
        """Initialize the class."""
        self.name = 'DOWNLOADHANDLER'
        self.amActive = False
        self.main_db_con = db.DBConnection()
        self.forced = False
        self.queueTime = str(datetime.datetime.utcnow())
        self.identifier = str(uuid4())
        self._history_rows = None
        self._history_by_download = {}
        self._history_by_id = {}
        self._client_statuses = None
        self._pending_statuses = {}

    @property
    def _to_json(self):
        return {
            'isActive': self.amActive,
            'identifier': self.identifier,
            'name': self.name,
            'queueTime': self.queueTime,
            'force': self.forced
        }

    def _select_history(self, client):
        """Read active history only for IDs owned by the configured client."""
        is_torrent = isinstance(client, GenericClient)
        params = ['torrent' if is_torrent else 'nzb']
        query = ('SELECT rowid AS history_id, * FROM history '
                 'WHERE info_hash IS NOT NULL AND provider_type = ? AND client_status < 1024')
        if is_torrent:
            task_id_prefix = getattr(client, 'task_id_prefix', None)
            if task_id_prefix:
                query += ' AND info_hash GLOB ?'
                params.append(task_id_prefix + '*')
            else:
                query += " AND info_hash NOT GLOB '*:*'"
        return self.main_db_con.select(query, params)

    def _get_history_results_from_db(self, client, exclude_status=None, include_status=None):
        provider_type = 'torrent' if isinstance(client, GenericClient) else 'nzb'
        history_results = self._select_history(client) if self._history_rows is None else self._history_rows
        seen = set()
        for result in history_results:
            status = result['client_status']
            if result['provider_type'] != provider_type or status is None or status >= 1024:
                continue
            if exclude_status and status in exclude_status:
                continue
            if include_status and status not in include_status:
                continue
            key = (result['info_hash'], result['resource'])
            if key not in seen:
                seen.add(key)
                yield result

    def save_status_to_history(self, history_row, status):
        """Stage status changes without overwriting a concurrent postprocessor update."""
        log.info('Updating status to [{status}] for {resource} with info_hash {info_hash}',
                 {'status': status, 'resource': history_row['resource'], 'info_hash': history_row['info_hash']})
        if self._history_rows is None:
            self.main_db_con.action('UPDATE history set client_status = ? WHERE info_hash = ? AND resource = ?',
                                    [status.status, history_row['info_hash'], history_row['resource']])
            return
        key = (history_row['info_hash'], history_row['resource'])
        for row in self._history_by_download[key]:
            if row['client_status'] == status.status:
                continue
            old_status = self._pending_statuses.get(row['history_id'], (row['client_status'], None))[0]
            self._pending_statuses[row['history_id']] = (old_status, status.status)
            row['client_status'] = status.status

    def _flush_statuses(self):
        """Commit bounded batches, guarding statuses changed by another worker."""
        changes = [
            ['UPDATE history SET client_status = ? WHERE rowid = ? AND client_status = ?',
             [new, row_id, old]]
            for row_id, (old, new) in self._pending_statuses.items()
        ]
        for offset in range(0, len(changes), 100):
            batch = changes[offset:offset + 100]
            cursors = self.main_db_con.mass_action(batch)
            conflicts = [statement[1][1] for statement, cursor in zip(batch, cursors)
                         if cursor.rowcount == 0]
            if conflicts:
                current = self.main_db_con.select(
                    'SELECT rowid AS history_id, client_status FROM history WHERE rowid IN ({})'.format(
                        ','.join('?' for _ in conflicts)), conflicts)
                statuses = {row['history_id']: row['client_status'] for row in current}
                for row_id in conflicts:
                    self._history_by_id[row_id]['client_status'] = statuses.get(row_id, 1024)
        self._pending_statuses.clear()

    def _get_client_status(self, client, info_hash):
        """Reuse a client's status response for this pass, including missing/error results."""
        if self._client_statuses is None:
            return client.get_status(info_hash)
        if info_hash not in self._client_statuses:
            try:
                self._client_statuses[info_hash] = client.get_status(info_hash)
            except DownloadClientConnectionException as error:
                self._client_statuses[info_hash] = error
        status = self._client_statuses[info_hash]
        if isinstance(status, DownloadClientConnectionException):
            raise status
        return status

    def _run_client(self, client, client_type):
        """Read active history once and share status observations across the pass."""
        self._history_rows = self._select_history(client)
        self._history_by_download = defaultdict(list)
        self._history_by_id = {}
        for row in self._history_rows:
            self._history_by_download[(row['info_hash'], row['resource'])].append(row)
            self._history_by_id[row['history_id']] = row
        self._client_statuses = {}
        self._pending_statuses = {}
        try:
            self._update_status(client)
            # Persist completion before queued processing can update the same history.
            self._flush_statuses()
            self._check_postprocess(client)
            if client_type == 'torrent':
                self._check_torrent_ratio(client)
            self._flush_statuses()
            self._clean(client)
        finally:
            try:
                self._flush_statuses()
            finally:
                self._history_rows = None
                self._history_by_download = {}
                self._history_by_id = {}
                self._client_statuses = None
                self._pending_statuses = {}

    def _update_status(self, client):
        """Update status (in db) with current state on client."""
        excluded = [
            ClientStatusEnum.COMPLETED.value | ClientStatusEnum.POSTPROCESSED.value,
            ClientStatusEnum.FAILED.value | ClientStatusEnum.POSTPROCESSED.value,
            ClientStatusEnum.SEEDED.value | ClientStatusEnum.POSTPROCESSED.value,
            ClientStatusEnum.ABORTED.value,
            ClientStatusEnum.SEEDACTION.value
        ]

        client_type = 'torrent' if isinstance(client, GenericClient) else 'nzb'
        for history_result in self._get_history_results_from_db(client, exclude_status=excluded):
            try:
                status = self._get_client_status(client, history_result['info_hash'])
            except DownloadClientConnectionException as error:
                log.warning('The client cannot be reached or authentication is failing.'
                            '\nError: {error}', {'error': error})
                continue

            if not status:
                continue

            log.debug(
                'Found {client_type} on {client} with info_hash {info_hash}',
                {
                    'client_type': client_type,
                    'client': app.TORRENT_METHOD if client_type == 'torrent' else app.NZB_METHOD,
                    'info_hash': history_result['info_hash']
                }
            )
            if history_result['client_status'] != status.status:
                self.save_status_to_history(history_result, status)

    def _check_postprocess(self, client):
        """Check the history table for ready available downlaods, that need to be post-processed."""
        client_type = 'torrent' if isinstance(client, GenericClient) else 'nzb'

        queued = set()
        for history_result in self._get_history_results_from_db(
            client,
            include_status=[
                ClientStatusEnum.COMPLETED.value,
                ClientStatusEnum.FAILED.value,
                ClientStatusEnum.SEEDED.value,
                ClientStatusEnum.COMPLETED.value | ClientStatusEnum.SEEDED.value,
                ClientStatusEnum.COMPLETED.value | ClientStatusEnum.PAUSED.value,
                ClientStatusEnum.COMPLETED.value | ClientStatusEnum.SEEDED.value | ClientStatusEnum.PAUSED.value,
            ],
        ):
            if history_result['info_hash'] in queued:
                continue
            try:
                status = self._get_client_status(client, history_result['info_hash'])
            except DownloadClientConnectionException as error:
                log.warning('The client cannot be reached or authentication is failing.'
                            '\nAbandon check postprocess. error: {error}', {'error': error})
                continue

            if not status:
                continue

            # A task can resume checking/downloading after its history was marked
            # complete. Use the current state before touching its files.
            failed = ClientStatusEnum.FAILED in status
            if not failed and not status.download_finished:
                continue

            log.debug(
                'Sending postprocess job for {client_type} with info_hash: {info_hash}'
                '\nstatus: {status}\nclient: {client}'
                '\ndestination: {destination}\nresource: {resource}',
                {
                    'client_type': client_type,
                    'info_hash': history_result['info_hash'],
                    'status': status,
                    'client': app.TORRENT_METHOD if client_type == 'torrent' else app.NZB_METHOD,
                    'destination': status.destination,
                    'resource': status.resource or history_result['resource']
                }
            )

            if not status.destination and not status.resource and history_result['resource']:
                # We didn't get a destination, because probably it failed to start a download.
                # For example when it already failed to get the nzb. But we have a resource name from the snatch.
                # We'll use this, so that we can finish the postprocessing and possible failed download handling.
                status.resource = history_result['resource']

            if not status.destination and not status.resource:
                log.warning('Not starting postprocessing for info_hash {info_hash}, need a destination path.',
                            {'info_hash': history_result['info_hash']})
                continue

            queued.add(history_result['info_hash'])
            self._postprocess(
                status.destination, history_result['info_hash'], status.resource,
                failed=failed, client_type=client_type
            )

    def _check_torrent_ratio(self, client):
        """Perform configured action after seed ratio reached (or by configuration)."""
        if app.TORRENT_SEED_ACTION == '':
            log.debug(
                'No global ratio or provider ratio configured for {client}, skipping actions.',
                {'client': client.name}
            )
            return

        # The base ClienStatus to include in the query.
        include = [
            ClientStatusEnum.COMPLETED.value | ClientStatusEnum.POSTPROCESSED.value
        ]

        from medusa.providers import get_provider_class
        from medusa.providers.generic_provider import GenericProvider

        acted = set()
        for history_result in self._get_history_results_from_db(
            client, include_status=include,
        ):
            if history_result['info_hash'] in acted:
                continue
            provider_id = GenericProvider.make_id(history_result['provider'])
            provider = get_provider_class(provider_id)
            if not provider:
                log.debug('Skip provider {provider} with id: {provider_id}',
                          {'provider': history_result['provider'], 'provider_id': provider_id})
                continue

            provider_ratio = -1 if provider.ratio == '' else provider.ratio
            try:
                desired_ratio = provider_ratio if provider_ratio > -1 else app.TORRENT_SEED_RATIO
            except TypeError:
                log.warning('could not get provider ratio {ratio} for provider {provider}', {
                    'ratio': provider_ratio, 'provider': provider_id
                })
                desired_ratio = app.TORRENT_SEED_RATIO

            if desired_ratio == -1:
                # Not sure if this option is of use.
                continue

            try:
                status = self._get_client_status(client, history_result['info_hash'])
            except DownloadClientConnectionException as error:
                log.warning('The client cannot be reached or authentication is failing.'
                            '\nAbandon check torrent ratio. error: {error}', {'error': error})
                continue

            if not status or not status.download_finished:
                continue

            action_after_seeding = desired_ratio * 1.0 > 0.0
            if status.ratio < desired_ratio * action_after_seeding:
                continue

            if not action_after_seeding:
                log.debug('Action after seeding disabled')

            log.debug(
                'Ratio of ({ratio}) reached for torrent {info_hash}, starting action: {action}.',
                {
                    'ratio': status.ratio,
                    'info_hash': history_result['info_hash'],
                    'action': app.TORRENT_SEED_ACTION
                }
            )
            hash = history_result['info_hash']
            # Perform configured action.
            if app.TORRENT_SEED_ACTION == 'remove':
                # Remove torrent from client
                client.remove_torrent(hash)
            elif app.TORRENT_SEED_ACTION == 'pause':
                # Pause torrent on client
                client.pause_torrent(hash)
            elif app.TORRENT_SEED_ACTION == 'remove_with_data':
                # Remove torrent and all files from disk (not implemented for each client!)
                client.remove_torrent_data(hash)
            else:
                log.debug('Invalid action {action}', {'action': app.TORRENT_SEED_ACTION})
                continue

            acted.add(hash)
            if self._client_statuses is not None:
                self._client_statuses.pop(hash, None)
            self.save_status_to_history(history_result, ClientStatus(status_string='SeededAction'))

    def _postprocess(self, path, info_hash, resource_name, failed=False, client_type=None):
        """Queue a postprocess action.

        :param path: Path to process
        :type path: str
        :param info_hash: info hash
        :type info_hash: str
        :param resource_name: Resource name
        :type resource_name: str
        :param failed: Flag to determin if this was a failed download
        :type failed: bool
        :param client_type: Client type ('nzb', 'torrent')
        :type client_type: str
        """
        # Use the info hash get a segment of episodes.
        history_items = self.main_db_con.select(
            'SELECT DISTINCT indexer_id, showid, season, episode FROM history WHERE info_hash = ?',
            [info_hash]
        )

        episodes = []
        for history_item in history_items:
            # Search for show in library
            show = Show.find_by_id(app.showList, history_item['indexer_id'], history_item['showid'])
            if not show:
                # Show is "no longer" available in library.
                continue
            episodes.append(show.get_episode(history_item['season'], history_item['episode']))

        queue_item = PostProcessQueueItem(
            path, info_hash, resource_name=resource_name,
            failed=failed, episodes=episodes, client_type=client_type,
            process_single_resource=True
        )
        app.post_processor_queue_scheduler.action.add_item(queue_item)

    def _clean(self, client):
        """Update status in the history table for torrents/nzb's that can't be located anymore."""
        client_type = 'torrent' if isinstance(client, GenericClient) else 'nzb'

        for history_result in self._get_history_results_from_db(client):
            try:
                if not self._get_client_status(client, history_result['info_hash']):
                    log.debug(
                        'Cannot find {client_type} on {client} with info_hash {info_hash}'
                        'Adding status Removed, to prevent from future processing.',
                        {
                            'client_type': client_type,
                            'client': app.TORRENT_METHOD if client_type == 'torrent' else app.NZB_METHOD,
                            'info_hash': history_result['info_hash']
                        }
                    )
                    new_status = ClientStatus(int(history_result['client_status']))
                    new_status.add_status_string('Removed')
                    self.save_status_to_history(history_result, new_status)
            except DownloadClientConnectionException as error:
                log.warning('The client cannot be reached or authentication is failing.'
                            '\nAbandon cleanup. error: {error}', {'error': error})

    def run(self, force=False):
        """Start the Download Handler Thread."""
        if self.amActive:
            log.debug('Download handler is still running, not starting it again')
            return

        self.amActive = True
        # Push an update to any open Web UIs through the WebSocket
        ws.Message('QueueItemUpdate', self._to_json).push()

        try:
            if app.USE_TORRENTS and app.TORRENT_METHOD != 'blackhole':
                torrent_client = torrent.get_client_class(app.TORRENT_METHOD)()
                self._run_client(torrent_client, 'torrent')
        except NotImplementedError:
            log.warning('Feature not currently implemented for this torrent client({torrent_client})',
                        torrent_client=app.TORRENT_METHOD)
        except (RequestException, DownloadClientConnectionException) as error:
            log.warning('Unable to connect to {torrent_client}. Error: {error}',
                        torrent_client=app.TORRENT_METHOD, error=error)
        except Exception as error:
            log.exception('Exception while checking torrent status. with error: {error}', {'error': error})

        try:
            if app.USE_NZBS and app.NZB_METHOD != 'blackhole':
                nzb_client = sab if app.NZB_METHOD == 'sabnzbd' else nzbget
                self._run_client(nzb_client, 'nzb')
        except NotImplementedError:
            log.warning('Feature not currently implemented for this torrent client({torrent_client})',
                        torrent_client=app.TORRENT_METHOD)
        except (RequestException, DownloadClientConnectionException) as error:
            log.warning('Unable to connect to {torrent_client}. Error: {error}',
                        torrent_client=app.TORRENT_METHOD, error=error)
        except Exception as error:
            log.exception('Exception while checking torrent status. with error: {error}', {'error': error})

        self.amActive = False
        # Push an update to any open Web UIs through the WebSocket
        ws.Message('QueueItemUpdate', self._to_json).push()
