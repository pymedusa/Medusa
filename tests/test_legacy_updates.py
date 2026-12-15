"""Exercise legacy installations through the shared update coordinator."""

import io
import json
import shutil
import subprocess
import tarfile
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

from medusa import app, db, helpers, notifiers, ui
from medusa.server.api.v1.core import CMD_Update
from medusa.server.api.v2.system import SystemHandler
from medusa.server.web.home.handler import Home
from medusa.updater.version_checker import CheckVersion

import pytest


API = 'https://api.github.com:443/repos/pymedusa/Medusa'
OLD = 'a' * 40
NEW = 'b' * 40


@pytest.fixture
def install(tmp_path, monkeypatch):
    root = tmp_path / 'medusa'
    root.mkdir()
    (root / 'config.ini').write_bytes(b'[General]\nweb_port = 8123\n')
    (root / 'start.py').write_bytes(b'original')
    settings = dict(
        SYS_ENCODING='utf-8', PROG_DIR=str(root), DATA_DIR=str(root), CONFIG_FILE=str(root / 'config.ini'),
        APPLICATION_DB='main.db', BACKUP_DIR='backup', BACKUP_CACHE_DB=False, BACKUP_CACHE_FILES=False,
        RUNS_IN_DOCKER=False, BRANCH='master', CUR_COMMIT_BRANCH='master', CUR_COMMIT_HASH=OLD,
        GIT_ORG='pymedusa', GIT_REPO='Medusa', GIT_REMOTE='origin', GIT_REMOTE_URL='../remote',
        _GIT_PATH='', GIT_RESET=False, GIT_RESET_BRANCHES=[], NOTIFY_ON_UPDATE=False,
        GIT_REMOTE_BRANCHES=[], WEB_ROOT='', NEWEST_VERSION_STRING=None, AUTO_UPDATE=False,
    )
    for name, value in settings.items():
        monkeypatch.setattr(app, name, value)
    for scheduler in ('post_processor_scheduler', 'show_update_scheduler', 'episode_update_scheduler'):
        monkeypatch.setattr(app, scheduler, SimpleNamespace(action=SimpleNamespace(amActive=False)))
    monkeypatch.setattr(ui.notifications, 'message', Mock())
    monkeypatch.setattr(notifiers, 'notify_git_update', Mock())
    monkeypatch.setattr(db, 'db_cons', {})
    monkeypatch.setattr(db, 'db_locks', {})
    # The legacy test suite redirects DBConnection paths during collection.
    monkeypatch.setattr(db.DBConnection, 'path', property(lambda self: str(root / 'main.db')))
    database = db.DBConnection()
    database.action('CREATE TABLE db_version (db_version INTEGER)')
    database.action('INSERT INTO db_version VALUES (44)')
    database.action('CREATE TABLE library (name TEXT)')
    database.action("INSERT INTO library VALUES ('Keep this show')")
    try:
        yield root
    finally:
        database.connection.close()


def assert_preserved(root, backup=True):
    assert (root / 'config.ini').read_bytes() == b'[General]\nweb_port = 8123\n'
    assert db.DBConnection().select('SELECT name FROM library') == [{'name': 'Keep this show'}]
    archives = list((root / 'backup').glob('backup-*.zip'))
    if backup:
        assert len(archives) == 1
        with ZipFile(archives[0]) as archive:
            assert sorted(archive.namelist()) == ['config.ini', 'main.db']
            for name in archive.namelist():
                assert archive.read(name) == (root / name).read_bytes()
    else:
        assert not archives


def operation(kind, **params):
    handler = SystemHandler.__new__(SystemHandler)
    handler.request = SimpleNamespace(body=json.dumps(dict(type=kind, **params)).encode())
    handler._bad_request = lambda message: message
    handler._created = lambda: 'created'
    return handler.post('operation')


def database_version(http, commit, version=44):
    return http.get('https://raw.githubusercontent.com/pymedusa/Medusa/{0}/medusa/databases/main_db.py'.format(commit),
                    text='MAX_DB_VERSION = {0}\n'.format(version))


def source_release(http, branch, version=44):
    http.get('https://api.github.com:443/orgs/pymedusa', json={'login': 'pymedusa'})
    http.get(API, json={'url': API.replace(':443', ''), 'default_branch': 'other'})
    http.get(API + '/compare/' + branch + '...' + OLD,
             json={'base_commit': {'sha': NEW}, 'ahead_by': 0, 'behind_by': 1})
    http.get(API + '/commits?sha=' + branch, json=[{'sha': NEW}, {'sha': OLD}])
    check = database_version(http, NEW, version)
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz') as archive:
        member = tarfile.TarInfo('Medusa-target/start.py')
        member.size = len(b'updated')
        archive.addfile(member, io.BytesIO(b'updated'))
    download = http.get('https://github.com/pymedusa/Medusa/tarball/' + NEW, content=data.getvalue())
    return check, download


@pytest.mark.parametrize('current,target', [('master', 'develop'), ('develop', 'master')])
def test_source_switch(install, requests_mock, current, target):
    app.BRANCH = app.CUR_COMMIT_BRANCH = current
    check, download = source_release(requests_mock, target)
    assert operation('CHECKOUT_BRANCH', branch=target) == 'created'
    assert (app.BRANCH, app.CUR_COMMIT_BRANCH, app.CUR_COMMIT_HASH) == (target, target, NEW)
    assert check.call_count == download.call_count == 1
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


def test_source_switch_preview_and_downgrade(install, requests_mock):
    check, download = source_release(requests_mock, 'develop', version=43)
    assert json.loads(Home.getDBcompare(branch='develop')) == {'status': 'success', 'message': 'downgrade'}
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'Update failed'
    assert check.call_count == 2 and not download.called
    assert (app.BRANCH, app.CUR_COMMIT_BRANCH, app.CUR_COMMIT_HASH) == ('master', 'master', OLD)
    assert (install / 'start.py').read_bytes() == b'original'
    assert_preserved(install, backup=False)


@pytest.mark.parametrize('branch,recorded,target', [('master', 'master', 'master'), ('', '', 'master'), ('', 'develop', 'develop')])
def test_source_api_v1_uses_installed_branch(install, requests_mock, branch, recorded, target):
    app.BRANCH, app.CUR_COMMIT_BRANCH = branch, recorded
    check, download = source_release(requests_mock, target)
    assert CMD_Update([], {}).run()['result'] == 'success'
    assert check.call_count == download.call_count == 1
    assert (app.CUR_COMMIT_BRANCH, app.CUR_COMMIT_HASH) == (target, NEW)
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


def test_source_fallback_uses_selected_branch(install, requests_mock):
    source_release(requests_mock, 'master')
    requests_mock.get(API + '/compare/master...' + OLD, status_code=404, json={'message': 'Not Found'})
    assert operation('UPDATE') == 'created'
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


def test_missing_source_target_stops_before_backup(install, requests_mock):
    check, download = source_release(requests_mock, 'develop')
    lookup = requests_mock.get(API + '/commits?sha=develop', json=[])
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'Update failed'
    assert lookup.called and not check.called and not download.called
    assert (app.BRANCH, app.CUR_COMMIT_BRANCH, app.CUR_COMMIT_HASH) == ('master', 'master', OLD)
    assert (install / 'start.py').read_bytes() == b'original'
    assert_preserved(install, backup=False)


def test_backup_failure_then_retry(install, requests_mock, monkeypatch):
    _, download = source_release(requests_mock, 'master')
    directory = install / 'backup'
    directory.mkdir()
    unrelated = directory / 'photos.zip'
    unrelated.write_bytes(b'keep me')
    with monkeypatch.context() as failure:
        failure.setattr(ZipFile, 'write', Mock(side_effect=OSError('disk full')))
        assert operation('UPDATE') == 'Update failed'
    assert not download.called
    assert list(directory.iterdir()) == [unrelated]
    assert (install / 'start.py').read_bytes() == b'original'
    assert_preserved(install, backup=False)
    assert operation('UPDATE') == 'created'
    assert unrelated.read_bytes() == b'keep me'
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


def test_failed_backup_preserves_previous_archives(install, monkeypatch):
    monkeypatch.setattr('medusa.updater.version_checker.time.strftime', lambda *args: '20020101000000')
    directory = install / 'backup'
    directory.mkdir()
    for year in ('2000', '2001'):
        with ZipFile(directory / ('backup-' + year + '0101000000.zip'), 'w') as archive:
            archive.write(install / 'config.ini', 'config.ini')
    previous = {path: path.read_bytes() for path in directory.iterdir()}
    with monkeypatch.context() as failure:
        failure.setattr(ZipFile, 'write', Mock(side_effect=OSError('disk full')))
        assert not CheckVersion()._runbackup()
    assert {path: path.read_bytes() for path in directory.iterdir()} == previous
    assert CheckVersion()._runbackup()
    assert len(list(directory.iterdir())) == 2
    assert (directory / 'backup-20010101000000.zip').read_bytes() == previous[directory / 'backup-20010101000000.zip']


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def git_install(root, branch, monkeypatch):
    if not shutil.which('git'):
        pytest.skip('Git is required for a checkout installation')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(root.parent / 'empty.gitconfig'))
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    remote = root.parent / 'remote'
    remote.mkdir()
    git(remote, 'init', '-q', '-b', branch)
    git(remote, 'config', 'user.name', 'Updater test')
    git(remote, 'config', 'user.email', 'test@example.invalid')
    (remote / 'start.py').write_bytes(b'original')
    git(remote, 'add', 'start.py')
    git(remote, 'commit', '-qm', 'original')
    git(root, 'init', '-q', '-b', branch)
    git(root, 'remote', 'add', 'origin', '../remote')
    git(root, 'fetch', '-q', 'origin')
    git(root, 'reset', '--hard', 'origin/' + branch)
    (remote / 'start.py').write_bytes(b'updated')
    git(remote, 'commit', '-qam', 'updated')
    return git(remote, 'rev-parse', 'HEAD')


@pytest.mark.parametrize('branch,reset', [('master', True), ('develop', False)])
def test_git_update_and_repeat(install, monkeypatch, requests_mock, branch, reset):
    app.GIT_RESET = reset
    target = git_install(install, branch, monkeypatch)
    database_version(requests_mock, target)
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target == app.CUR_COMMIT_HASH
    assert git(install, 'branch', '--show-current') == branch
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)
    assert operation('UPDATE') == 'Update failed'
    assert_preserved(install)


def test_git_local_edits_survive_automatic_update(install, monkeypatch, requests_mock):
    target = git_install(install, 'develop', monkeypatch)
    database_version(requests_mock, target)
    original = git(install, 'rev-parse', 'HEAD')
    (install / 'start.py').write_bytes(b'local edit')
    custom = install / 'medusa' / 'custom.py'
    custom.parent.mkdir()
    custom.write_bytes(b'custom plugin')
    app.GIT_RESET = True
    app.AUTO_UPDATE = True
    monkeypatch.setattr(app, 'events', Mock())
    monkeypatch.setattr(helpers, 'get_broken_providers', lambda: None)
    monkeypatch.setattr(CheckVersion, 'check_for_new_news', lambda *args: None)
    checker = CheckVersion()
    checker.run()
    assert git(install, 'rev-parse', 'HEAD') == original
    assert (install / 'start.py').read_bytes() == b'local edit'
    app.events.put.assert_not_called()
    assert_preserved(install, backup=False)
    git(install, 'restore', 'start.py')
    checker.run()
    assert git(install, 'rev-parse', 'HEAD') == target
    assert (install / 'start.py').read_bytes() == b'updated'
    assert custom.read_bytes() == b'custom plugin'
    app.events.put.assert_called_once_with(app.events.SystemEvent.RESTART)
    assert_preserved(install)


def test_git_auto_update_preserves_local_commit(install, monkeypatch, requests_mock):
    target = git_install(install, 'master', monkeypatch)
    check = database_version(requests_mock, target)
    app.GIT_RESET = True
    (install / 'start.py').write_bytes(b'local version')
    git(install, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qam', 'local')
    local = git(install, 'rev-parse', 'HEAD')
    assert not CheckVersion().update(automatic=True)
    assert not check.called
    assert git(install, 'rev-parse', 'HEAD') == local
    assert (install / 'start.py').read_bytes() == b'local version'
    assert_preserved(install, backup=False)


@pytest.mark.parametrize('reset', [True, False])
def test_git_installs_only_the_checked_commit(install, monkeypatch, requests_mock, reset):
    target = git_install(install, 'master', monkeypatch)
    app.GIT_RESET = reset

    def advance_branch(request, context):
        remote = install.parent / 'remote'
        (remote / 'start.py').write_bytes(b'unchecked version')
        git(remote, 'commit', '-qam', 'newer')
        git(install, 'fetch', '-q', 'origin')
        return 'MAX_DB_VERSION = 44'

    requests_mock.get('https://raw.githubusercontent.com/pymedusa/Medusa/' + target + '/medusa/databases/main_db.py',
                      text=advance_branch)
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'origin/master') != target
    assert git(install, 'rev-parse', 'HEAD') == app.CUR_COMMIT_HASH == target
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


def test_git_database_check_failure_is_safe_to_retry(install, monkeypatch, requests_mock):
    target = git_install(install, 'master', monkeypatch)
    original = git(install, 'rev-parse', 'HEAD')
    app.GIT_RESET = True
    requests_mock.get('https://raw.githubusercontent.com/pymedusa/Medusa/' + target + '/medusa/databases/main_db.py',
                      status_code=503, text='MAX_DB_VERSION = 44')
    checker = CheckVersion()
    assert not checker.update()
    assert git(install, 'rev-parse', 'HEAD') == original
    assert (install / 'start.py').read_bytes() == b'original'
    assert_preserved(install, backup=False)
    database_version(requests_mock, target)
    assert checker.update()
    assert git(install, 'rev-parse', 'HEAD') == target
    assert_preserved(install)


def test_git_automatic_update_uses_selected_remote(install, monkeypatch, requests_mock):
    target = git_install(install, 'master', monkeypatch)
    git(install, 'remote', 'rename', 'origin', 'official')
    git(install, 'clone', '-q', '.', '../fork')
    fork = install.parent / 'fork'
    (fork / 'start.py').write_bytes(b'fork')
    git(fork, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qam', 'fork')
    git(install, 'remote', 'add', 'origin', '../fork')
    git(install, 'fetch', '-q', 'origin')
    git(install, 'branch', '--set-upstream-to', 'origin/master')
    app.GIT_REMOTE = 'official'
    check = database_version(requests_mock, target)
    wrong = database_version(requests_mock, git(fork, 'rev-parse', 'HEAD'))
    assert CheckVersion().update(automatic=True)
    assert git(install, 'rev-parse', 'HEAD') == target
    assert (install / 'start.py').read_bytes() == b'updated'
    assert check.called and not wrong.called
    assert git(install, 'rev-parse', '--abbrev-ref', '@{upstream}') == 'origin/master'
    assert_preserved(install)


def test_worktree_discovery_preserves_shared_git_config(install, monkeypatch):
    git_install(install, 'master', monkeypatch)
    linked = install.parent / 'linked'
    git(install, 'worktree', 'add', '-q', '-b', 'linked', str(linked))
    git(install, 'remote', 'set-url', 'origin', str(install.parent / 'remote'))
    git(install, 'remote', 'set-url', '--push', 'origin', '../push')
    before = git(install, 'config', '--local', '--list')
    app.PROG_DIR = str(linked)
    checker = CheckVersion()
    assert checker.list_remote_branches() == ['master']
    assert not checker.need_update()
    assert git(install, 'config', '--local', '--list') == before


def test_git_missing_remote_branch_does_not_install_stale_ref(install, monkeypatch, requests_mock):
    target = git_install(install, 'master', monkeypatch)
    original = git(install, 'rev-parse', 'HEAD')
    check = database_version(requests_mock, target)
    checker = CheckVersion()
    assert checker.need_update()
    remote = install.parent / 'remote'
    git(remote, 'branch', '-m', 'other')
    assert not checker.update(automatic=True)
    assert not check.called
    assert git(install, 'rev-parse', 'HEAD') == original
    assert_preserved(install, backup=False)
    git(remote, 'branch', '-m', 'master')
    assert checker.update(automatic=True)
    assert git(install, 'rev-parse', 'HEAD') == target
    assert_preserved(install)
