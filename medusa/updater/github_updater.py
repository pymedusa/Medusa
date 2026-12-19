# coding=utf-8

from __future__ import unicode_literals

import logging
import os
import platform
import re
import subprocess
from pathlib import Path

from medusa import app, notifiers
from medusa.logger.adapters.style import BraceAdapter
from medusa.updater.update_manager import UpdateCheckError, UpdateManager

from six import text_type


ERROR_MESSAGE = ('Unable to find your git executable. Set git executable path in Advanced Settings '
                 'OR shutdown application and delete your .git folder and run from source to enable updates.')

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class GitUpdateManager(UpdateManager):
    def __init__(self):
        super(GitUpdateManager, self).__init__()
        self._git_path = self._find_working_git()
        self.github_org = self.get_github_org()
        self.github_repo = self.get_github_repo()
        self.branch = self._find_installed_branch()
        self._switch_from = None

        self._cur_commit_hash = None
        self._newest_commit_hash = None
        self._num_commits_behind = 0
        self._num_commits_ahead = 0

    def __str__(self):
        return 'GitHub Updater'

    @property
    def current_commit_hash(self):
        return self._cur_commit_hash

    @property
    def newest_commit_hash(self):
        return self._newest_commit_hash

    @property
    def current_version(self):
        if not self.update_commit_hash():
            return None
        cur_version = self._run_git(self._git_path, ['describe', '--tags', '--abbrev=0', self._cur_commit_hash])[0]
        if cur_version:
            return cur_version.lstrip('v')

    @property
    def newest_version(self):
        if not self.update_newest_commit_hash():
            return None
        new_version = self._run_git(self._git_path, ['describe', '--tags', '--abbrev=0', self._newest_commit_hash])[0]
        if new_version:
            return new_version.lstrip('v')

    @property
    def commits_behind(self):
        return self._num_commits_behind

    @property
    def commits_ahead(self):
        return self._num_commits_ahead

    def _find_working_git(self):
        test_cmd = ['version']
        main_git = 'git'

        if app.GIT_PATH:
            if os.path.isfile(app.GIT_PATH):
                main_git = app.GIT_PATH
            else:
                log.warning(u'Invalid git path {0} specified. Using default instead', app.GIT_PATH)

        log.debug(u'Checking if we can use git commands: {0} {1}', main_git, test_cmd)
        _, _, exit_status = self._run_git(main_git, test_cmd)

        if exit_status == 0:
            log.debug(u'Using: {0}', main_git)
            return main_git
        else:
            log.debug(u'Not using: {0}', main_git)

        # trying alternatives
        alternative_git = []

        # osx people who start sr from launchd have a broken path, so try a hail-mary attempt for them
        if platform.system().lower() == 'darwin':
            alternative_git.append('/usr/local/git/bin/git')

        if platform.system().lower() == 'windows':
            if main_git != main_git.lower():
                alternative_git.append(main_git.lower())

        if alternative_git:
            log.debug(u'Trying known alternative git locations')

            for cur_git in alternative_git:
                log.debug(u'Checking if we can use git commands: {0} {1}', cur_git, test_cmd)
                _, _, exit_status = self._run_git(cur_git, test_cmd)

                if exit_status == 0:
                    log.debug(u'Using: {0}', cur_git)
                    return cur_git
                else:
                    log.debug(u'Not using: {0}', cur_git)

    def _run_git(self, git_path, args):
        output = err = exit_status = None

        if not git_path:
            git_path = self._find_working_git()
            if git_path:
                self._git_path = git_path
            else:
                # Warn user only if he has version check enabled
                if app.VERSION_NOTIFY:
                    log.warning(u"No git specified, can't use git commands")
                    app.NEWEST_VERSION_STRING = ERROR_MESSAGE
                exit_status = 1
                return output, err, exit_status

        # If we have a valid git remove the git warning
        # String will be updated as soon we check github
        app.NEWEST_VERSION_STRING = None
        command = [git_path, *args]
        # Git can echo credentials from a configured URL on failure.
        remote_operation = args[0] in ('fetch', 'ls-remote')
        cmd = args[0] if remote_operation else command

        try:
            log.debug(u'Executing {cmd} in {dir}', {'cmd': cmd, 'dir': app.PROG_DIR})
            p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 cwd=app.PROG_DIR)
            output, err = p.communicate()
            exit_status = p.returncode

            # Convert bytes to string in python3
            if isinstance(output, (bytes, bytearray)):
                output = output.decode('utf-8', errors='replace')

            if remote_operation and exit_status:
                output = 'Remote operation failed'
            elif output and '-z' not in args:
                output = output.strip()

        except OSError:
            log.info(u"Command {cmd} didn't work", {'cmd': cmd})
            exit_status = 1

        if exit_status == 0:
            log.debug(u'{cmd} : returned successful', {'cmd': cmd})

        elif exit_status == 1:
            if output:
                if 'stash' in output:
                    log.warning(u"Enable 'git reset' in settings or stash your changes in local files")
                else:
                    log.warning(u'{cmd} returned : {output}', {'cmd': cmd, 'output': output})
            else:
                log.warning(u'{cmd} returned no data', {'cmd': cmd})

        elif exit_status in (128, 129):
            log.warning('{cmd} returned ({status}) : {output}',
                        {'cmd': cmd, 'status': exit_status, 'output': output})

        else:
            log.warning(u'{cmd} returned : {output}. Treat as error for now', {'cmd': cmd, 'output': output})
            exit_status = 1

        return output, err, exit_status

    def update_commit_hash(self):
        """Attempt to set the hash of the currently installed version of the application.

        Uses git to get commit version.
        """
        output, _, exit_status = self._run_git(self._git_path, ['rev-parse', 'HEAD'])

        if exit_status == 0 and output:
            cur_commit_hash = output.strip()
            if not re.fullmatch('[0-9a-f]{40}', cur_commit_hash):
                log.warning(u"Output doesn't look like a hash, not using it")
                return False

            self._cur_commit_hash = cur_commit_hash
            app.CUR_COMMIT_HASH = cur_commit_hash
            return True

        return False

    @staticmethod
    def _fetch_source():
        # Older installs always save the default URL, even with a named remote.
        # Honor explicit URL overrides without editing a checkout's Git config.
        if app.GIT_REMOTE_URL and app.GIT_REMOTE_URL != app.APPLICATION_URL:
            return app.GIT_REMOTE_URL, 'refs/medusa/updates'
        return app.GIT_REMOTE, 'refs/remotes/' + app.GIT_REMOTE

    def update_newest_commit_hash(self):
        # Fetch exactly the selected remote branch without changing shared
        # repository configuration or the current branch's upstream.
        remote, namespace = self._fetch_source()
        ref = '{0}/{1}'.format(namespace, self.branch)
        refspec = '+refs/heads/{0}:{1}'.format(self.branch, ref)
        _, _, exit_status = self._run_git(self._git_path, ['fetch', '--', remote, refspec])
        if exit_status != 0:
            log.warning(u"Unable to fetch the selected branch, can't check for update")
            return False

        output, _, exit_status = self._run_git(self._git_path, ['rev-parse', '--verify', '--quiet', ref])

        if exit_status == 0 and output:
            cur_commit_hash = output.strip()
            if not re.fullmatch('[0-9a-f]{40}', cur_commit_hash):
                log.debug(u"Output doesn't look like a hash, not using it")
                return False
            else:
                self._newest_commit_hash = cur_commit_hash
                return True
        else:
            log.debug(u"git didn't return newest commit hash")
            return False

    def _find_installed_branch(self):
        branch_info, _, exit_status = self._run_git(self._git_path, ['symbolic-ref', '-q', 'HEAD'])
        if exit_status == 0 and branch_info:
            branch = branch_info.strip().replace('refs/heads/', '', 1)
            if branch:
                app.BRANCH = branch
                return branch
        return ''

    def check_for_update(self):
        """Use git commands to check if there is a newer version that the provided commit hash."""
        self._num_commits_behind = self._num_commits_ahead = 0
        self._newest_commit_hash = None
        if not self.update_commit_hash() or not self.update_newest_commit_hash():
            raise UpdateCheckError('Unable to resolve Git update commits')

        # get number of commits behind and ahead (option --count not supported git < 1.7.2)
        output, _, exit_status = self._run_git(self._git_path, ['rev-list', '--left-right', self._newest_commit_hash + '...HEAD'])
        if exit_status:
            raise UpdateCheckError('Unable to compare Git commits')
        self._num_commits_behind = output.count('<')
        self._num_commits_ahead = output.count('>')

        log.debug(u'cur_commit = {0}, newest_commit = {1}, num_commits_behind = {2}, num_commits_ahead = {3}',
                  self._cur_commit_hash, self._newest_commit_hash, self._num_commits_behind, self._num_commits_ahead)

    def prepare_checkout(self, branch):
        """Resolve an explicit branch switch before checking its database limits."""
        self._newest_commit_hash = None
        self._num_commits_behind = self._num_commits_ahead = 0
        self._switch_from = self._find_installed_branch()
        if not self._switch_from or branch == self._switch_from:
            return False
        if not isinstance(branch, str) or not branch or branch.startswith('-') or branch == 'HEAD' or '\x00' in branch:
            return False
        if self._run_git(self._git_path, ['check-ref-format', 'refs/heads/' + branch])[2]:
            return False
        self.branch = branch
        if not self.update_commit_hash() or not self.update_newest_commit_hash():
            raise UpdateCheckError('Unable to resolve the requested Git branch')
        return True

    def need_update(self, target=None):
        if target is not None:
            return self.prepare_checkout(target)
        self._switch_from = None
        self.branch = self._find_installed_branch()
        if not self.branch:
            raise UpdateCheckError('Unable to determine the current Git branch')
        self.check_for_update()

        if self._num_commits_behind > 0 or self._num_commits_ahead > 0:
            self._set_update_text()
            return True

        return False

    @property
    def update_block_reason(self):
        """An ahead-only checkout has no incoming commits, even with reset enabled."""
        if self._num_commits_ahead:
            if not self._num_commits_behind:
                return 'Local branch is ahead of the remote. No update is available.'
            if not self._is_hard_reset_allowed():
                return 'Local and remote branches have diverged. Resolve the local commits before updating.'
        return None

    def _set_update_text(self):
        newest_text = self.update_block_reason
        if newest_text:
            log.warning(newest_text)
        else:
            base_url = 'http://github.com/' + self.github_org + '/' + self.github_repo
            if self._newest_commit_hash:
                url = base_url + '/compare/' + self._cur_commit_hash + '...' + self._newest_commit_hash
            else:
                url = base_url + '/commits/'

            newest_text = 'There is a <a href="' + url + '" onclick="window.open(this.href); return false;">newer version available</a> '
            newest_text += " (you're " + text_type(self._num_commits_behind) + ' commit'
            if self._num_commits_behind > 1:
                newest_text += 's'
            newest_text += ' behind'
            if self._num_commits_ahead > 0:
                newest_text += ' and {ahead} commit{s} ahead'.format(ahead=self._num_commits_ahead,
                                                                     s='s' if self._num_commits_ahead > 1 else '')
            newest_text += ') &mdash; <a href="' + self.get_update_url() + '">Update Now</a>'

        app.NEWEST_VERSION_STRING = newest_text

    def can_update(self):
        """Only offer an update that can actually be installed."""
        return self.update_block_reason is None

    def automatic_skip_reason(self):
        """Explain why an unattended update would be unsafe."""
        if self._num_commits_ahead:
            return 'Automatic update skipped because the branch has local commits.'
        output, _, status = self._run_git(self._git_path, ['status', '--porcelain', '--untracked-files=no'])
        if status:
            return 'Automatic update skipped because Git could not check the working tree.'
        if output:
            return 'Automatic update skipped because tracked files have local changes.'
        return None

    @staticmethod
    def _checkout_paths(paths):
        """Yield checkout-relative paths for each symlink hop and its destination."""
        root = Path(app.PROG_DIR).resolve()
        for path in filter(None, paths):
            location = Path(path).absolute()
            # resolve() alone loses intermediate links that git clean can remove.
            pending = list(reversed(location.parts))
            current = Path(pending.pop())
            hops = 0
            while pending:
                part = pending.pop()
                if part == '..':
                    current = current.parent
                    continue
                current = current / part
                if current.is_symlink():
                    hops += 1
                    if hops > 40:
                        raise OSError('Too many symlinks in update path')
                    if root in current.parents:
                        yield current.relative_to(root)
                    target = current.readlink()
                    current = current.parent
                    pending.extend(reversed(target.parts))
            destination = location.resolve()
            if root in destination.parents:
                yield destination.relative_to(root)

    def _user_paths_are_safe(self):
        """Reject index or incoming tree conflicts with user files and their parents."""
        try:
            paths = self.protected_paths(Path(app.PROG_DIR).resolve())
            paths.append(app.CONFIG_FILE)
            if app.DATA_DIR:
                paths.append(Path(app.DATA_DIR) / app.BACKUP_DIR)
            locations = set(self._checkout_paths(paths))
        except (OSError, RuntimeError) as error:
            log.warning('Cannot verify Git update paths: {0}', error)
            return False
        if not locations:
            return True
        # A hard reset can replace even ignored files outside the clean folders.
        protected = {item.as_posix().casefold() for path in locations for item in (path, *path.parents)}
        prefixes = tuple(path.as_posix().casefold() + '/' for path in locations)
        files, _, status = self._run_git(self._git_path, [
            'ls-files', '-z', '--cached', '--with-tree=' + self._newest_commit_hash
        ])
        if status or any(name.casefold() in protected or name.casefold().startswith(prefixes) for name in files.split('\0')):
            log.warning('Cannot safely update Git checkout with the configured data or configuration paths')
            return False
        return True

    def _checkout(self):
        """Switch to the checked commit without discarding edits or local history."""
        if self.automatic_skip_reason():
            return False
        ref = 'refs/heads/' + self.branch
        _, _, status = self._run_git(self._git_path, ['show-ref', '--verify', '--quiet', ref])
        if status == 0:
            if self._run_git(self._git_path, ['merge-base', '--is-ancestor', ref, self._newest_commit_hash])[2]:
                log.warning('Refusing to discard local commits on branch {0}', self.branch)
                return False
        elif status != 1:
            return False
        command = ['checkout', '--no-overwrite-ignore', '--no-track', '-B', self.branch, self._newest_commit_hash]
        _, _, status = self._run_git(self._git_path, command)
        # Git propagates a post-checkout hook failure after switching branches.
        if self._find_installed_branch() != self.branch:
            return False
        app.CUR_COMMIT_BRANCH = self.branch
        if not self.update_commit_hash() or self._cur_commit_hash != self._newest_commit_hash:
            return False
        if status:
            if self.automatic_skip_reason():
                return False
            log.warning('Git checkout returned {0} but the verified branch and commit are installed', status)
        return True

    def update(self, automatic=False):
        """Apply the fetched commit that passed the database check."""
        if (self._switch_from or self.branch) != self._find_installed_branch():
            return False
        if not re.fullmatch('[0-9a-f]{40}', self._newest_commit_hash or '') or not self._user_paths_are_safe():
            return False

        switching = self._switch_from is not None
        if switching:
            if automatic or not self._checkout():
                return False
            self._switch_from = None
        elif not automatic and self._is_hard_reset_allowed():
            if not self.reset():
                return False
            self.clean()
        else:
            # Scheduled updates and checkouts containing user data in source
            # folders must stop on conflicts instead of discarding local files.
            command = ['merge', '--ff-only', '--no-overwrite-ignore', self._newest_commit_hash]
            _, _, exit_status = self._run_git(self._git_path, command)
            if exit_status != 0:
                return False

        if not switching and (not self.update_commit_hash() or self._cur_commit_hash != self._newest_commit_hash):
            return False
        if app.NOTIFY_ON_UPDATE:
            try:
                notifiers.notify_git_update(app.CUR_COMMIT_HASH or '')
            except Exception:
                log.debug(u'Unable to send update notification. Continuing the update process')
        return True

    @staticmethod
    def _clean_folders():
        return (app.LIB_FOLDER, app.LIB2_FOLDER, app.LIB3_FOLDER, app.EXT_FOLDER,
                app.EXT2_FOLDER, app.EXT3_FOLDER, app.SRC_FOLDER, app.STATIC_FOLDER) + app.LEGACY_SRC_FOLDERS

    def _is_hard_reset_allowed(self):
        """Avoid both hard reset and clean when source folders contain user data."""
        if not app.GIT_RESET or (app.GIT_RESET_BRANCHES and app.BRANCH not in app.GIT_RESET_BRANCHES):
            return False

        paths = [app.DATA_DIR, app.CONFIG_FILE, app.CACHE_DIR, app.LOG_DIR]
        if app.DATA_DIR:
            paths.append(os.path.join(app.DATA_DIR, app.BACKUP_DIR))
        folders = {name.casefold() for name in self._clean_folders()}
        try:
            return not any(path.parts[0].casefold() in folders for path in self._checkout_paths(paths))
        except (OSError, RuntimeError) as error:
            log.warning('Cannot verify Git cleanup paths, skipping hard reset: {0}', error)
            return False

    def clean(self):
        """Remove untracked files from the source folders after a permitted reset."""
        folders = self._clean_folders()
        _, _, exit_status = self._run_git(self._git_path, ['clean', '-d', '-f', '-x', '--', *folders])

        return exit_status

    def reset(self):
        """Call git reset --hard to perform a hard reset."""
        _, _, exit_status = self._run_git(self._git_path, ['reset', '--hard', self._newest_commit_hash])
        if exit_status == 0:
            return True

    def list_remote_branches(self):
        self.branch = self._find_installed_branch()
        remote, _ = self._fetch_source()
        branches, _, exit_status = self._run_git(self._git_path, ['ls-remote', '--heads', '--', remote])
        if exit_status == 0 and branches:
            return re.findall(r'refs/heads/(.*)', branches)
        return []
