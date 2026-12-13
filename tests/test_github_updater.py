# coding=utf-8
"""Exercise Git updater behavior without touching the application checkout."""

from types import SimpleNamespace
from unittest.mock import Mock, call

from medusa import app
from medusa.updater import github_updater
from medusa.updater.github_updater import ERROR_MESSAGE, GitUpdateManager

import pytest


@pytest.fixture
def git(monkeypatch, tmp_path):
    """Mock the process boundary and restore every application setting we mutate."""
    settings = {
        '_GIT_PATH': '', 'GIT_ORG': 'example', 'GIT_REPO': 'Medusa',
        'GIT_REMOTE': 'mirror', 'GIT_REMOTE_URL': 'https://example.com/Medusa.git',
        'GIT_RESET': False, 'GIT_RESET_BRANCHES': [], 'BRANCH': 'develop',
        'PROG_DIR': str(tmp_path), 'WEB_ROOT': '/medusa', '_VERSION_NOTIFY': True,
        'NOTIFY_ON_UPDATE': False, 'CUR_COMMIT_HASH': None, 'NEWEST_VERSION_STRING': None,
    }
    for name, value in settings.items():
        monkeypatch.setattr(app, name, value)
    process = Mock(returncode=0)
    process.communicate.return_value = (b'', None)
    popen = Mock(return_value=process)
    monkeypatch.setattr(github_updater.subprocess, 'Popen', popen)
    return popen


@pytest.fixture
def manager(git, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(GitUpdateManager, '_run_git', Mock(side_effect=[
            ('git version 2.40.0', None, 0), ('refs/heads/develop', None, 0),
        ]))
        return GitUpdateManager()


def test_initial_state(manager):
    assert str(manager) == 'GitHub Updater'
    assert manager._git_path == 'git'
    assert (manager.github_org, manager.github_repo, manager.branch) == ('example', 'Medusa', 'develop')
    assert manager.current_commit_hash is None
    assert manager.newest_commit_hash is None
    assert (manager.commits_behind, manager.commits_ahead) == (0, 0)


@pytest.mark.parametrize('system,configured,exists,statuses,expected', [
    ('Linux', '', False, [0], 'git'),
    ('Linux', '/custom Git/git', True, [0], '"/custom Git/git"'),
    ('Linux', '/missing/git', False, [0], 'git'),
    ('Linux', '', False, [1], None),
    ('Darwin', '', False, [1, 0], '/usr/local/git/bin/git'),
    ('Darwin', '', False, [1, 1], None),
    ('Windows', 'C:/Git/git.exe', True, [1, 0], '"c:/git/git.exe"'),
    ('Windows', '', False, [1], None),
])
def test_find_git(manager, monkeypatch, system, configured, exists, statuses, expected):
    monkeypatch.setattr(app, '_GIT_PATH', configured)
    monkeypatch.setattr(github_updater.platform, 'system', lambda: system)
    monkeypatch.setattr(github_updater.os.path, 'isfile', lambda path: exists)
    run = Mock(side_effect=[('', None, status) for status in statuses])
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager._find_working_git() == expected
    assert run.call_count == len(statuses)
    if expected:
        assert run.call_args == call(expected, 'version')


@pytest.mark.parametrize('output,status,expected_status', [
    (b'  caf\xc3\xa9\n', 0, 0), ('  text\n', 0, 0), (b'', 0, 0),
    (b'please stash changes', 1, 1), (b'failed', 1, 1), (b'', 1, 1),
    (b'not a repository', 128, 128),
    (b'unknown option set-upstream-to', 129, 129), (b'usage error', 129, 129),
    (b'other error', 7, 1),
])
def test_run_git(manager, git, output, status, expected_status, monkeypatch):
    git.return_value.communicate.return_value = (output, None)
    git.return_value.returncode = status
    monkeypatch.setattr(app, 'NEWEST_VERSION_STRING', ERROR_MESSAGE)
    expected = output.decode('utf-8') if isinstance(output, bytes) else output
    assert manager._run_git('git', 'status') == (expected.strip(), None, expected_status)
    assert app.NEWEST_VERSION_STRING is None
    git.assert_called_once_with(
        'git status', stdin=github_updater.subprocess.PIPE, stdout=github_updater.subprocess.PIPE,
        stderr=github_updater.subprocess.STDOUT, shell=True, cwd=app.PROG_DIR,
    )


def test_run_git_os_error(manager, git):
    git.side_effect = OSError('cannot execute')
    assert manager._run_git('git', 'status') == (None, None, 1)


@pytest.mark.parametrize('notify', [True, False])
def test_missing_git_then_retry(manager, git, monkeypatch, notify):
    monkeypatch.setattr(app, '_VERSION_NOTIFY', notify)
    monkeypatch.setattr(manager, '_find_working_git', Mock(side_effect=[None, '/bin/git']))
    assert manager._run_git(None, 'status') == (None, None, 1)
    assert app.NEWEST_VERSION_STRING == (ERROR_MESSAGE if notify else None)
    git.assert_not_called()
    assert manager._run_git(None, 'status') == ('', None, 0)
    assert manager._git_path == '/bin/git'
    assert app.NEWEST_VERSION_STRING is None


@pytest.mark.parametrize('output,status,expected', [
    (' abc123\n', 0, True), ('not a hash', 0, False), ('ABC123', 0, False),
    ('', 0, False), (None, 1, False), ('abc123', 128, False),
])
@pytest.mark.parametrize('newest', [False, True])
def test_commit_hash_validation(manager, monkeypatch, output, status, expected, newest):
    manager._cur_commit_hash = 'previous'
    manager._newest_commit_hash = 'previous'
    monkeypatch.setattr(app, 'CUR_COMMIT_HASH', 'previous')
    run = Mock(return_value=(output, None, status))
    if newest:
        run.side_effect = [('', None, 0)] * 4 + [(output, None, status)]
    monkeypatch.setattr(manager, '_run_git', run)
    result = manager.update_newest_commit_hash() if newest else manager.update_commit_hash()
    assert result is expected
    value = 'abc123' if expected else 'previous'
    assert (manager.newest_commit_hash if newest else manager.current_commit_hash) == value
    assert app.CUR_COMMIT_HASH == ('previous' if newest else value)
    if newest:
        assert run.call_args_list == [
            call('git', 'config remote.mirror.url https://example.com/Medusa.git'),
            call('git', 'config remote.mirror.pushurl https://example.com/Medusa.git'),
            call('git', 'branch develop --set-upstream-to origin/develop'),
            call('git', 'fetch --prune mirror'),
            call('git', 'rev-parse --verify --quiet "@{upstream}"'),
        ]


def test_fetch_failure_preserves_hash(manager, monkeypatch):
    manager._newest_commit_hash = 'previous'
    run = Mock(side_effect=[('', None, 0)] * 3 + [('offline', None, 128)])
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager.update_newest_commit_hash() is False
    assert manager.newest_commit_hash == 'previous'
    assert run.call_args == call('git', 'fetch --prune mirror')


@pytest.mark.parametrize('output,status,expected', [
    (' refs/heads/feature/test\n', 0, 'feature/test'), ('refs/heads/', 0, ''),
    ('', 0, ''), (None, 1, ''), ('refs/heads/master', 128, ''),
])
def test_installed_branch(manager, monkeypatch, output, status, expected):
    monkeypatch.setattr(manager, '_run_git', Mock(return_value=(output, None, status)))
    assert manager._find_installed_branch() == expected
    assert app.BRANCH == (expected or 'develop')


@pytest.mark.parametrize('newest', [False, True])
@pytest.mark.parametrize('tag,expected', [('v1.2.3', '1.2.3'), ('1.2.3', '1.2.3'), ('', None)])
def test_versions_refresh_hash(manager, monkeypatch, newest, tag, expected):
    responses = [('', None, 0)] * 4 if newest else []
    run = Mock(side_effect=responses + [('abc123', None, 0), (tag, None, 0)])
    monkeypatch.setattr(manager, '_run_git', run)
    assert (manager.newest_version if newest else manager.current_version) == expected
    assert run.call_args == call('git', 'describe --tags --abbrev=0 abc123')


@pytest.mark.parametrize('output,behind,ahead', [('', 0, 0), ('<abc\n<def\n>123', 2, 1), ('>abc', 0, 1)])
def test_need_update_counts_commits(manager, monkeypatch, output, behind, ahead):
    run = Mock(side_effect=[('refs/heads/develop', None, 0), ('abc123', None, 0)]
               + [('', None, 0)] * 4 + [('def456', None, 0), (output, None, 0)])
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager.need_update() is bool(behind or ahead)
    assert (manager.commits_behind, manager.commits_ahead) == (behind, ahead)
    assert (manager.current_commit_hash, manager.newest_commit_hash) == ('abc123', 'def456')
    assert bool(app.NEWEST_VERSION_STRING) is bool(behind or ahead)


def test_branch_change_needs_update_without_fetch(manager, monkeypatch):
    run = Mock(return_value=('refs/heads/master', None, 0))
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager.need_update() is True
    assert all(args == call('git', 'symbolic-ref -q HEAD') for args in run.call_args_list)


def test_update_check_exception(manager, monkeypatch):
    monkeypatch.setattr(manager, 'check_for_update', Mock(side_effect=RuntimeError('offline')))
    monkeypatch.setattr(manager, '_find_installed_branch', lambda: 'develop')
    assert manager.need_update() is False
    assert app.NEWEST_VERSION_STRING is None


@pytest.mark.parametrize('behind,ahead,reset,newest,fragment', [
    (1, 0, False, 'def456', "you're 1 commit behind"),
    (2, 1, False, 'def456', "you're 2 commits behind and 1 commit ahead"),
    (0, 2, True, None, "you're 0 commit behind and 2 commits ahead"),
    (0, 1, False, None, 'Local branch is ahead of develop. Automatic update not possible'),
    (0, 0, False, None, None),
])
def test_update_text(manager, monkeypatch, behind, ahead, reset, newest, fragment):
    manager._num_commits_behind, manager._num_commits_ahead = behind, ahead
    manager._cur_commit_hash, manager._newest_commit_hash = 'abc123', newest
    monkeypatch.setattr(app, 'GIT_RESET', reset)
    manager._set_update_text()
    if fragment is None:
        assert app.NEWEST_VERSION_STRING is None
    else:
        assert fragment in app.NEWEST_VERSION_STRING
        if behind or reset:
            suffix = '/compare/abc123...def456' if newest else '/commits/'
            assert 'href="http://github.com/example/Medusa{0}"'.format(suffix) in app.NEWEST_VERSION_STRING
            assert '<a href="/medusa/home/update">Update Now</a>' in app.NEWEST_VERSION_STRING


@pytest.mark.parametrize('enabled,branches,allowed', [
    (False, [], False), (False, ['develop'], False), (True, [], True),
    (True, ['develop'], True), (True, ['master'], False),
])
def test_reset_policy_and_update_permission(manager, monkeypatch, enabled, branches, allowed):
    monkeypatch.setattr(app, 'GIT_RESET', enabled)
    monkeypatch.setattr(app, 'GIT_RESET_BRANCHES', branches)
    assert manager._is_hard_reset_allowed() is allowed
    manager._num_commits_ahead = 1
    assert manager.can_update() is allowed
    manager._num_commits_ahead = 0
    assert manager.can_update() is True
    monkeypatch.setattr(github_updater.sys, 'version_info', SimpleNamespace(major=2))
    assert manager.can_update() is False


@pytest.mark.parametrize('status,reset,notify,notification_error', [
    (0, False, False, False), (0, True, True, False), (0, False, True, True),
    (128, False, True, False),
])
def test_update(manager, monkeypatch, status, reset, notify, notification_error):
    monkeypatch.setattr(app, 'GIT_RESET', reset)
    monkeypatch.setattr(app, 'NOTIFY_ON_UPDATE', notify)
    notification = Mock(side_effect=RuntimeError('offline') if notification_error else None)
    monkeypatch.setattr(github_updater.notifiers, 'notify_git_update', notification)

    def run_git(path, command):
        if command == 'symbolic-ref -q HEAD':
            return 'refs/heads/develop', None, 0
        if command == 'pull -f mirror develop':
            return '', None, status
        if command == 'rev-parse HEAD':
            return 'abc123', None, 0
        return '', None, 0

    run = Mock(side_effect=run_git)
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager.update() is (status == 0)
    commands = [args.args[1] for args in run.call_args_list]
    assert commands[:2] == ['config remote.mirror.url https://example.com/Medusa.git',
                            'config remote.mirror.pushurl https://example.com/Medusa.git']
    cleans = [index for index, command in enumerate(commands) if command.startswith('clean ')]
    assert len(cleans) == 2
    assert cleans[0] < commands.index('pull -f mirror develop') < cleans[1]
    assert ('reset --hard mirror/develop' in commands) is reset
    if reset:
        assert commands.index('reset --hard mirror/develop') < cleans[0]
    assert app.CUR_COMMIT_HASH == ('abc123' if status == 0 else None)
    assert manager.current_commit_hash == app.CUR_COMMIT_HASH
    if status == 0 and notify:
        notification.assert_called_once_with('abc123')
    else:
        notification.assert_not_called()


def test_update_wrong_branch_does_not_pull_or_notify(manager, monkeypatch):
    run = Mock(return_value=('refs/heads/master', None, 0))
    monkeypatch.setattr(manager, '_run_git', run)
    notification = Mock()
    monkeypatch.setattr(github_updater.notifiers, 'notify_git_update', notification)
    assert manager.update() is False
    assert not any(args.args[1].startswith('pull ') for args in run.call_args_list)
    assert app.CUR_COMMIT_HASH is None
    notification.assert_not_called()


@pytest.mark.parametrize('status', [0, 1])
def test_clean_and_reset(manager, monkeypatch, status):
    folders = ['lib', 'lib2', 'lib3', 'ext', 'ext2', 'ext3', 'medusa', 'static']
    for name, folder in zip(['LIB_FOLDER', 'LIB2_FOLDER', 'LIB3_FOLDER', 'EXT_FOLDER',
                             'EXT2_FOLDER', 'EXT3_FOLDER', 'SRC_FOLDER', 'STATIC_FOLDER'], folders):
        monkeypatch.setattr(app, name, folder)
    monkeypatch.setattr(app, 'LEGACY_SRC_FOLDERS', ('sickbeard',))
    run = Mock(return_value=('', None, status))
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager.clean() == status
    run.assert_called_once_with('git', 'clean -d -f -x lib lib2 lib3 ext ext2 ext3 medusa static sickbeard')
    assert manager.reset() is (True if status == 0 else None)
    assert run.call_args == call('git', 'reset --hard mirror/develop')


@pytest.mark.parametrize('output,status,expected', [
    ('abc123\trefs/heads/develop\ndef456\trefs/heads/feature/test\n', 0, ['develop', 'feature/test']),
    ('', 0, []), (None, 128, []),
])
def test_remote_branches(manager, monkeypatch, output, status, expected):
    run = Mock(side_effect=[('', None, 0), ('', None, 0),
                            ('refs/heads/master', None, 0), (output, None, status)])
    monkeypatch.setattr(manager, '_run_git', run)
    assert manager.list_remote_branches() == expected
    assert app.BRANCH == 'master'
    assert run.call_args == call('git', 'ls-remote --heads mirror')
