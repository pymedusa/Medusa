# coding=utf-8

from __future__ import unicode_literals

import datetime
import logging
import os
import re
import tempfile
import threading
import time
from builtins import object
from logging import DEBUG, WARNING

from medusa import app, db, helpers, ui
from medusa.logger.adapters.style import BraceAdapter
from medusa.session.core import MedusaSafeSession
from medusa.updater.docker_updater import DockerUpdateManager
from medusa.updater.github_updater import GitUpdateManager
from medusa.updater.release_updater import ReleaseUpdateManager
from medusa.updater.source_updater import SourceUpdateManager
from medusa.updater.update_manager import UpdateCheckError


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())
_UPDATE_LOCK = threading.Lock()


class CheckVersion(object):
    """Version check class meant to run as a thread object with the sr scheduler."""

    def __init__(self):
        self.amActive = False
        self.update_notice = None
        self.update_skip_reason = None
        self.updater = self.find_install_type()
        self.session = MedusaSafeSession()

    def run(self, force=False):

        self.amActive = True

        broken_providers = helpers.get_broken_providers()
        if broken_providers is not None and broken_providers != app.BROKEN_PROVIDERS:
            app.BROKEN_PROVIDERS = broken_providers
            try:
                app.instance.save_config()
            except OSError as error:
                log.warning('Unable to save the updated broken-provider list: {0!r}', error)

        # Update remote branches and store in app.GIT_REMOTE_BRANCHES
        self.list_remote_branches()

        if self.updater:
            # set current branch version
            app.BRANCH = self.get_branch()

            try:
                available = self.check_for_new_version(force)
            except UpdateCheckError as error:
                log.warning('Update check failed: {0}', error)
                available = False
            if available and app.AUTO_UPDATE:
                if self.update(automatic=True):
                    log.info(u'Update was successful!')
                    ui.notifications.message('Update was successful')
                    app.events.put(app.events.SystemEvent.RESTART)
                elif self.update_skip_reason:
                    log.warning(self.update_skip_reason)
                    ui.notifications.message(self.update_skip_reason)
                else:
                    log.info(u'Update failed!')
                    ui.notifications.message('Update failed!')

            self.check_for_new_news(force)

        self.amActive = False

    def run_backup_if_safe(self, preview=None):
        if self.runs_in_docker() or self.safe_to_update() is not True:
            return False
        if preview is not None and preview != self.updater.preview_identity:
            log.warning('The selected release has changed. Check the channel again before switching.')
            return False
        return self._runbackup() is True

    def _runbackup(self):
        # Do a system backup before update
        log.info(u'Config backup in progress...')
        ui.notifications.message('Backup', 'Config backup in progress...')
        try:
            backup_dir = os.path.join(app.DATA_DIR, app.BACKUP_DIR)
            if not os.path.isdir(backup_dir):
                os.mkdir(backup_dir)

            if self._backup(backup_dir):
                log.info(u'Config backup successful')
                ui.notifications.message('Backup', 'Config backup successful')
                return True
            else:
                log.warning(u'Config backup failed')
                ui.notifications.message('Backup', 'Config backup failed')
                return False
        except Exception as e:
            log.error(u'Update: Config backup failed. Error: {0!r}', e)
            ui.notifications.message('Backup', 'Config backup failed')
            return False

    @staticmethod
    def _keeplatestbackup(backup_dir, current):
        # Local timestamps in filenames can go backwards when daylight saving ends.
        # Always keep the new archive and the most recently written previous one.
        pattern = re.escape(app.BACKUP_FILENAME).replace(re.escape('{timestamp}'), r'\d{14}')
        previous = []
        with os.scandir(backup_dir) as entries:
            for entry in entries:
                if entry.name != current and re.fullmatch(pattern, entry.name) and entry.is_file(follow_symlinks=False):
                    previous.append((entry.stat(follow_symlinks=False).st_mtime_ns, entry.path))
        for _, path in sorted(previous)[:-1]:
            os.remove(path)

    # TODO: Merge with backup in helpers
    @staticmethod
    def _backup(backup_dir=None):
        if not backup_dir:
            return False

        source = [
            os.path.join(app.DATA_DIR, app.APPLICATION_DB),
            app.CONFIG_FILE
        ]

        if app.BACKUP_CACHE_DB:
            source += [
                os.path.join(app.DATA_DIR, app.FAILED_DB),
                os.path.join(app.DATA_DIR, app.CACHE_DB),
                os.path.join(app.DATA_DIR, app.RECOMMENDED_DB)
            ]

        target = os.path.join(backup_dir, app.BACKUP_FILENAME.format(timestamp=time.strftime('%Y%m%d%H%M%S')))

        if app.BACKUP_CACHE_FILES:
            for (path, dirs, files) in os.walk(app.CACHE_DIR, topdown=True):
                for dirname in dirs:
                    if path == app.CACHE_DIR and dirname not in ['images']:
                        dirs.remove(dirname)
                for filename in files:
                    source.append(os.path.join(path, filename))

        with tempfile.TemporaryDirectory(dir=backup_dir) as staging:
            archive = os.path.join(staging, 'backup.zip')
            if not helpers.backup_config_zip(source, archive, app.DATA_DIR):
                return False
            os.replace(archive, target)
        CheckVersion._keeplatestbackup(backup_dir, os.path.basename(target))
        return True

    def safe_to_update(self):
        """Verify if it's safe to update."""
        def db_safe(self):
            message = {
                'equal': {
                    'type': DEBUG,
                    'text': u'We can proceed with the update. New update has same DB version'},
                'upgrade': {
                    'type': DEBUG,
                    'text': u'We can proceed with the update. New update has a new DB version'},
                'downgrade': {
                    'type': WARNING,
                    'text': u"We can't proceed with the update. New update has an old DB version. It's not possible to downgrade"},
            }
            try:
                result = self.getDBcompare()
                if result in message:
                    log.log(message[result]['type'], message[result]['text'])  # unpack the result message into a log entry
                else:
                    log.warning(u"We can't proceed with the update. Unable to check remote DB version. Error: {0}", result)
                return result in ['equal', 'upgrade']  # add future True results to the list
            except Exception as error:
                log.error(u"We can't proceed with the update. Unable to compare DB version. Error: {0!r}", error)
                return False

        def postprocessor_safe():
            if not app.post_processor_scheduler.action.amActive:
                log.debug(u'We can proceed with the update. Post-Processor is not running')
                return True
            else:
                log.debug(u"We can't proceed with the update. Post-Processor is running")
                return False

        def showupdate_safe():
            if app.show_update_scheduler.action.amActive:
                log.debug(u"We can't proceed with the update. Shows are being updated")
                return False

            if app.episode_update_scheduler.action.amActive:
                log.debug(u"We can't proceed with the update. Episodes are being updated")
                return False

            log.debug(u'We can proceed with the update. Shows or episodes are not being updated')
            return True

        db_safe = db_safe(self)
        postprocessor_safe = postprocessor_safe()
        showupdate_safe = showupdate_safe()

        if db_safe and postprocessor_safe and showupdate_safe:
            log.debug(u'Proceeding with auto update')
            return True
        else:
            log.debug(u'Auto update aborted')
            return False

    @staticmethod
    def _database_range(source):
        """Require one literal assignment for each database limit in main_db.py."""
        bounds = {}
        for key, value in re.findall(r'^(MIN|MAX)_DB_VERSION[ \t]*=([^#\r\n]*)', source, re.MULTILINE):
            if key in bounds or not re.fullmatch(r'[0-9]+', value.strip()):
                raise ValueError('Invalid database version limit: {0}'.format(key))
            bounds[key] = int(value)
        if len(bounds) != 2 or bounds['MIN'] > bounds['MAX']:
            raise ValueError('Missing or inconsistent database version limits')
        return bounds['MIN'], bounds['MAX']

    def preview_update(self, branch=None):
        """Return compatibility and the verified package identity, then discard the preview files."""
        try:
            status = self.getDBcompare(branch=branch)
            if status not in ('upgrade', 'equal', 'downgrade'):
                log.warning('Unable to compare database versions for checkout: {0}', status)
                return {'status': 'error', 'message': 'General exception'}
            result = {'status': 'success', 'message': status}
            if branch is not None and isinstance(self.updater, ReleaseUpdateManager):
                result['preview'] = self.updater.preview_identity
            return result
        finally:
            if isinstance(self.updater, ReleaseUpdateManager):
                self.updater.close()

    def getDBcompare(self, branch=None):
        """
        Compare the current DB version with the new branch version.

        :return: 'upgrade', 'equal', or 'downgrade'
        """
        try:
            if branch is not None and not self.need_update(branch):
                return 'Could not resolve the selected update'
            if isinstance(self.updater, ReleaseUpdateManager):
                if not self.updater.release:
                    self.updater.need_update()
                minimum, maximum = self.updater.database_range()
            else:
                if not self.updater.newest_commit_hash:
                    self.updater.need_update()
                cur_hash = self.updater.newest_commit_hash
                if not re.fullmatch('[0-9a-f]{40}', cur_hash or ''):
                    return 'Could not resolve the update commit'

                check_url = 'https://raw.githubusercontent.com/{org}/{repo}/{commit}/medusa/databases/main_db.py'.format(
                    org=app.GIT_ORG, repo=app.GIT_REPO, commit=cur_hash)
                response = self.session.get(check_url)
                if not response or not response.ok:
                    return 'Could not retrieve the database version'

                minimum, maximum = self._database_range(response.text)

            current, minor = db.DBConnection().checkDBVersion()
            if current is None or minor is None:
                return 'Could not compare database versions, aborting'
            if current < minimum:
                return 'The installed database is too old for this release'
            if current > maximum:
                return 'downgrade'
            return 'equal' if current == maximum else 'upgrade'
        except Exception as e:
            return repr(e)

    def find_install_type(self):
        """
        Determine how this copy of Medusa was installed.

        :return: type of installation. Possible values are:
            'docker': any docker build
            'git': running from source using git
            'source': running from source without git
        """
        if self.runs_in_docker():
            return DockerUpdateManager()
        elif os.path.exists(os.path.join(app.PROG_DIR, u'.git')):
            return GitUpdateManager()
        elif os.path.isfile(os.path.join(app.PROG_DIR, 'release.json')):
            return ReleaseUpdateManager()

        return SourceUpdateManager()

    def check_for_new_version(self, force=False):
        """
        Check the internet for a newer version.

        :force: if true the VERSION_NOTIFY setting will be ignored and a check will be forced
        :return: bool, True for new version or False for no new version.
        """
        self.update_notice = None
        if not self.updater or (not app.VERSION_NOTIFY and not app.AUTO_UPDATE and not force):
            log.info(u'Version checking is disabled, not checking for the newest version')
            app.NEWEST_VERSION_STRING = None
            return False

        # checking for updates
        if not app.AUTO_UPDATE:
            log.info(u'Checking for updates using {0}', self.updater)

        app.NEWEST_VERSION_STRING = None
        if not self.need_update():
            if force:
                ui.notifications.message('No update needed')
                log.info(u'No update needed')

            # no updates needed
            return False

        if self.updater.can_update():
            return True
        if isinstance(self.updater, GitUpdateManager):
            self.update_notice = self.updater.update_block_reason
        elif not isinstance(self.updater, DockerUpdateManager):
            self.update_notice = 'Update unavailable. Check the logs before retrying.'
        return False

    def check_for_new_news(self, force=False):
        """
        Check GitHub for the latest news.

        :return: unicode, a copy of the news
        :force: ignored
        """
        # Grab a copy of the news
        log.debug(u'Checking GitHub for latest news.')
        response = self.session.get(app.NEWS_URL)
        if not response or not response.text:
            log.debug(u'Could not load news from URL: {0}', app.NEWS_URL)
            return

        try:
            last_read = datetime.datetime.strptime(app.NEWS_LAST_READ, '%Y-%m-%d')
        except ValueError:
            log.warning(u'Invalid news last read date: {0}', app.NEWS_LAST_READ)
            last_read = 0

        news = response.text
        app.NEWS_UNREAD = 0
        got_latest = False
        for match in re.finditer(r'^####\s*(\d{4}-\d{2}-\d{2})\s*####', news, re.M):
            if not got_latest:
                got_latest = True
                app.NEWS_LATEST = match.group(1)

            try:
                if datetime.datetime.strptime(match.group(1), '%Y-%m-%d') > last_read:
                    app.NEWS_UNREAD += 1
            except ValueError:
                log.warning(u'Unable to match latest news date. Repository news date: {0}', match.group(1))
                pass

        return news

    def need_update(self, branch=None):
        if self.updater:
            return self.updater.need_update(target=branch)
        return False

    def update(self, branch=None, automatic=False, preview=None):
        self.update_skip_reason = None
        if self.runs_in_docker() or not self.updater:
            return False
        if not _UPDATE_LOCK.acquire(blocking=False):
            log.warning('An update is already in progress')
            return False
        try:
            if not self.need_update(branch):
                return False
            if automatic and isinstance(self.updater, GitUpdateManager):
                self.update_skip_reason = self.updater.automatic_skip_reason()
                if self.update_skip_reason:
                    return False
            if self.updater.can_update():
                if automatic:
                    log.info(u'New update found, starting auto-updater ...')
                    ui.notifications.message('New update found, starting auto-updater')
                switching = branch is not None and isinstance(self.updater, ReleaseUpdateManager)
                if switching and not isinstance(preview, dict):
                    log.warning('A verified release preview is required to switch channels')
                    return False
                if self.run_backup_if_safe(preview if switching else None):
                    if isinstance(self.updater, GitUpdateManager):
                        return self.updater.update(automatic=automatic)
                    return self.updater.update()
        except UpdateCheckError as error:
            log.warning('Update check failed: {0}', error)
            return False
        finally:
            if isinstance(self.updater, ReleaseUpdateManager):
                self.updater.close()
            _UPDATE_LOCK.release()

        return False

    def list_remote_branches(self):
        if self.updater:
            app.GIT_REMOTE_BRANCHES = self.updater.list_remote_branches()
        return app.GIT_REMOTE_BRANCHES

    def get_branch(self):
        if isinstance(self.updater, ReleaseUpdateManager):
            return self.updater.installed_channel
        if isinstance(self.updater, SourceUpdateManager) and not isinstance(self.updater, DockerUpdateManager):
            return app.CUR_COMMIT_BRANCH or self.updater.branch
        if self.updater:
            return self.updater.branch

    @staticmethod
    def runs_in_docker():
        """
        Check if Medusa is run in a docker container.

        If run in a container, we don't want to use the auto update feature, but just want to inform the user
        there is an update available. The user can update through getting the latest docker tag.
        """
        if app.RUNS_IN_DOCKER is not None:
            return app.RUNS_IN_DOCKER

        try:
            path = '/.dockerenv'
            if os.path.isfile(path) or os.path.isfile('/run/.containerenv'):
                app.RUNS_IN_DOCKER = True
                return True
        except (EnvironmentError, OSError) as error:
            log.info(u'Tried to check the path {path} if we are running in a docker container, '
                     u'but an error occurred: {error}', {'path': path, 'error': error})

        if os.environ.get('MEDUSA_COMMIT_HASH') and os.environ.get('MEDUSA_COMMIT_BRANCH'):
            app.RUNS_IN_DOCKER = True
            return True

        return False
