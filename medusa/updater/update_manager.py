# coding=utf-8

from __future__ import unicode_literals

import logging
from pathlib import Path

from github import GithubException

from medusa import app
from medusa.logger.adapters.style import BraceAdapter

from packaging.version import Version

from requests.exceptions import RequestException


log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class UpdateManager(object):

    @staticmethod
    def get_github_org():
        return app.GIT_ORG

    @staticmethod
    def get_github_repo():
        return app.GIT_REPO

    @staticmethod
    def get_update_url():
        return app.WEB_ROOT + '/home/update'

    @staticmethod
    def protected_paths(root):
        """Keep configuration and database files outside both archive installers."""
        protected = [Path(app.CONFIG_FILE).resolve()] if app.CONFIG_FILE else []
        if app.DATA_DIR:
            data = Path(app.DATA_DIR).resolve()
            if root in data.parents:
                protected.append(data)
            else:
                protected.extend(data / name for name in (app.APPLICATION_DB, app.FAILED_DB, app.CACHE_DB, app.RECOMMENDED_DB))
        return protected

    def current_version(self):
        """Get the current verion of the app."""
        raise NotImplementedError

    def newest_version(self):
        """Get the newest verion of the app."""
        raise NotImplementedError

    def is_latest_version(self):
        """Compare the current installed version with the remote version."""
        try:
            if Version(self.newest_version) > Version(self.current_version):
                return False
        except (GithubException, RequestException) as error:
            log.warning("Unable to contact GitHub, can't get latest version: {0!r}", error)

        return True
