# coding=utf-8

"""
Synology Download Station Client.

Uses the Synology Download Station API:
http://download.synology.com/download/Document/DeveloperGuide/Synology_Download_Station_Web_API.pdf
"""

from __future__ import unicode_literals

import logging
import os
import posixpath
import re
from hashlib import sha256

from medusa import app
from medusa.clients.torrent.generic import GenericClient
from medusa.helper.common import sanitize_filename
from medusa.helper.exceptions import DownloadClientConnectionException
from medusa.logger.adapters.style import BraceAdapter

from requests.compat import urljoin

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())

TASK_ID_PATTERN = re.compile(r'dbid_[0-9]+')


class DownloadStationAPI(GenericClient):
    """Synology Download Station API class."""

    def __init__(self, host=None, username=None, password=None, torrent_path=None):
        """Downloadstationapi constructor.

        :param host:
        :type host: string
        :param username:
        :type username: string
        :param password:
        :type password: string
        """
        super(DownloadStationAPI, self).__init__('DownloadStation', host, username, password, torrent_path)
        self.error_map = {
            100: 'Unknown error',
            101: 'Invalid parameter',
            102: 'The requested API does not exist',
            103: 'The requested method does not exist',
            104: 'The requested version does not support the functionality',
            105: 'The logged in session does not have permission',
            106: 'Session timeout',
            107: 'Session interrupted by duplicate login',
            119: 'SID not found',
            120: 'Wrong parameter',
            400: 'File upload failed',
            401: 'Max number of tasks reached',
            402: 'Destination denied',
            403: 'Destination does not exist',
            404: 'Invalid task id',
            405: 'Invalid task action',
            406: 'No default destination',
            407: 'Set destination failed',
            408: 'File does not exist'
        }
        self.url = self.host
        # Task numbers can repeat on another NAS or account.
        identity = '{0}\0{1}'.format(self.host.rstrip('/'), self.username)
        self.task_id_prefix = 'downloadstation:{0}:'.format(sha256(identity.encode('utf-8')).hexdigest()[:16])
        self._shares = None
        app.TORRENT_PATH = re.sub(r'^/volume\d*/', '', app.TORRENT_PATH)

        self._get_auth()

    def _error_message(self, code, error_map=None):
        """Describe API errors without discarding unrecognized codes."""
        messages = self.error_map if error_map is None else error_map
        description = messages.get(code, self.error_map.get(code, 'Unknown error'))
        return '{description} (code {code})'.format(description=description, code=code)

    def _check_path(self):
        """Validate the destination."""
        if not self.torrent_path:
            return True
        log.info('{name} checking if "{torrent_path}" is a valid share', {
            'name': self.name, 'torrent_path': self.torrent_path
        })
        self.url = urljoin(self.host, 'webapi/entry.cgi')
        params = {
            'api': 'SYNO.Core.Share',
            'version': 1,
            'method': 'list'
        }

        # Get all available shares from DSM)
        if not self._request(method='get', params=params):
            return False
        jdata = self.response.json()
        if not jdata['success']:
            err_code = jdata.get('error', {}).get('code', 100)
            self.message = f'Could not get the list of shares from {self.name}: {self._error_message(err_code)}'
            log.warning(self.message)
            return False

            # Walk through the available shares and check if the path is a valid share (if present we remove the volume name).
        for share in jdata.get('data', {}).get('shares', ''):
            if self.torrent_path.startswith(f"{share['vol_path']}/{share['name']}"):
                fullpath = self.torrent_path
                self.torrent_path = fullpath.replace(f"{share['vol_path']}/", '')
                break
            elif self.torrent_path.lstrip('/').startswith(f"{share['name']}"):
                self.torrent_path = self.torrent_path.lstrip('/')
                fullpath = f"{share['vol_path']}/{self.torrent_path}"
                break
        else:
            # No break occurred, so the destination is not a valid share
            self.message = f'"{self.torrent_path}" is not a valid location'
            return False
        if os.access(fullpath, os.W_OK | os.X_OK):
            return True
        else:
            self.message = f'This user does not have the correct permissions to use "{fullpath}"'
            log.warning(self.message)
            return False

    def _get_auth(self):
        """Downloadstation login."""
        errmap = {
            400: 'No such account or incorrect password',
            401: 'Account disabled',
            402: 'Permission denied',
            403: '2-step verification code required',
            404: 'Failed to authenticate 2-step verification code'
        }
        self.url = urljoin(self.host, 'webapi/auth.cgi')
        params = {
            'method': 'login',
            'api': 'SYNO.API.Auth',
            'version': 3,
            'session': 'DownloadStation',
            'account': self.username,
            'passwd': self.password
        }
        self.auth = True
        if not self._request(method='get', params=params):
            self.auth = False
            return False
        jdata = self.response.json()
        if jdata.get('success'):
            self.auth = True
        else:
            err_code = jdata.get('error', {}).get('code', 100)
            self.message = f'{self.name} login error: {self._error_message(err_code, errmap)}'
            log.warning(self.message)
            self.auth = False
        return self.auth

    def _add_torrent_uri(self, result):
        # parameters "type' and "destination" must be coded as a json string so we add double quotes to those parameters
        params = {
            'api': 'SYNO.DownloadStation2.Task',
            'version': 2,
            'method': 'create',
            'create_list': 'false',
            'destination': f'"{app.TORRENT_PATH}"',
            'type': '"url"',
            'url': result.url
        }
        return self._add_torrent(result, params)

    def _add_torrent_file(self, result):
        # Parameters "type" and "file" must be individually coded as a json string so we add double quotes to those parameters
        # The "file" paramater (torrent in this case) must corrospondent with the key in the files parameter
        params = {
            'api': 'SYNO.DownloadStation2.Task',
            'version': 2,
            'method': 'create',
            'create_list': 'false',
            'destination': f'"{app.TORRENT_PATH}"',
            'type': '"file"',
            'file': '["torrent"]'
        }
        filename = sanitize_filename(result.name) or 'torrent'
        torrent_file = {'torrent': (f'{filename}.torrent', result.content)}
        return self._add_torrent(result, params, torrent_file)

    def _add_torrent(self, result, params, torrent_file=None):
        """Return whether the NAS accepted the download, recording a task ID when available."""
        self.url = urljoin(self.host, 'webapi/entry.cgi')
        if not self._request(method='post', data=params, files=torrent_file):
            return False
        response = self.response.json()
        if not response['success']:
            code = response.get('error', {}).get('code', 100)
            log.warning('Add torrent error: {error}', {'error': self._error_message(code)})
            return False

        data = response.get('data')
        task_id = data.get('task_id') if isinstance(data, dict) else None
        if not isinstance(task_id, str) or not TASK_ID_PATTERN.fullmatch(task_id):
            # The download was accepted. Do not submit it twice, but do not
            # invent an ID that could target a different task either.
            log.warning('Download Station accepted the torrent but returned no usable task ID; '
                        'the download handler cannot track it.')
            return True
        result.client_id = self.task_id_prefix + task_id
        log.info('Torrent added as task {task_id} to {name}', {'task_id': task_id, 'name': self.name})
        return True

    def _task_id(self, identifier):
        """Accept only task IDs recorded for this NAS and account."""
        task_id = ''
        if isinstance(identifier, str) and identifier.startswith(self.task_id_prefix):
            task_id = identifier[len(self.task_id_prefix):]
        if not TASK_ID_PATTERN.fullmatch(task_id):
            raise DownloadClientConnectionException(
                'Download Station cannot track this older download or a task from another NAS/account. '
                'Only downloads submitted with Download Station task tracking can be monitored.'
            )
        return task_id

    def _handler_request(self, api, method, **params):
        """Request handler data without confusing API errors with missing tasks."""
        if not self.auth:
            raise DownloadClientConnectionException('Download Station authentication failed.')
        for attempt in range(2):
            path = 'webapi/DownloadStation/task.cgi' if api == 'SYNO.DownloadStation.Task' else 'webapi/entry.cgi'
            self.url = urljoin(self.host, path)
            if not self._request(method='get', params=dict(api=api, version=1, method=method, **params)):
                raise DownloadClientConnectionException('Download Station request failed: {0}'.format(method))
            try:
                response = self.response.json()
                if response.get('success') is True:
                    return response['data']
                code = response.get('error', {}).get('code', 100)
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                raise DownloadClientConnectionException('Invalid Download Station response.') from error
            if code in (106, 107, 119) and attempt == 0 and self._get_auth():
                continue
            if code == 404 and api == 'SYNO.DownloadStation.Task' and method == 'getinfo':
                return {'tasks': []}
            raise DownloadClientConnectionException('Download Station {0} failed (error {1}).'.format(method, code))

    def _task(self, identifier):
        """Fetch one task, returning None only when it is explicitly absent."""
        task_id = self._task_id(identifier)
        data = self._handler_request('SYNO.DownloadStation.Task', 'getinfo',
                                     id=task_id, additional='detail,transfer')
        if not isinstance(data, dict) or not isinstance(data.get('tasks'), list):
            raise DownloadClientConnectionException('Invalid Download Station task list.')
        tasks = data['tasks']
        if not tasks:
            return None
        if len(tasks) != 1 or not isinstance(tasks[0], dict) or tasks[0].get('id') != task_id:
            raise DownloadClientConnectionException('Download Station returned a different task.')
        task = tasks[0]
        if task.get('error') == 404:
            return None
        if task.get('error') or str(task.get('type', '')).lower() != 'bt':
            raise DownloadClientConnectionException('Download Station did not return a valid torrent task.')
        return task

    def _destination(self, destination):
        """Map the task's shared directory to the configured local download directory or NAS volume."""
        if not isinstance(destination, str) or not destination or '\\' in destination:
            raise DownloadClientConnectionException('Download Station returned no usable download directory.')
        destination = destination.strip('/')
        parts = destination.split('/')
        if any(part in ('', '.', '..') for part in parts):
            raise DownloadClientConnectionException('Download Station returned an invalid download directory.')
        if app.TV_DOWNLOAD_DIR:
            configured = re.sub(r'^/volume\d+/', '', self.torrent_path or '').strip('/')
            if configured and destination != configured:
                prefix = configured + '/'
                if not destination.startswith(prefix):
                    raise DownloadClientConnectionException(
                        'Download Station task directory does not match the configured torrent directory.'
                    )
                return os.path.join(app.TV_DOWNLOAD_DIR, *destination[len(prefix):].split('/'))
            return app.TV_DOWNLOAD_DIR
        if self._shares is None:
            data = self._handler_request('SYNO.Core.Share', 'list')
            if not isinstance(data, dict) or not isinstance(data.get('shares'), list):
                raise DownloadClientConnectionException('Download Station share paths are unavailable.')
            self._shares = data['shares']
        for share in self._shares:
            if share.get('name') == parts[0] and isinstance(share.get('vol_path'), str):
                return posixpath.join(share['vol_path'], *parts)
        raise DownloadClientConnectionException(
            'Cannot resolve Download Station directory. Configure the local post-processing directory.'
        )

    def get_status(self, info_hash):
        """Translate Download Station task state and transfer totals for the download handler."""
        from medusa.schedulers.download_handler import ClientStatus

        task = self._task(info_hash)
        if task is None:
            return None
        try:
            detail = task['additional']['detail']
            transfer = task['additional']['transfer']
            size = max(0, int(task['size']))
            downloaded = max(0, int(transfer['size_downloaded']))
            uploaded = max(0, int(transfer['size_uploaded']))
            state = task['status']
            resource = task['title']
            if not isinstance(resource, str) or resource in ('', '.', '..') or any(c in resource for c in ('/', '\\', '\0')):
                raise ValueError('Invalid torrent title')
        except (KeyError, TypeError, ValueError) as error:
            raise DownloadClientConnectionException('Incomplete Download Station task data.') from error

        status = ClientStatus()
        states = {'downloading': 'Downloading', 'paused': 'Paused', 'extracting': 'Extracting',
                  'error': 'Failed', 'seeding': 'Completed', 'finished': 'Completed'}
        if state in states:
            status.set_status_string(states[state])
        status.progress = min(100, int(downloaded * 100 / size)) if size else 0
        status.ratio = uploaded / downloaded if downloaded else 0
        status.resource = resource
        if state in ('seeding', 'finished'):
            status.progress = 100
        if state in ('seeding', 'finished', 'error'):
            status.destination = self._destination(detail.get('destination'))
        return status

    def _task_action(self, identifier, method):
        """Perform an action and check its per-task result before reporting success."""
        task_id = self._task_id(identifier)
        params = {'id': task_id}
        if method == 'delete':
            params['force_complete'] = 'false'
        data = self._handler_request('SYNO.DownloadStation.Task', method, **params)
        if (not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict)
                or data[0].get('id') != task_id or data[0].get('error') != 0):
            raise DownloadClientConnectionException('Download Station did not confirm task {0}.'.format(method))
        return True

    def pause_torrent(self, info_hash):
        """Pause the tracked task after reaching the configured seed ratio."""
        return self._task_action(info_hash, 'pause')

    def remove_torrent(self, info_hash):
        """Remove the tracked task without requesting deletion of destination files."""
        return self._task_action(info_hash, 'delete')


api = DownloadStationAPI
