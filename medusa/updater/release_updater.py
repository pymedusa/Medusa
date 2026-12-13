"""Update packaged installations from attested GitHub release assets."""

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from medusa import app
from medusa.logger.adapters.style import BraceAdapter
from medusa.updater.release_package import extract_package, install_package, read_manifest
from medusa.updater.update_manager import UpdateManager

from packaging.specifiers import SpecifierSet
from packaging.version import Version

import requests


log = BraceAdapter(logging.getLogger(__name__))
REPOSITORY = 'pymedusa/Medusa'
WORKFLOW = '.github/workflows/release-packages.yml'


class ReleaseUpdateManager(UpdateManager):
    """Keep a release's code and prebuilt frontend on the same verified version."""

    def __init__(self):
        self.root = Path(app.PROG_DIR).resolve()
        self.branch = read_manifest(self.root / 'release.json')['channel']
        self.release = None
        self.prepared = None
        self.temporary = None
        # Do not inherit the application's option to disable TLS verification.
        self.session = requests.Session()
        self.session.verify = app.SSL_CA_BUNDLE or True
        self.session.headers.update({'User-Agent': 'Medusa release updater', 'Accept': 'application/vnd.github+json'})

    def __str__(self):
        """Identify this updater in logs and system information."""
        return 'Release Updater'

    @property
    def current_version(self):
        """Return the installed package version, including for preview packages."""
        return read_manifest(self.root / 'release.json')['application_version']

    @property
    def current_commit_hash(self):
        """Return the source commit embedded in the installed package."""
        return read_manifest(self.root / 'release.json')['commit']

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

    def _channel(self):
        self.branch = {'master': 'stable', 'develop': 'nightly', 'latest': 'nightly'}.get(self.branch, self.branch)
        if self.branch not in ('stable', 'nightly'):
            raise ValueError('Unknown release channel: {0}'.format(self.branch))
        return self.branch

    def _complete_release(self, release):
        tag = release.get('tag_name', '')
        if release.get('draft'):
            return False
        if self.branch == 'stable':
            if release.get('prerelease') or not re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2}', tag):
                return False
        else:
            match = re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+-nightly\.([0-9]{8})', tag)
            if not release.get('prerelease') or not match:
                return False
            try:
                datetime.strptime(match.group(1), '%Y%m%d')
            except ValueError:
                return False
        names = {asset['name'] for asset in release.get('assets', []) if asset.get('state') == 'uploaded'}
        return {'medusa-{0}.tar.gz'.format(tag), 'attestation.jsonl'}.issubset(names)

    def need_update(self):
        """Check the selected stable/nightly channel, also allowing channel switches."""
        self.close()
        self.release = None
        try:
            channel = self._channel()
            headers = {'Authorization': 'Bearer ' + app.GIT_TOKEN} if app.GIT_TOKEN else {}
            endpoint = 'releases/latest' if channel == 'stable' else 'releases?per_page=100'
            with self.session.get('https://api.github.com/repos/{0}/{1}'.format(REPOSITORY, endpoint), timeout=30, headers=headers) as response:
                response.raise_for_status()
                result = response.json()
            candidates = [result] if channel == 'stable' else result
            candidates = [release for release in candidates if self._complete_release(release)]
            if not candidates:
                return False
            release = max(candidates, key=lambda candidate: candidate.get('id', 0))
            tag = release['tag_name']
            installed = read_manifest(self.root / 'release.json')
            if installed['channel'] == channel:
                if channel == 'stable' and Version(tag[1:]) <= Version(self.current_version):
                    return False
                if channel == 'nightly' and tag == installed['version']:
                    return False
            self.release = release
            app.NEWEST_VERSION_STRING = (
                'Medusa {0} is available &mdash; <a href="{1}">Update Now</a>'
            ).format(tag, self.get_update_url())
            return True
        except (requests.RequestException, ValueError, KeyError, OSError) as error:
            log.warning('Unable to check GitHub releases: {0}', error)
            return False

    def can_update(self):
        """Refuse containers, unsafe installs and missing verification dependencies."""
        from medusa.updater.version_checker import CheckVersion
        if CheckVersion.runs_in_docker():
            return False
        try:
            self._channel()
            read_manifest(self.root / 'release.json')
            if (self.root / '.git').exists() or list(self.root.glob('.medusa-update-*')):
                raise ValueError('Git checkout or unfinished update found; inspect the installation before updating')
            result = subprocess.run([sys.executable, '-I', '-c', 'import sigstore'], capture_output=True, timeout=30)
            if result.returncode:
                raise ValueError('Install requirements-release.txt in the Python environment running Medusa before updating')
            return True
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            log.warning('Release update unavailable: {0}', error)
            app.NEWEST_VERSION_STRING = 'A release update could not be prepared. Check the logs for the required installation steps.'
            return False

    def _download(self, name, destination, limit):
        tag = self.release['tag_name']
        url = 'https://github.com/{0}/releases/download/{1}/{2}'.format(REPOSITORY, quote(tag, safe=''), quote(name, safe=''))
        with self.session.get(url, stream=True, timeout=(15, 120)) as response:
            response.raise_for_status()
            size = 0
            started = time.monotonic()
            with destination.open('wb') as output:
                for chunk in response.iter_content(1024 * 1024):
                    size += len(chunk)
                    if size > limit or time.monotonic() - started > 600:
                        raise ValueError('Release download exceeds the size limit')
                    output.write(chunk)

    def _verify(self, archive, bundle):
        tag = self.release['tag_name']
        ref = 'refs/tags/' + tag if self.branch == 'stable' else 'refs/heads/develop'
        # Isolate the verifier from Medusa's vendored Python modules and SSL patches.
        command = [sys.executable, '-I', '-m', 'sigstore', 'verify', 'github',
                   '--cert-identity', 'https://github.com/{0}/{1}@{2}'.format(REPOSITORY, WORKFLOW, ref),
                   '--repository', REPOSITORY, '--ref', ref,
                   '--trigger', 'push' if self.branch == 'stable' else 'workflow_dispatch',
                   '--bundle', str(bundle), str(archive)]
        commit = None
        if self.branch == 'nightly':
            # Resolve the dated tag instead of trusting target_commitish, which
            # GitHub may return as a branch name even for an existing tag.
            headers = {'Authorization': 'Bearer ' + app.GIT_TOKEN} if app.GIT_TOKEN else {}
            url = 'https://api.github.com/repos/{0}/commits/{1}'.format(REPOSITORY, quote(tag, safe=''))
            with self.session.get(url, timeout=30, headers=headers) as response:
                response.raise_for_status()
                commit = response.json()['sha']
            if not isinstance(commit, str) or not re.fullmatch(r'[a-f0-9]{40}', commit):
                raise ValueError('Invalid nightly source commit')
            command.extend(['--sha', commit])
        environment = {key: value for key, value in os.environ.items() if not key.startswith('SIGSTORE_')}
        environment.setdefault('SSL_CERT_FILE', app.SSL_CA_BUNDLE or requests.certs.where())
        if app.SSL_CA_BUNDLE:
            environment['REQUESTS_CA_BUNDLE'] = app.SSL_CA_BUNDLE
        result = subprocess.run(command, capture_output=True, timeout=180, env=environment)
        if result.returncode:
            raise ValueError('GitHub artifact attestation verification failed; no application files were changed')
        return commit

    def prepare(self):
        """Download, authenticate and validate the release before touching live files."""
        if self.prepared:
            return self.prepared
        if not self.release:
            raise ValueError('No release selected')
        try:
            self.temporary = Path(tempfile.mkdtemp(prefix='.medusa-stage-', dir=str(self.root)))
            archive = self.temporary / 'package.tar.gz'
            bundle = self.temporary / 'attestation.jsonl'
            self._download('medusa-{0}.tar.gz'.format(self.release['tag_name']), archive, 512 * 1024 * 1024)
            self._download('attestation.jsonl', bundle, 10 * 1024 * 1024)
            # The workflow emits one Sigstore bundle containing all archive subjects.
            json.loads(bundle.read_text(encoding='utf-8'))
            verified_commit = self._verify(archive, bundle)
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
            if self.branch == current['channel'] == 'stable' and Version(manifest['application_version']) <= Version(self.current_version):
                raise ValueError('Refusing a release downgrade')
            if Version('.'.join(map(str, sys.version_info[:3]))) not in SpecifierSet(manifest['requires_python']):
                raise ValueError('The new release requires Python {0}'.format(manifest['requires_python']))
            checker = Path(__file__).with_name('release_requirements.py')
            result = subprocess.run([sys.executable, '-I', str(checker), str(source)], capture_output=True, timeout=60)
            if result.returncode:
                raise ValueError('Install the target release requirements-release.txt in a compatible environment before updating')
            self.prepared = (source, manifest)
            return self.prepared
        except BaseException:
            self.close()
            raise

    def database_version(self):
        """Read database compatibility from the verified release metadata."""
        return self.prepare()[1]['database_version']

    def update(self):
        """Install the prepared release, preserving user data and rolling back errors."""
        if not self.can_update():
            return False
        try:
            if not self.release and not self.need_update():
                return False
            source, manifest = self.prepare()
            current = read_manifest(self.root / 'release.json')
            protected = [app.CONFIG_FILE] if app.CONFIG_FILE else []
            if app.DATA_DIR:
                data = Path(app.DATA_DIR).resolve()
                if data != self.root:
                    protected.append(data)
                else:
                    protected.extend(data / name for name in (app.APPLICATION_DB, app.FAILED_DB, app.CACHE_DB, app.RECOMMENDED_DB))
            install_package(source, self.root, current, manifest, protected=protected)
            app.CUR_COMMIT_HASH = manifest['commit']
            app.CUR_COMMIT_BRANCH = manifest['channel']
            app.BRANCH = manifest['channel']
            log.info('Installed Medusa {0}; restart to use the new version', manifest['version'])
            return True
        except (ValueError, KeyError, OSError, tarfile.TarError, requests.RequestException, subprocess.SubprocessError) as error:
            log.exception('Release update failed: {0}', error)
            return False
        finally:
            self.close()

    def close(self):
        """Discard downloaded staging files; rollback copies are managed separately."""
        if self.temporary:
            shutil.rmtree(self.temporary, ignore_errors=True)
        self.temporary = None
        self.prepared = None
