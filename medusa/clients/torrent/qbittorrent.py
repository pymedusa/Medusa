# coding=utf-8

"""qBittorrent Client."""

from __future__ import unicode_literals

import logging
import os
from os.path import basename

from medusa import app
from medusa.clients.torrent.generic import GenericClient
from medusa.helper.exceptions import DownloadClientConnectionException
from medusa.logger.adapters.style import BraceAdapter
from medusa.schedulers.download_handler import ClientStatus

from requests.auth import HTTPDigestAuth
from requests.compat import urljoin
from requests.exceptions import RequestException

import ttl_cache

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

# qBittorrent 5.0 reports Web API 2.11.2 and replaces pause/resume with stop/start.
QBITTORRENT_START_STOP_API = (2, 11, 2)


class APIUnavailableError(Exception):
    """Raised when the API version is not available."""


class QBittorrentAPI(GenericClient):
    """qBittorrent API class."""

    def __init__(self, host=None, username=None, password=None):
        """Constructor.

        :param host:
        :type host: string
        :param username:
        :type username: string
        :param password:
        :type password: string
        """
        super(QBittorrentAPI, self).__init__('qBittorrent', host, username, password)
        self.url = self.host
        # Auth for API v1.0.0 (qBittorrent v3.1.x and older)
        self.session.auth = HTTPDigestAuth(self.username, self.password)

        self.api = None
        self._get_auth()

    def _get_auth(self):
        """Authenticate with the client using the most recent API version available for use."""
        self.auth = None
        self.api = None
        self.message = None
        try:
            auth = self._get_auth_v2()
            version = 2
        except APIUnavailableError:
            auth = self._get_auth_legacy()
            version = 1

        if not auth:
            # Authentication failed
            return auth

        # Get API version
        if version == 2:
            self.url = urljoin(self.host, 'api/v2/app/webapiVersion')
            try:
                response = self.session.get(self.url, verify=app.TORRENT_VERIFY_CERT)
                if not response or not response.text:
                    raise ValueError('Response from client is empty. [Status: {0}]'.format(response.status_code))
                # Make sure version is using the (major, minor, release) format
                parts = response.text.strip().split('.')
                if not 1 <= len(parts) <= 3 or not all(part.isdigit() for part in parts):
                    raise ValueError('Response from client is not a valid API version.')
                version = tuple(map(int, parts))
                # Fill up with zeros to get the correct format. e.g: (2, 3) => (2, 3, 0)
                self.api = version + (0,) * (3 - len(version))
            except (RequestException, AttributeError, ValueError) as error:
                self.auth = None
                self.message = ('Unable to detect the qBittorrent API version. Check the Web UI address '
                                'and connection, then try again.')
                log.error('{name}: Unable to get API version. Error: {error!r}',
                          {'name': self.name, 'error': error})
                return None
        elif version == 1:
            try:
                self.url = urljoin(self.host, 'version/api')
                version = int(self.session.get(self.url, verify=app.TORRENT_VERIFY_CERT).text)
                # Convert old API versioning to new versioning (major, minor, release)
                self.api = (1, version % 100, 0)
            except Exception:
                self.api = (1, 0, 0)

        return auth

    def _get_auth_v2(self):
        """Authenticate using API v2."""
        self.url = urljoin(self.host, 'api/v2/auth/login')
        data = {
            'username': self.username,
            'password': self.password,
        }
        try:
            self.response = self.session.post(self.url, data=data, verify=app.TORRENT_VERIFY_CERT)
        except Exception as error:
            log.warning('{name}: Exception while trying to authenticate: {error}',
                        {'name': self.name, 'error': error}, exc_info=1)
            return None

        if self.response is None:
            log.warning('{name}: Could not connect, check your config',
                        {'name': self.name})
            return None

        if self.response.status_code in (200, 204):
            if self.response.text == 'Fails.':
                log.warning('{name}: Invalid Username or Password, check your config',
                            {'name': self.name})
                return None

            # Successful log in. qBittorrent WebAPI 2.14.0 no longer returns
            # "Ok."; preserve the legacy auth value when it exists.
            self.auth = self.response.text or True

            return self.auth

        if self.response.status_code == 401:
            log.warning('{name}: Invalid Username or Password, check your config',
                        {'name': self.name})
            return None

        if self.response.status_code == 404:
            # API v2 is not available
            raise APIUnavailableError()

        if self.response.status_code == 403:
            log.warning('{name}: Your IP address has been banned after too many failed authentication attempts.'
                        ' Restart {name} to unban.',
                        {'name': self.name})
            return None

    def _get_auth_legacy(self):
        """Authenticate using legacy API."""
        self.url = urljoin(self.host, 'login')
        data = {
            'username': self.username,
            'password': self.password,
        }
        try:
            self.response = self.session.post(self.url, data=data, verify=app.TORRENT_VERIFY_CERT)
        except Exception as error:
            log.warning('{name}: Exception while trying to authenticate: {error}',
                        {'name': self.name, 'error': error}, exc_info=1)
            return None

        # API v1.0.0 (qBittorrent v3.1.x and older)
        if self.response.status_code == 404:
            try:
                self.response = self.session.get(self.host, verify=app.TORRENT_VERIFY_CERT)
            except Exception as error:
                log.warning('{name}: Exception while trying to authenticate: {error}',
                            {'name': self.name, 'error': error}, exc_info=1)
                return None

        self.session.cookies = self.response.cookies
        self.auth = (self.response.status_code != 404) or None

        return self.auth

    def _add_torrent_uri(self, result):

        if not self.api:
            log.warning('{name}: Cannot add torrent without a detected API version. Check the client connection.',
                        {'name': self.name})
            return False

        command = 'api/v2/torrents/add' if self.api >= (2, 0, 0) else 'command/download'
        self.url = urljoin(self.host, command)
        data = {
            'urls': result.url,
        }
        if self.api >= (2, 0, 0):
            if os.path.isabs(app.TORRENT_PATH):
                data['savepath'] = app.TORRENT_PATH

            label = app.TORRENT_LABEL_ANIME if result.series.is_anime else app.TORRENT_LABEL

            if label:
                data['category'] = label

        return self._request(method='post', data=data, cookies=self.session.cookies)

    def _add_torrent_file(self, result):

        if not self.api:
            log.warning('{name}: Cannot add torrent without a detected API version. Check the client connection.',
                        {'name': self.name})
            return False

        command = 'api/v2/torrents/add' if self.api >= (2, 0, 0) else 'command/upload'
        self.url = urljoin(self.host, command)
        files = {
            'torrents': result.content
        }
        data = {}
        if self.api >= (2, 0, 0):
            if os.path.isabs(app.TORRENT_PATH):
                data['savepath'] = app.TORRENT_PATH

            label = app.TORRENT_LABEL_ANIME if result.series.is_anime else app.TORRENT_LABEL

            if label:
                data['category'] = label

        return self._request(method='post', data=data, files=files, cookies=self.session.cookies)

    def _set_torrent_label(self, result):

        label = app.TORRENT_LABEL_ANIME if result.series.is_anime else app.TORRENT_LABEL
        if not label:
            return True

        api = self.api
        if api >= (2, 0, 0):
            self.url = urljoin(self.host, 'api/v2/torrents/setCategory')
            label_key = 'category'
        elif api > (1, 6, 0):
            label_key = 'Category' if api >= (1, 10, 0) else 'Label'
            self.url = urljoin(self.host, 'command/set' + label_key)

        data = {
            'hashes': result.hash.lower(),
            label_key.lower(): label.replace(' ', '_'),
        }
        ok = self._request(method='post', data=data, cookies=self.session.cookies)

        if self.response.status_code == 409:
            log.warning('{name}: Unable to set torrent label. You need to create the label '
                        ' in {name} first.', {'name': self.name})
            ok = True

        return ok

    def _set_torrent_priority(self, result):

        command = 'api/v2/torrents' if self.api >= (2, 0, 0) else 'command'
        method = 'increase' if result.priority == 1 else 'decrease'
        self.url = urljoin(self.host, '{command}/{method}Prio'.format(command=command, method=method))
        data = {
            'hashes': result.hash.lower(),
        }
        ok = self._request(method='post', data=data, cookies=self.session.cookies)

        if self.response.status_code == (409 if self.api >= (2, 0, 0) else 403):
            log.info('{name}: Unable to set torrent priority because torrent queueing'
                     ' is disabled in {name} settings.', {'name': self.name})
            ok = True

        return ok

    def _uses_start_stop_api(self):
        """Return whether the connected qBittorrent Web API uses start/stop endpoints."""
        return bool(self.api) and self.api >= QBITTORRENT_START_STOP_API

    def _torrent_state_endpoint(self, active):
        """Return the torrent-state endpoint for the reported Web API version."""
        if self._uses_start_stop_api():
            return 'start' if active else 'stop'
        return 'resume' if active else 'pause'

    def _normalize_torrent_state(self, state):
        """Translate state names to the API generation reported by the client."""
        if self._uses_start_stop_api():
            if state == 'resume':
                return 'start'
            if state == 'pause':
                return 'stop'
            return state

        if state == 'start':
            return 'resume'
        if state == 'stop':
            return 'pause'
        return state

    def _set_torrent_state(self, result):
        """Set torrent active or suspended state using a single API request."""
        suspended = app.TORRENT_PAUSED or app.TORRENT_STOPPED
        state = self._torrent_state_endpoint(active=not suspended)
        return self.pause_torrent(result.hash, state=state)

    def pause_torrent(self, info_hash, state='pause'):
        """Pause or resume/start torrent depending on the connected Web API version."""
        state = self._normalize_torrent_state(state)
        command = 'api/v2/torrents' if self.api >= (2, 0, 0) else 'command'
        hashes_key = 'hashes' if self.api >= (1, 18, 0) else 'hash'
        self.url = urljoin(self.host, '{command}/{state}'.format(command=command, state=state))
        data = {
            hashes_key: info_hash.lower()
        }
        return self._request(method='post', data=data, cookies=self.session.cookies)

    def stop_torrent(self, info_hash, state='stop'):
        """Stop or start torrent depending on the connected Web API version."""
        return self.pause_torrent(info_hash, state=state)

    def _remove(self, info_hash, from_disk=False):
        """Remove torrent from client using given info_hash.

        :param info_hash: Info hash
        :type info_hash: string
        :param from_disk:
        :type from_disk: boolean
        :return
        :rtype: bool
        """
        data = {
            'hashes': info_hash.lower(),
        }

        data['deleteFiles'] = from_disk

        if self.api >= (2, 0, 0):
            self.url = urljoin(self.host, 'api/v2/torrents/delete')
        else:
            self.url = urljoin(self.host, 'command/deletePerm')

        return self._request(method='post', data=data, cookies=self.session.cookies)

    def remove_torrent(self, info_hash):
        """Remove torrent from client and disk using given info_hash.

        :param info_hash:
        :type info_hash: string
        :return
        :rtype: bool
        """
        return self._remove(info_hash)

    def remove_torrent_data(self, info_hash):
        """Remove torrent from client and disk using given info_hash.

        :param info_hash:
        :type info_hash: string
        :return
        :rtype: bool
        """
        return self._remove(info_hash, from_disk=True)

    @ttl_cache(60.0)
    def _get_torrents(self, filter=None, category=None, sort=None):
        """Get all torrents from qbittorrent api."""
        params = {}
        if not self.api:
            raise DownloadClientConnectionException('Error while fetching torrent. Not authenticated.')

        if self.api >= (2, 0, 0):
            self.url = urljoin(self.host, 'api/v2/torrents/info')
            if filter:
                params['filter'] = filter
            if category:
                params['category'] = category
            if sort:
                params['sort'] = sort
        else:
            self.url = urljoin(self.host, 'json/torrents')

        try:
            if not self._request(method='get', params=params, cookies=self.session.cookies):
                log.warning('Error while fetching torrents.')
                return []
        except RequestException as error:
            raise DownloadClientConnectionException(f'Error while fetching torrent. Error: {error}')

        return self.response.json()

    def _torrent_properties(self, info_hash):
        """Get torrent properties."""
        torrent_list = self._get_torrents()
        if not torrent_list:
            log.debug('Could not get any torrent from qbittorrent api.')
            return

        for torrent in torrent_list:
            if torrent['hash'].lower() == info_hash.lower():
                return torrent

        log.debug('Could not locate torrent with {hash} status.', {'hash': info_hash})

    def _torrent_contents(self, info_hash):
        """
        Get torrent contents.

        Used to get the torrent status.
        The torrents/properties route, will provide if the torrent has finished downloading.
        But we also want to know if seeding has been completed.
        """
        self.url = urljoin(self.host, 'api/v2/torrents/contents')
        data = {
            'hash': info_hash.lower(),
        }

        log.info('Checking {client} torrent {hash} contents.', {'client': self.name, 'hash': info_hash})
        if not self._request(method='post', data=data, cookies=self.session.cookies):
            log.warning('Torrent hash {hash} not found.', {'hash': info_hash})
            return {}

        return self.response.json()

    def torrent_completed(self, info_hash):
        """Check if torrent has finished downloading."""
        get_status = self.get_status(info_hash)
        if not get_status:
            return False

        return str(get_status) == 'Completed'

    def torrent_seeded(self, info_hash):
        """Check if torrent has finished seeding."""
        get_status = self.get_status(info_hash)
        if not get_status:
            return False

        return str(get_status) == 'Seeded'

    def torrent_ratio(self, info_hash):
        """Get torrent ratio."""
        get_status = self.get_status(info_hash)
        if not get_status:
            return False

        return get_status.ratio

    def torrent_progress(self, info_hash):
        """Get torrent download progress."""
        get_status = self.get_status(info_hash)
        if not get_status:
            return False

        return get_status.progress

    def get_status(self, info_hash):
        """Return torrent status."""
        torrent = self._torrent_properties(info_hash)
        if not torrent:
            return

        client_status = ClientStatus()
        if torrent['state'] in ('downloading', 'checkingDL', 'forcedDL', 'metaDL', 'queuedDL'):
            client_status.set_status_string('Downloading')

        # Might want to separate these into a PausedDl and PausedUl in future.
        # qBittorrent 5.0+ reports stoppedDL instead of pausedDL.
        if torrent['state'] in ('pausedDL', 'stalledDL', 'stoppedDL'):
            client_status.set_status_string('Paused')

        if torrent['state'] == 'error':
            client_status.set_status_string('Failed')

        if torrent['state'] in ('uploading', 'queuedUP', 'checkingUP', 'forcedUP', 'stalledUP', 'pausedUP', 'stoppedUP'):
            client_status.set_status_string('Completed')

        # if torrent['ratio'] >= torrent['max_ratio']:
        #     client_status.set_status_string('Seeded')

        # Store ratio (API may return numbers as strings depending on client/proxy)
        client_status.ratio = float(torrent['ratio'])

        # Store progress. Prefer the API progress field (0.0-1.0); fall back to downloaded/size.
        # Coerce to float: some qBittorrent setups return these fields as strings.
        if torrent.get('progress') is not None:
            client_status.progress = int(float(torrent['progress']) * 100)
        else:
            size = float(torrent['size'] or 0)
            client_status.progress = int(float(torrent['downloaded']) / size * 100) if size else 0

        # Store destination
        client_status.destination = torrent['save_path']

        if torrent.get('content_path'):
            # Store resource
            client_status.resource = basename(torrent['content_path'])

        log.info('Qbittorrent torrent: [{name}] using state: [{state}]', {
            'name': client_status.resource, 'state': torrent['state']
        })

        return client_status


api = QBittorrentAPI
