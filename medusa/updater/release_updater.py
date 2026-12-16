"""Update packaged installations from GitHub release assets."""

import hashlib
import logging
import re
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from medusa import app
from medusa.logger.adapters.style import BraceAdapter
from medusa.updater.release_package import discard_tree, extract_package, install_package, read_manifest, release_channel
from medusa.updater.update_manager import UpdateCheckError, UpdateManager

from packaging.specifiers import SpecifierSet
from packaging.version import Version

import requests


log = BraceAdapter(logging.getLogger(__name__))
REPOSITORY = 'pymedusa/Medusa'


class ReleaseUpdateManager(UpdateManager):
    """Keep a release's code and prebuilt frontend on the same verified version."""

    def __init__(self):
        self.root = Path(app.PROG_DIR).resolve()
        self.branch = self.installed_channel
        self.release = None
        self.archive_digest = None
        self.prepared = None
        self.temporary = None
        # Do not inherit the application's option to disable TLS verification.
        self.session = requests.Session()
        self.session.verify = app.SSL_CA_BUNDLE or True
        self.session.headers.update({'User-Agent': 'Medusa release updater', 'Accept': 'application/vnd.github+json'})

    def __str__(self):
        """Identify this updater in logs and system information."""
        return 'Release Updater'

    def _installed_value(self, key):
        # Keep startup and status APIs usable while a manifest is being
        # repaired. Update operations still require a valid manifest.
        try:
            return read_manifest(self.root / 'release.json')[key]
        except (OSError, ValueError) as error:
            log.warning('Cannot read installed release metadata: {0}', error)
            return None

    @property
    def installed_channel(self):
        """Read the channel installed by the most recent successful update."""
        return self._installed_value('channel')

    @property
    def current_version(self):
        """Return the installed package version, including for preview packages."""
        return self._installed_value('application_version')

    @property
    def current_commit_hash(self):
        """Return the source commit embedded in the installed package."""
        return self._installed_value('commit')

    @property
    def newest_version(self):
        """Return the target application version once it is known."""
        if self.prepared:
            return self.prepared[1]['application_version']
        if self.release and self.branch == 'stable':
            return self.release['tag_name'][1:]
        return self.current_version

    @property
    def newest_commit_hash(self):
        """Return the verified target commit once its package is prepared."""
        return self.prepared[1]['commit'] if self.prepared else None

    @property
    def commits_behind(self):
        """Release updates do not count individual commits."""
        return 0

    @property
    def commits_ahead(self):
        """Release updates do not count individual commits."""
        return 0

    @staticmethod
    def list_remote_branches():
        """Expose package channels independently of source branches."""
        return ['stable', 'nightly']

    def _release_digest(self, release):
        if not isinstance(release, dict) or not isinstance(release.get('tag_name'), str) or release.get('draft'):
            return None
        tag = release['tag_name']
        if self.branch == 'stable':
            if release.get('prerelease') or not re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2}', tag):
                return None
        else:
            match = re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+-nightly\.([0-9]{8})', tag)
            if not release.get('prerelease') or not match:
                return None
            try:
                datetime.strptime(match.group(1), '%Y%m%d')
            except ValueError:
                return None
        name = 'medusa-{0}.tar.gz'.format(tag)
        assets = release.get('assets')
        if not isinstance(assets, list):
            return None
        matches = [asset for asset in assets if isinstance(asset, dict) and asset.get('name') == name]
        if len(matches) != 1 or matches[0].get('state') != 'uploaded':
            return None
        digest = matches[0].get('digest')
        if isinstance(digest, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
            return digest[7:]
        return None

    def need_update(self, target=None):
        """Check the selected stable/nightly channel, also allowing channel switches."""
        self.close()
        self.release = None
        self.archive_digest = None
        try:
            installed = read_manifest(self.root / 'release.json')
            channel = self.branch = installed['channel'] if target is None else release_channel(target)
            headers = {'Authorization': 'Bearer ' + app.GIT_TOKEN} if app.GIT_TOKEN else {}
            endpoint = 'releases/latest' if channel == 'stable' else 'releases?per_page=100'
            with self.session.get('https://api.github.com/repos/{0}/{1}'.format(REPOSITORY, endpoint), timeout=30, headers=headers) as response:
                response.raise_for_status()
                result = response.json()
            candidates = [result] if channel == 'stable' else result
            if not isinstance(candidates, list):
                raise UpdateCheckError('Invalid release discovery response')
            candidates = [(release, digest) for release in candidates if (digest := self._release_digest(release))]
            if not candidates:
                raise UpdateCheckError('No verifiable release found for the selected channel')
            # Nightly tags end in a validated UTC YYYYMMDD. An older release
            # may be the newest usable candidate when a digest is missing.
            release, digest = max(candidates, key=lambda candidate: candidate[0]['tag_name'][-8:])
            tag = release['tag_name']
            if installed['channel'] == channel:
                if channel == 'stable' and Version(tag[1:]) <= Version(installed['application_version']):
                    return False
                if channel == 'nightly':
                    installed_date = re.search(r'-nightly\.([0-9]{8})$', installed['version'])
                    if installed_date and tag[-8:] <= installed_date.group(1):
                        return False
            self.release = release
            self.archive_digest = digest
            if target is None:
                app.NEWEST_VERSION_STRING = (
                    'Medusa {0} is available &mdash; <a href="{1}">Update Now</a>'
                ).format(tag, self.get_update_url())
            return True
        except (requests.RequestException, ValueError, KeyError, OSError) as error:
            raise UpdateCheckError('Unable to check GitHub releases') from error

    def can_update(self):
        """Refuse containers and unsafe installations."""
        from medusa.updater.version_checker import CheckVersion
        if CheckVersion.runs_in_docker():
            return False
        try:
            installed = read_manifest(self.root / 'release.json')
            self.branch = installed['channel'] if self.branch is None else release_channel(self.branch)
            if (self.root / '.git').exists() or list(self.root.glob('.medusa-update-*')):
                raise ValueError('Git checkout or unfinished update found; inspect the installation before updating')
            return True
        except (ValueError, OSError) as error:
            log.warning('Release update unavailable: {0}', error)
            app.NEWEST_VERSION_STRING = 'A release update could not be prepared. Check the logs for the required installation steps.'
            return False

    def _download(self, destination):
        tag = self.release['tag_name']
        name = 'medusa-{0}.tar.gz'.format(tag)
        digest = hashlib.sha256()
        url = 'https://github.com/{0}/releases/download/{1}/{2}'.format(REPOSITORY, quote(tag, safe=''), quote(name, safe=''))
        with self.session.get(url, stream=True, timeout=(15, 120)) as response:
            response.raise_for_status()
            size = 0
            started = time.monotonic()
            with destination.open('wb') as output:
                for chunk in response.iter_content(1024 * 1024):
                    size += len(chunk)
                    if size > 512 * 1024 * 1024 or time.monotonic() - started > 600:
                        raise ValueError('Release download exceeds the size limit')
                    output.write(chunk)
                    digest.update(chunk)
        if digest.hexdigest() != self.archive_digest:
            raise ValueError('Release archive does not match the GitHub SHA-256 digest')

    def _nightly_commit(self):
        tag = self.release['tag_name']
        # Resolve the dated tag instead of trusting target_commitish, which
        # GitHub may return as a branch name even for an existing tag.
        headers = {'Authorization': 'Bearer ' + app.GIT_TOKEN} if app.GIT_TOKEN else {}
        url = 'https://api.github.com/repos/{0}/commits/{1}'.format(REPOSITORY, quote(tag, safe=''))
        with self.session.get(url, timeout=30, headers=headers) as response:
            response.raise_for_status()
            commit = response.json()['sha']
        if not isinstance(commit, str) or not re.fullmatch(r'[a-f0-9]{40}', commit):
            raise ValueError('Invalid nightly source commit')
        return commit

    def prepare(self):
        """Download and validate the release before touching live files."""
        if self.prepared:
            return self.prepared
        if not self.release or not self.archive_digest:
            raise ValueError('No release selected')
        try:
            self.temporary = Path(tempfile.mkdtemp(prefix='.medusa-stage-', dir=str(self.root)))
            archive = self.temporary / 'package.tar.gz'
            self._download(archive)
            verified_commit = self._nightly_commit() if self.branch == 'nightly' else None
            source, manifest = extract_package(archive, self.temporary / 'extracted')
            if manifest['version'] != self.release['tag_name'] or manifest['channel'] != self.branch:
                raise ValueError('Release version does not match the selected GitHub tag')
            if self.branch == 'stable' and manifest['version'] != 'v' + manifest['application_version']:
                raise ValueError('Stable tag does not match the application version')
            if self.branch == 'nightly':
                if not manifest['version'].startswith('v' + manifest['application_version'] + '-nightly.'):
                    raise ValueError('Nightly tag does not match the application version')
                if manifest['commit'] != verified_commit:
                    raise ValueError('Nightly package does not match its verified commit')
            current = read_manifest(self.root / 'release.json')
            if self.branch == current['channel'] == 'stable' and Version(manifest['application_version']) <= Version(current['application_version']):
                raise ValueError('Refusing a release downgrade')
            if Version('.'.join(map(str, sys.version_info[:3]))) not in SpecifierSet(manifest['requires_python']):
                raise ValueError('The new release requires Python {0}'.format(manifest['requires_python']))
            self.prepared = (source, manifest)
            return self.prepared
        except BaseException:
            self.close()
            raise

    @property
    def preview_identity(self):
        """Identify the verified package without retaining staging files across requests."""
        manifest = self.prepared[1]
        return dict(channel=manifest['channel'], tag=manifest['version'],
                    commit=manifest['commit'], sha256=self.archive_digest)

    def database_range(self):
        """Read database compatibility from the verified release metadata."""
        manifest = self.prepare()[1]
        return manifest['minimum_database_version'], manifest['database_version']

    def update(self):
        """Install the prepared release, preserving user data and rolling back errors."""
        if not self.can_update():
            return False
        try:
            if not self.release and not self.need_update():
                return False
            source, manifest = self.prepare()
            current = read_manifest(self.root / 'release.json')
            install_package(source, self.root, current, manifest, protected=self.protected_paths(self.root))
            app.CUR_COMMIT_HASH = manifest['commit']
            app.CUR_COMMIT_BRANCH = manifest['channel']
            app.BRANCH = manifest['channel']
            log.info('Installed Medusa {0}; restart to use the new version', manifest['version'])
            return True
        except (UpdateCheckError, ValueError, KeyError, OSError, tarfile.TarError, requests.RequestException) as error:
            log.exception('Release update failed: {0}', error)
            return False
        finally:
            self.close()

    def close(self):
        """Discard downloaded staging files; rollback copies are managed separately."""
        if self.temporary:
            discard_tree(self.temporary)
        self.temporary = None
        self.prepared = None
