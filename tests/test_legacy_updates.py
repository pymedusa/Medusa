"""Exercise legacy installations through the shared update coordinator."""

import errno
import io
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

from medusa import app, db, helpers, notifiers, ui
from medusa.server.api.v1.core import CMD_CheckVersion, CMD_Update
from medusa.server.api.v2.system import SystemHandler
from medusa.server.web.home.handler import Home
from medusa.updater.update_manager import UpdateCheckError
from medusa.updater.version_checker import CheckVersion

import pytest

from requests import Timeout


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
        GIT_ORG='pymedusa', GIT_REPO='Medusa', GIT_REMOTE='origin', GIT_REMOTE_URL=app.APPLICATION_URL,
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
    handler.api_response = lambda status, error: (status, error)
    handler._bad_request = lambda message: message
    handler._conflict = lambda message: (409, message)
    handler._created = lambda: 'created'
    return handler.post('operation')


def database_version(http, commit, version=44, minimum=40):
    return http.get('https://raw.githubusercontent.com/pymedusa/Medusa/{0}/medusa/databases/main_db.py'.format(commit),
                    text='MIN_DB_VERSION = {0}  # oldest supported\nMAX_DB_VERSION = {1}\n'.format(minimum, version))


def source_release(http, branch, version=44, files=None, commit=NEW):
    http.get('https://api.github.com:443/orgs/pymedusa', json={'login': 'pymedusa'})
    http.get(API, json={'url': API.replace(':443', ''), 'default_branch': 'other'})
    http.get(API + '/compare/' + branch + '...' + OLD,
             json={'base_commit': {'sha': commit}, 'ahead_by': 0, 'behind_by': 1})
    http.get(API + '/commits?sha=' + branch, json=[{'sha': commit}, {'sha': OLD}])
    check = database_version(http, commit, version)
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz') as archive:
        for name, contents in (files or {'start.py': b'updated'}).items():
            member = tarfile.TarInfo('Medusa-target/' + name)
            member.size = len(contents)
            archive.addfile(member, io.BytesIO(contents))
    download = http.get('https://github.com/pymedusa/Medusa/tarball/' + commit, content=data.getvalue())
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


@pytest.mark.parametrize('allow_reset', [False, True])
def test_git_ahead_only_warns_without_offering_or_installing_update(install, monkeypatch, requests_mock, allow_reset):
    git_install(install, 'master', monkeypatch)
    remote = install.parent / 'remote'
    git(remote, 'reset', '--hard', 'HEAD~1')
    git(install, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '--allow-empty', '-qm', 'local')
    local = git(install, 'rev-parse', 'HEAD')
    app.GIT_RESET = True
    app.GIT_RESET_BRANCHES = ['master'] if allow_reset else ['develop']
    for _ in range(2):
        assert operation('CHECKFORUPDATE') == (409, 'Local branch is ahead of the remote. No update is available.')
        assert 'Update Now' not in app.NEWEST_VERSION_STRING
    assert operation('NEED_UPDATE') == 'Update not needed'
    assert operation('UPDATE') == 'Update failed'
    assert git(install, 'rev-parse', 'HEAD') == local
    assert not requests_mock.called
    assert_preserved(install, backup=False)


@pytest.mark.parametrize('staged', [False, True])
def test_git_local_edits_survive_automatic_update(install, monkeypatch, requests_mock, staged):
    target = git_install(install, 'develop', monkeypatch)
    database_version(requests_mock, target)
    original = git(install, 'rev-parse', 'HEAD')
    (install / 'start.py').write_bytes(b'local edit')
    if staged:
        git(install, 'add', 'start.py')
    index = git(install, 'show', ':start.py')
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
    assert git(install, 'show', ':start.py') == index
    ui.notifications.message.assert_called_once_with('Automatic update skipped because tracked files have local changes.')
    git(install, 'restore', '--source=HEAD', '--staged', '--worktree', 'start.py')

    # The previous skip must not hide a real failure on the next run.
    ui.notifications.message.reset_mock()
    requests_mock.get('https://raw.githubusercontent.com/pymedusa/Medusa/' + target + '/medusa/databases/main_db.py',
                      status_code=503)
    checker.run()
    ui.notifications.message.assert_called_with('Update failed!')
    app.events.put.assert_not_called()
    assert git(install, 'rev-parse', 'HEAD') == original
    assert_preserved(install, backup=False)

    database_version(requests_mock, target)
    checker.run()
    ui.notifications.message.assert_called_with('Update was successful')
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
    app.AUTO_UPDATE = True
    monkeypatch.setattr(app, 'events', Mock())
    monkeypatch.setattr(helpers, 'get_broken_providers', lambda: None)
    monkeypatch.setattr(CheckVersion, 'check_for_new_news', lambda *args: None)
    CheckVersion().run()
    ui.notifications.message.assert_called_once_with('Automatic update skipped because the branch has local commits.')
    app.events.put.assert_not_called()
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
        return 'MIN_DB_VERSION = 40\nMAX_DB_VERSION = 44'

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
    with pytest.raises(UpdateCheckError):
        checker.need_update()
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


def test_git_custom_url_does_not_change_remote(install, monkeypatch, requests_mock):
    target = git_install(install, 'master', monkeypatch)
    app.GIT_REMOTE_URL = '../remote'
    git(install, 'remote', 'set-url', 'origin', '../unavailable')
    before = git(install, 'config', '--local', '--list')
    database_version(requests_mock, target)
    checker = CheckVersion()
    assert checker.list_remote_branches() == ['master']
    assert checker.update(automatic=True)
    assert git(install, 'rev-parse', 'HEAD') == target
    assert git(install, 'config', '--local', '--list') == before
    assert_preserved(install)


@pytest.mark.parametrize('error', [PermissionError(errno.EACCES, 'locked'), OSError(errno.ENOSPC, 'disk full')])
def test_source_install_failure_rolls_back_and_retries(install, requests_mock, monkeypatch, error):
    source_release(requests_mock, 'master', files={'added.py': b'new', 'start.py': b'updated'})
    monkeypatch.setattr('medusa.updater.version_checker.time.strftime', lambda *args: '20020101000000')

    def fail_install(move):
        def move_file(src, dst, *args, **kwargs):
            if Path(dst) == install / 'start.py' and Path(src).read_bytes() == b'updated':
                raise error
            return move(src, dst, *args, **kwargs)
        return move_file

    with monkeypatch.context() as failure:
        failure.setattr(os, 'rename', fail_install(os.rename))
        failure.setattr(os, 'replace', fail_install(os.replace))
        assert operation('UPDATE') == 'Update failed'
    assert (install / 'start.py').read_bytes() == b'original'
    assert not (install / 'added.py').exists()
    assert app.CUR_COMMIT_HASH == OLD
    assert not list(install.glob('.medusa-update-*'))
    assert_preserved(install)
    assert operation('UPDATE') == 'created'
    assert (install / 'start.py').read_bytes() == b'updated'
    assert (install / 'added.py').read_bytes() == b'new'
    assert_preserved(install)


def test_source_respects_recovery_and_unrelated_files(install, requests_mock):
    _, download = source_release(requests_mock, 'master')
    recovery = install / '.medusa-update-interrupted'
    recovery.mkdir()
    saved = recovery / 'journal.json'
    saved.write_bytes(b'recovery')
    assert operation('UPDATE') == 'Update failed'
    assert not download.called
    assert saved.read_bytes() == b'recovery'
    assert_preserved(install, backup=False)
    recovery.rename(install / 'medusa-update')
    assert operation('UPDATE') == 'created'
    assert (install / 'medusa-update/journal.json').read_bytes() == b'recovery'


@pytest.mark.parametrize('name', ['config.ini', 'main.db', 'release.json', 'data/example.txt'])
def test_source_rejects_protected_files(install, requests_mock, name):
    source_release(requests_mock, 'master', files={'start.py': b'updated', name: b'bad'})
    assert operation('UPDATE') == 'Update failed'
    assert (install / 'start.py').read_bytes() == b'original'
    assert not (install / 'release.json').exists()
    assert not (install / 'data/example.txt').exists()
    assert_preserved(install)


def test_source_unknown_commit_survives_failed_release_check(install, requests_mock):
    app.CUR_COMMIT_HASH = ''
    _, download = source_release(requests_mock, 'master')
    requests_mock.get(API + '/releases/latest', status_code=404, json={'message': 'Not Found'})
    with pytest.raises(UpdateCheckError):
        CheckVersion().need_update()
    assert not app.CUR_COMMIT_HASH
    assert not download.called
    requests_mock.get(API + '/releases/latest', json={'tag_name': 'v99.0.0'})
    assert CheckVersion().update()
    assert app.CUR_COMMIT_HASH == NEW
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


def test_source_scheduler_follows_successful_switch(install, requests_mock):
    scheduler = CheckVersion()
    source_release(requests_mock, 'develop')
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'created'
    requests_mock.get(API + '/compare/develop...' + NEW,
                      json={'base_commit': {'sha': NEW}, 'behind_by': 0, 'ahead_by': 0})
    assert scheduler.get_branch() == 'develop'
    assert not scheduler.need_update()
    assert scheduler.updater.current_commit_hash == NEW
    assert_preserved(install)


def test_web_refresh_during_automatic_git_backup_preserves_checked_commit(install, monkeypatch, requests_mock):
    checked = git_install(install, 'master', monkeypatch)
    lookup = database_version(requests_mock, checked)
    scheduler = CheckVersion()
    monkeypatch.setattr(app, 'version_check_scheduler', SimpleNamespace(action=scheduler))
    monkeypatch.setattr(CheckVersion, 'check_for_new_news', Mock())
    backup = helpers.backup_config_zip

    def refresh_during_backup(*args):
        remote = install.parent / 'remote'
        (remote / 'start.py').write_bytes(b'unchecked version')
        git(remote, 'commit', '-qam', 'newer')
        Home.updateCheck(Mock(), pid=app.PID)
        return backup(*args)

    monkeypatch.setattr(helpers, 'backup_config_zip', refresh_during_backup)
    assert scheduler.update(automatic=True)
    newer = git(install.parent / 'remote', 'rev-parse', 'HEAD')
    assert git(install, 'rev-parse', 'origin/master') == newer != checked
    assert lookup.call_count == 1
    assert git(install, 'rev-parse', 'HEAD') == app.CUR_COMMIT_HASH == checked
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)
    assert scheduler.need_update()
    assert scheduler.updater.newest_commit_hash == newer


def test_backup_retention_across_repeated_hour(install, monkeypatch):
    checker = CheckVersion()
    directory = install / 'backup'
    # Local times on either side of the UK autumn clock change, in creation order.
    times = ['20261025014500', '20261025015500', '20261025010500', '20261025011500']
    for index, stamp in enumerate(times):
        monkeypatch.setattr('medusa.updater.version_checker.time.strftime', lambda *args: stamp)
        (install / 'config.ini').write_text(stamp)
        assert checker._runbackup()
        current = directory / ('backup-' + stamp + '.zip')
        assert current.is_file()
        # Give the completed archives distinct, deterministic modification times.
        os.utime(current, (1700000000 + 60 * index,) * 2)
        expected = times[max(0, index - 1):index + 1]
        assert sorted(path.name for path in directory.iterdir()) == sorted('backup-' + t + '.zip' for t in expected)
        for previous in expected:
            with ZipFile(directory / ('backup-' + previous + '.zip')) as archive:
                assert archive.read('config.ini') == previous.encode()


@pytest.mark.parametrize('folder', ['medusa', 'lib', 'gui'])
def test_manual_reset_preserves_nested_data_and_backup(install, monkeypatch, requests_mock, folder):
    target = git_install(install, 'master', monkeypatch)
    database_version(requests_mock, target)
    data = install / folder / 'user data'
    data.mkdir(parents=True)
    for name in ('config.ini', 'main.db'):
        shutil.copyfile(install / name, data / name)
    monkeypatch.setattr(db.DBConnection, 'path', property(lambda self: str(data / 'main.db')))
    app.DATA_DIR = str(data)
    app.CONFIG_FILE = str(data / 'config.ini')
    app.GIT_RESET = True
    (data / '.hidden').write_bytes(b'keep')
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert (install / 'start.py').read_bytes() == b'updated'
    assert (data / '.hidden').read_bytes() == b'keep'
    assert_preserved(data)


@pytest.mark.parametrize('folder', ['medusa', 'custom'])
def test_manual_reset_refuses_config_collision_then_retries(install, monkeypatch, requests_mock, folder):
    git_install(install, 'master', monkeypatch)
    original = git(install, 'rev-parse', 'HEAD')
    remote = install.parent / 'remote'
    for root in (install, remote):
        (root / folder).mkdir()
    (install / '.git/info/exclude').write_text('settings.ini\n')
    config = install / folder / 'settings.ini'
    config.write_bytes(b'private')
    app.CONFIG_FILE = str(config)
    app.GIT_RESET = True
    (remote / folder / 'settings.ini').write_bytes(b'upstream')
    git(remote, 'add', folder + '/settings.ini')
    git(remote, 'commit', '-qm', 'collision')
    database_version(requests_mock, git(remote, 'rev-parse', 'HEAD'))
    assert operation('UPDATE') == 'Update failed'
    assert git(install, 'rev-parse', 'HEAD') == original
    assert config.read_bytes() == b'private'
    git(remote, 'rm', '-q', folder + '/settings.ini')
    git(remote, 'commit', '-qm', 'remove collision')
    target = git(remote, 'rev-parse', 'HEAD')
    database_version(requests_mock, target)
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert config.read_bytes() == b'private'


@pytest.mark.parametrize('available', [False, True])
def test_source_preflight_follows_installed_branch(install, requests_mock, available):
    app.BRANCH = 'master'
    app.CUR_COMMIT_BRANCH = 'develop'
    check, download = source_release(requests_mock, 'develop')
    stale = requests_mock.get(API + '/commits?sha=master', json=[] if available else [{'sha': NEW}])
    if not available:
        requests_mock.get(API + '/compare/develop...' + OLD,
                          json={'base_commit': {'sha': OLD}, 'behind_by': 0, 'ahead_by': 0})
    assert operation('NEED_UPDATE') == ('created' if available else 'Update not needed')
    assert not stale.called and not download.called and not check.called
    assert_preserved(install, backup=False)
    assert operation('UPDATE') == ('created' if available else 'Update failed')
    assert (install / 'start.py').read_bytes() == (b'updated' if available else b'original')
    assert app.CUR_COMMIT_BRANCH == 'develop'
    assert_preserved(install, backup=available)


def test_source_checkout_can_select_stale_saved_branch(install, requests_mock):
    app.BRANCH = 'master'
    app.CUR_COMMIT_BRANCH = 'develop'
    source_release(requests_mock, 'master')
    assert operation('CHECKOUT_BRANCH', branch='master') == 'created'
    assert app.CUR_COMMIT_BRANCH == 'master'
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


@pytest.mark.parametrize('nested_link', [True, False])
def test_manual_reset_preserves_config_symlink_and_target(install, monkeypatch, requests_mock, nested_link):
    target = git_install(install, 'master', monkeypatch)
    database_version(requests_mock, target)
    (install / 'medusa').mkdir()
    link, config = install / 'medusa/custom.ini', install / 'custom.ini'
    if not nested_link:
        link, config = config, link
    config.write_bytes(b'private')
    try:
        link.symlink_to(config)
    except OSError:
        pytest.skip('Creating symlinks is not permitted on this platform')
    app.CONFIG_FILE = str(link)
    app.GIT_RESET = True
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert link.is_symlink()
    assert link.read_bytes() == b'private'


def test_manual_reset_still_cleans_ordinary_source_folder(install, monkeypatch, requests_mock):
    target = git_install(install, 'master', monkeypatch)
    database_version(requests_mock, target)
    (install / 'medusa').mkdir()
    obsolete = install / 'medusa/obsolete.py'
    obsolete.write_bytes(b'old')
    (install / 'start.py').write_bytes(b'local edits')
    app.GIT_RESET = True
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert (install / 'start.py').read_bytes() == b'updated'
    assert not obsolete.exists()
    assert_preserved(install)


@pytest.mark.parametrize('kind', ['git', 'source'])
def test_update_checks_minimum_database_before_backup_and_allows_boundary(install, monkeypatch, requests_mock, kind):
    if kind == 'git':
        target = git_install(install, 'master', monkeypatch)
        original = git(install, 'rev-parse', 'HEAD')
    else:
        target = NEW
        _, download = source_release(requests_mock, 'master')
    database_version(requests_mock, target, version=46, minimum=45)
    assert operation('UPDATE') == 'Update failed'
    if kind == 'git':
        assert git(install, 'rev-parse', 'HEAD') == original
    else:
        assert not download.called
        assert app.CUR_COMMIT_HASH == OLD
    assert (install / 'start.py').read_bytes() == b'original'
    assert_preserved(install, backup=False)

    database_version(requests_mock, target, version=46, minimum=44)
    assert operation('UPDATE') == 'created'
    assert app.CUR_COMMIT_HASH == target
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)


@pytest.mark.parametrize('metadata', [
    'MAX_DB_VERSION = 46',
    'MIN_DB_VERSION = 40',
    'MIN_DB_VERSION = 40 + 5\nMAX_DB_VERSION = 46',
    'MIN_DB_VERSION = 40\nMAX_DB_VERSION = 46.5',
    'MIN_DB_VERSION = 45\nMIN_DB_VERSION = 40\nMAX_DB_VERSION = 46',
    'MIN_DB_VERSION = 47\nMAX_DB_VERSION = 46',
])
def test_source_rejects_unverifiable_database_range(install, requests_mock, metadata):
    _, download = source_release(requests_mock, 'master')
    requests_mock.get('https://raw.githubusercontent.com/pymedusa/Medusa/' + NEW + '/medusa/databases/main_db.py',
                      text=metadata)
    assert operation('UPDATE') == 'Update failed'
    assert not download.called
    assert_preserved(install, backup=False)


@pytest.mark.parametrize('staging', [True, False])
def test_source_cleanup_failure_keeps_installed_commit_and_allows_next_update(install, requests_mock, monkeypatch, staging):
    source_release(requests_mock, 'master')
    remove = shutil.rmtree
    locked = []

    def fail_cleanup(path, *args, **kwargs):
        prefixes = ('.medusa-stage-',) if staging else ('.medusa-update-', '.medusa-cleanup-')
        if Path(path).name.startswith(prefixes):
            locked.append(Path(path))
            raise PermissionError('locked during cleanup')
        return remove(path, *args, **kwargs)

    with monkeypatch.context() as failure:
        failure.setattr(shutil, 'rmtree', fail_cleanup)
        assert operation('UPDATE') == 'created'
    assert len(locked) == 1 and locked[0].exists()
    assert not list(install.glob('.medusa-update-*'))
    assert app.CUR_COMMIT_HASH == NEW
    assert (install / 'start.py').read_bytes() == b'updated'
    assert_preserved(install)

    next_commit = 'c' * 40
    source_release(requests_mock, 'develop', files={'start.py': b'next version'}, commit=next_commit)
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'created'
    assert (install / 'start.py').read_bytes() == b'next version'
    assert app.CUR_COMMIT_BRANCH == 'develop'
    assert app.CUR_COMMIT_HASH == next_commit


def git_branch(install, monkeypatch, requests_mock):
    master = git_install(install, 'master', monkeypatch)
    database_version(requests_mock, master)
    remote = install.parent / 'remote'
    git(remote, 'checkout', '-qb', 'develop')
    (remote / 'start.py').write_bytes(b'develop')
    git(remote, 'commit', '-qam', 'develop')
    return git(remote, 'rev-parse', 'HEAD')


def test_git_branch_preview_and_checkout(install, monkeypatch, requests_mock):
    target = git_branch(install, monkeypatch, requests_mock)
    original = git(install, 'rev-parse', 'HEAD')
    scheduler = CheckVersion()
    database_version(requests_mock, target, version=43)
    assert json.loads(Home.getDBcompare(branch='develop')) == {'status': 'success', 'message': 'downgrade'}
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'Update failed'
    assert git(install, 'rev-parse', 'HEAD') == original
    assert git(install, 'branch', '--show-current') == 'master'
    assert_preserved(install, backup=False)

    database_version(requests_mock, target)
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target == app.CUR_COMMIT_HASH
    assert git(install, 'branch', '--show-current') == app.BRANCH == 'develop'
    assert git(install, 'rev-parse', 'master') == original
    assert (install / 'start.py').read_bytes() == b'develop'
    assert_preserved(install)
    scheduler.list_remote_branches()
    assert scheduler.get_branch() == 'develop'
    assert not scheduler.need_update()
    assert operation('CHECKOUT_BRANCH', branch='master') == 'created'
    assert git(install, 'branch', '--show-current') == 'master'
    assert (install / 'start.py').read_bytes() == b'updated'


@pytest.mark.parametrize('conflict', ['edit', 'local-commit', 'ignored'])
def test_git_branch_switch_preserves_local_changes(install, monkeypatch, requests_mock, conflict):
    target = git_branch(install, monkeypatch, requests_mock)
    app.GIT_RESET = True
    private = install / 'private.txt'
    if conflict == 'ignored':
        private.write_bytes(b'private')
        (install / '.git/info/exclude').write_text('private.txt\n')
        remote = install.parent / 'remote'
        (remote / 'private.txt').write_bytes(b'upstream')
        git(remote, 'add', 'private.txt')
        git(remote, 'commit', '-qm', 'collision')
        target = git(remote, 'rev-parse', 'HEAD')
    elif conflict == 'edit':
        (install / 'start.py').write_bytes(b'private')
    else:
        git(install, 'checkout', '-qb', 'develop')
        (install / 'start.py').write_bytes(b'private')
        git(install, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qam', 'local')
        git(install, 'checkout', '-q', 'master')
    database_version(requests_mock, target)
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'Update failed'
    assert git(install, 'branch', '--show-current') == app.BRANCH == 'master'
    if conflict == 'ignored':
        assert private.read_bytes() == b'private'
    elif conflict == 'edit':
        assert (install / 'start.py').read_bytes() == b'private'
    else:
        assert git(install, 'show', 'develop:start.py') == 'private'


@pytest.mark.parametrize('branch', ['missing', '-bad', 'master:refs/heads/other', 'master~1'])
def test_git_invalid_or_missing_branch_cannot_fall_back_to_installed(install, monkeypatch, requests_mock, branch):
    master = git_install(install, 'master', monkeypatch)
    current = git(install, 'rev-parse', 'HEAD')
    check = database_version(requests_mock, master)
    assert json.loads(Home.getDBcompare(branch=branch))['status'] == 'error'
    assert operation('CHECKOUT_BRANCH', branch=branch) == 'Update failed'
    assert not check.called
    assert git(install, 'rev-parse', 'HEAD') == current
    assert git(install, 'branch', '--show-current') == 'master'
    assert_preserved(install, backup=False)


def test_git_switch_installs_checked_commit_when_branch_advances(install, monkeypatch, requests_mock):
    target = git_branch(install, monkeypatch, requests_mock)

    def advance_branch(request, context):
        remote = install.parent / 'remote'
        (remote / 'start.py').write_bytes(b'unchecked')
        git(remote, 'commit', '-qam', 'next')
        git(install, 'fetch', '-q', 'origin')
        return 'MIN_DB_VERSION = 40\nMAX_DB_VERSION = 44'

    requests_mock.get('https://raw.githubusercontent.com/pymedusa/Medusa/' + target + '/medusa/databases/main_db.py',
                      text=advance_branch)
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'created'
    assert git(install, 'rev-parse', 'origin/develop') != target
    assert git(install, 'rev-parse', 'HEAD') == target
    assert (install / 'start.py').read_bytes() == b'develop'
    assert_preserved(install)


@pytest.mark.parametrize('collision', ['parent', 'directory', 'symlink'])
def test_git_reset_checks_config_path_components(install, monkeypatch, requests_mock, collision):
    git_install(install, 'master', monkeypatch)
    original = git(install, 'rev-parse', 'HEAD')
    remote = install.parent / 'remote'
    config = install / 'custom/settings.ini'
    config.parent.mkdir()
    config.write_bytes(b'private')
    app.GIT_RESET = True
    app.CONFIG_FILE = str(config)
    if collision == 'parent':
        incoming = remote / 'custom'
    elif collision == 'directory':
        incoming = remote / 'custom/settings.ini/file'
    else:
        link = install / 'local.ini'
        try:
            link.symlink_to(config)
        except OSError:
            pytest.skip('Creating symlinks is not permitted on this platform')
        app.CONFIG_FILE = str(link)
        incoming = remote / 'custom/settings.ini'
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(b'upstream')
    git(remote, 'add', 'custom')
    git(remote, 'commit', '-qm', 'collision')
    database_version(requests_mock, git(remote, 'rev-parse', 'HEAD'))
    assert operation('UPDATE') == 'Update failed'
    assert git(install, 'rev-parse', 'HEAD') == original
    assert Path(app.CONFIG_FILE).read_bytes() == config.read_bytes() == b'private'


@pytest.mark.parametrize('incoming', ['custom', 'custom/main.db', 'custom/backup'])
def test_git_reset_protects_separate_data_and_backup(install, monkeypatch, requests_mock, incoming):
    git_install(install, 'master', monkeypatch)
    original = git(install, 'rev-parse', 'HEAD')
    data = install / 'custom'
    data.mkdir()
    shutil.copyfile(install / 'main.db', data / 'main.db')
    monkeypatch.setattr(db.DBConnection, 'path', property(lambda self: str(data / 'main.db')))
    app.DATA_DIR = str(data)
    app.GIT_RESET = True
    remote = install.parent / 'remote'
    (remote / incoming).parent.mkdir(parents=True, exist_ok=True)
    (remote / incoming).write_bytes(b'upstream')
    git(remote, 'add', incoming)
    git(remote, 'commit', '-qm', 'collision')
    database_version(requests_mock, git(remote, 'rev-parse', 'HEAD'))
    assert operation('UPDATE') == 'Update failed'
    assert git(install, 'rev-parse', 'HEAD') == original
    assert (data / 'main.db').read_bytes() == (install / 'main.db').read_bytes()
    assert db.DBConnection().select('SELECT name FROM library') == [{'name': 'Keep this show'}]
    backup, = (data / 'backup').glob('backup-*.zip')
    with ZipFile(backup) as archive:
        assert archive.read('main.db') == (data / 'main.db').read_bytes()

    git(remote, 'rm', '-q', incoming)
    git(remote, 'commit', '-qm', 'remove collision')
    target = git(remote, 'rev-parse', 'HEAD')
    database_version(requests_mock, target)
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert (data / 'main.db').read_bytes() == (install / 'main.db').read_bytes()


@pytest.mark.parametrize('directory', [False, True])
def test_git_reset_preserves_intermediate_config_links(install, monkeypatch, requests_mock, directory):
    target = git_install(install, 'master', monkeypatch)
    database_version(requests_mock, target)
    app.GIT_RESET = True
    middle = install / 'medusa' / 'middle'
    middle.parent.mkdir()
    link = install / 'settings'
    try:
        # Use native separators in the relative targets stored by Windows.
        target_path = install if directory else install / 'config.ini'
        middle.symlink_to(os.path.relpath(target_path, middle.parent), target_is_directory=directory)
        link.symlink_to(middle.relative_to(link.parent), target_is_directory=directory)
    except OSError:
        pytest.skip('Creating symlinks is not permitted on this platform')
    app.CONFIG_FILE = str(link / 'config.ini' if directory else link)
    assert Path(app.CONFIG_FILE).samefile(install / 'config.ini')
    assert operation('UPDATE') == 'created'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert link.is_symlink() and middle.is_symlink()
    assert Path(app.CONFIG_FILE).read_bytes() == (install / 'config.ini').read_bytes()


@pytest.mark.parametrize('dirty', [False, True])
def test_git_branch_switch_reconciles_failed_post_checkout_hook(install, monkeypatch, requests_mock, dirty):
    target = git_branch(install, monkeypatch, requests_mock)
    database_version(requests_mock, target)
    hook = install / '.git/hooks/post-checkout'
    edit = b'echo edited > start.py\n' if dirty else b''
    hook.write_bytes(b'#!/bin/sh\necho ran > hook-ran\n' + edit + b'exit 1\n')
    hook.chmod(0o755)
    result = operation('CHECKOUT_BRANCH', branch='develop')
    assert (install / 'hook-ran').read_text().strip() == 'ran'
    assert git(install, 'branch', '--show-current') == 'develop'
    assert git(install, 'rev-parse', 'HEAD') == target
    assert result == ('Update failed' if dirty else 'created')
    assert app.BRANCH == app.CUR_COMMIT_BRANCH == 'develop'
    assert app.CUR_COMMIT_HASH == target
    assert (install / 'start.py').read_text().strip() == ('edited' if dirty else 'develop')
    assert operation('CHECKOUT_BRANCH', branch='develop') == 'Already on branch'
    assert_preserved(install)


@pytest.mark.parametrize('kind', ['CHECKFORUPDATE', 'NEED_UPDATE'])
def test_check_timeout_then_current_then_available(install, requests_mock, kind):
    requests_mock.get('https://api.github.com:443/orgs/pymedusa', exc=Timeout('offline'))
    app.NEWEST_VERSION_STRING = 'stale update'
    assert operation(kind) == (503, 'Unable to check for updates. Please try again.')
    ui.notifications.message.assert_not_called()
    source_release(requests_mock, 'master')
    requests_mock.get(API + '/compare/master...' + OLD,
                      json={'base_commit': {'sha': OLD}, 'ahead_by': 0, 'behind_by': 0})
    assert operation(kind) == ('Version already up to date' if kind == 'CHECKFORUPDATE' else 'Update not needed')
    source_release(requests_mock, 'master')
    assert operation(kind) == 'created'
    assert_preserved(install, backup=False)


def test_failed_check_does_not_trigger_scheduled_update_or_v1_success(install, monkeypatch, requests_mock):
    requests_mock.get('https://api.github.com:443/orgs/pymedusa', exc=Timeout('offline'))
    monkeypatch.setattr(helpers, 'get_broken_providers', lambda: None)
    monkeypatch.setattr(app, 'events', Mock())
    app.AUTO_UPDATE = True
    checker = CheckVersion()
    monkeypatch.setattr(checker, 'check_for_new_news', Mock())
    checker.run(force=True)
    assert not checker.amActive
    app.events.put.assert_not_called()
    ui.notifications.message.assert_not_called()
    assert CMD_CheckVersion([], {}).run()['result'] == 'failure'
    assert_preserved(install, backup=False)


def test_docker_check_failure_and_retry(install, requests_mock):
    app.RUNS_IN_DOCKER = True
    requests_mock.get('https://api.github.com:443/orgs/pymedusa', exc=Timeout('offline'))
    assert operation('CHECKFORUPDATE') == (503, 'Unable to check for updates. Please try again.')
    source_release(requests_mock, 'master')
    latest = requests_mock.get(API + '/releases/latest', json={'tag_name': 'v99.0.0'})
    assert operation('CHECKFORUPDATE') == 'created'
    assert latest.call_count == 1
    assert 'Pull the latest Docker image' in app.NEWEST_VERSION_STRING
    assert_preserved(install, backup=False)
