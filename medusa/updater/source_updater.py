# coding=utf-8

from __future__ import unicode_literals

import logging
import tempfile
from itertools import islice
from pathlib import Path

from github import GithubException

from medusa import app, helpers, notifiers
from medusa.common import VERSION
from medusa.github_client import get_github_repo, get_latest_release
from medusa.logger.adapters.style import BraceAdapter
from medusa.session.core import MedusaSafeSession
from medusa.updater.release_package import discard_tree, extract_tree, file_digest, install_files
from medusa.updater.update_manager import UpdateCheckError, UpdateManager

from packaging.version import Version

from requests.exceptions import RequestException

from six import text_type


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class SourceUpdateManager(UpdateManager):
    def __init__(self):
        super(SourceUpdateManager, self).__init__()
        self.github_org = self.get_github_org()
        self.github_repo = self.get_github_repo()

        self.branch = app.BRANCH
        if app.BRANCH == '':
            self.branch = self._find_installed_branch()

        self._cur_commit_hash = app.CUR_COMMIT_HASH
        self._newest_commit_hash = None
        self._num_commits_behind = 0
        self._num_commits_ahead = 0

        self.session = MedusaSafeSession()

    def __str__(self):
        return 'Source Updater'

    @staticmethod
    def _find_installed_branch():
        return app.CUR_COMMIT_BRANCH if app.CUR_COMMIT_BRANCH else 'master'

    @property
    def current_commit_hash(self):
        return self._cur_commit_hash

    @property
    def newest_commit_hash(self):
        return self._newest_commit_hash

    @property
    def current_version(self):
        return VERSION

    @property
    def newest_version(self):
        try:
            latest_release = get_latest_release(self.github_org, self.github_repo)
            return latest_release.tag_name.lstrip('v')
        except (GithubException, RequestException, AttributeError) as error:
            raise UpdateCheckError('Unable to read the latest source version') from error

    @property
    def commits_behind(self):
        return self._num_commits_behind

    @property
    def commits_ahead(self):
        return self._num_commits_ahead

    def _newer_version(self):
        """Check the release once for untracked archives and Docker images."""
        try:
            latest = Version(self.newest_version)
            return str(latest) if latest > Version(self.current_version) else None
        except ValueError as error:
            raise UpdateCheckError('Invalid source release version') from error

    def need_update(self, target=None):
        self.branch = (app.CUR_COMMIT_BRANCH or app.BRANCH or 'master') if target is None else target
        self._cur_commit_hash = app.CUR_COMMIT_HASH
        try:
            self.check_for_update()
        except Exception as error:
            raise UpdateCheckError('Unable to check the source branch') from error

        if not self._newest_commit_hash:
            raise UpdateCheckError('No source commit found')
        if self.branch != self._find_installed_branch():
            return True

        # A version check cannot establish which commit an untracked archive
        # contains. Record a commit only after successfully installing it.
        if self.branch == 'master' and not self._cur_commit_hash:
            latest = self._newer_version()
            if not latest:
                return False
            self._set_update_text(latest)
            return True

        if self._num_commits_behind > 0 or self._num_commits_ahead > 0:
            self._set_update_text()
            return True

        return False

    def can_update(self):
        """Whether or not the update can be performed.

        :return:
        :rtype: bool
        """
        if any(Path(app.PROG_DIR).glob('.medusa-update-*')):
            log.warning('Unfinished update found; inspect the recovery directory before retrying')
            return False
        return True

    def check_for_update(self):
        """Use pygithub to ask github if there is a newer version..

        If there is a newer version it sets application's version text.

        commit_hash: hash that we're checking against
        """
        self._newest_commit_hash = None
        self._num_commits_behind = self._num_commits_ahead = 0
        gh = get_github_repo(app.GIT_ORG, app.GIT_REPO)
        switching = self.branch != self._find_installed_branch()

        # try to get the newest commit hash and commits by comparing branch and current commit
        if self._cur_commit_hash and not switching:
            try:
                branch_compared = gh.compare(base=self.branch, head=self._cur_commit_hash)
                self._newest_commit_hash = branch_compared.base_commit.sha
                self._num_commits_behind = branch_compared.behind_by
                self._num_commits_ahead = branch_compared.ahead_by
            except Exception:
                self._newest_commit_hash = None
                self._num_commits_behind = 0
                self._num_commits_ahead = 0

        # fall back and iterate over last 100 (items per page in gh_api) commits
        if not self._newest_commit_hash:
            for cur_commit in islice(gh.get_commits(sha=self.branch), 100):
                if not self._newest_commit_hash:
                    self._newest_commit_hash = cur_commit.sha
                    if switching or not self._cur_commit_hash:
                        break

                if cur_commit.sha == self._cur_commit_hash:
                    break

                # when _cur_commit_hash doesn't match anything _num_commits_behind == 100
                self._num_commits_behind += 1

        log.debug(u'cur_commit = {0}, newest_commit = {1}, num_commits_behind = {2}',
                  self._cur_commit_hash, self._newest_commit_hash, self._num_commits_behind)

    def _set_update_text(self, version=None):
        if self._num_commits_behind > 0:
            base_url = 'http://github.com/' + self.github_org + '/' + self.github_repo
            if self._newest_commit_hash:
                url = base_url + '/compare/' + self._cur_commit_hash + '...' + self._newest_commit_hash
            else:
                url = base_url + '/commits/'

            newest_text = 'There is a <a href="' + url + '" onclick="window.open(this.href); return false;">newer version available</a>'
            newest_text += " (you're " + text_type(self._num_commits_behind) + ' commit'
            if self._num_commits_behind > 1:
                newest_text += 's'
            newest_text += ' behind) &mdash; <a href="' + self.get_update_url() + '">Update Now</a>'
        else:
            url = 'http://github.com/' + self.github_org + '/' + self.github_repo + '/releases'
            newest_text = 'There is a <a href="' + url + '" onclick="window.open(this.href); return false;">newer version available</a>'
            newest_text += ' (' + (version or self.newest_version) + ') &mdash; <a href="' + self.get_update_url() + '">Update Now</a>'

        app.NEWEST_VERSION_STRING = newest_text

    def update(self):
        """Download the latest source tarball from github and installs it over the existing version."""
        if not self._newest_commit_hash:
            return False
        tar_download_url = 'https://github.com/{0}/{1}/tarball/{2}'.format(
            self.github_org, self.github_repo, self._newest_commit_hash)

        try:
            root = Path(app.PROG_DIR).resolve()
            staging = Path(tempfile.mkdtemp(prefix='.medusa-stage-', dir=str(root)))
            try:
                archive = staging / 'source.tar.gz'
                if not helpers.download_file(tar_download_url, str(archive), session=self.session):
                    log.warning('Unable to download source update for {0}', self._newest_commit_hash)
                    return False
                source = extract_tree(archive, staging / 'extracted')
                if not (source / 'start.py').is_file() or (source / 'release.json').exists():
                    raise ValueError('Expected a Medusa source archive')
                digests = {path.relative_to(source).as_posix(): file_digest(path)
                           for path in source.rglob('*') if path.is_file()}
                # Legacy installs lack a manifest. Only replace paths present
                # in the source archive, never prune files absent from it.
                existing = {name for name in digests if (root / name).is_file()}
                install_files(source, root, existing, digests, self.protected_paths(root))
            finally:
                discard_tree(staging)

            app.CUR_COMMIT_HASH = self._cur_commit_hash = self._newest_commit_hash
            app.BRANCH = app.CUR_COMMIT_BRANCH = self.branch

        except Exception as e:
            log.exception(u'Error while trying to update: {0}', e)
            return False

        # Notify update successful
        try:
            notifiers.notify_git_update(app.CUR_COMMIT_HASH or '')
        except Exception:
            log.debug(u'Unable to send update notification. Continuing the update process')
        return True

    @staticmethod
    def list_remote_branches():
        try:
            gh = get_github_repo(app.GIT_ORG, app.GIT_REPO)
            return [x.name for x in gh.get_branches() if x]
        except (GithubException, RequestException) as error:
            log.warning(u"Unable to contact github, can't check for update: {0!r}", error)
            return []
