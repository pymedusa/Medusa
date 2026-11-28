"""Detect local Git identities without fetching or changing the application's checkout."""
import subprocess

from medusa import app
from medusa.updater.github_updater import GitUpdateManager
from medusa.updater.source_updater import SourceUpdateManager
from medusa.updater.version_checker import CheckVersion

import pytest


def git(directory, *args):
    """Run Git only inside temporary repositories created by these tests."""
    return subprocess.check_output(['git', '-C', str(directory), *args], text=True).strip()


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """Create a local commit with no remotes and preserve all application state."""
    root = tmp_path / 'repository'
    root.mkdir()
    git(root, 'init', '--quiet', '--initial-branch=fixture/main')
    git(root, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
        'commit', '--quiet', '--allow-empty', '-m', 'Fixture commit')
    for name, value in {
        'PROG_DIR': str(root), 'RUNS_IN_DOCKER': False, 'GIT_PATH': '',
        'BRANCH': 'stale-configured-branch', 'CUR_COMMIT_HASH': '',
        'NEWEST_VERSION_STRING': None, 'GIT_RESET': True,
    }.items():
        monkeypatch.setattr(app, name, value)
    return root


def test_normal_checkout_uses_actual_branch_and_commit(repository):
    """The installed branch wins over stale configuration without any remote calls."""
    updater = CheckVersion().updater
    assert isinstance(updater, GitUpdateManager)
    assert updater.branch == app.BRANCH == 'fixture/main'
    assert updater.update_commit_hash()
    assert app.CUR_COMMIT_HASH == git(repository, 'rev-parse', 'HEAD')
    assert git(repository, 'remote') == ''


def test_linked_worktree_uses_its_own_branch(repository, tmp_path, monkeypatch):
    """A .git file points at the linked worktree's HEAD, not the main checkout's."""
    worktree = tmp_path / 'linked worktree'
    git(repository, 'worktree', 'add', '--quiet', '-b', 'fixture/linked', str(worktree))
    assert (worktree / '.git').is_file()
    monkeypatch.setattr(app, 'PROG_DIR', str(worktree))
    updater = CheckVersion().updater
    assert isinstance(updater, GitUpdateManager)
    assert updater.branch == app.BRANCH == 'fixture/linked'
    assert updater.update_commit_hash()
    assert app.CUR_COMMIT_HASH == git(worktree, 'rev-parse', 'HEAD')
    assert git(repository, 'branch', '--show-current') == 'fixture/main'
    assert git(worktree, 'status', '--porcelain') == ''


def test_detached_head_clears_stale_branch_and_disables_updates(repository):
    """An unattached commit cannot be mislabeled or used as an automatic pull target."""
    git(repository, 'checkout', '--quiet', '--detach')
    updater = CheckVersion().updater
    assert isinstance(updater, GitUpdateManager)
    assert updater.branch == app.BRANCH == ''
    assert updater.update_commit_hash()
    assert app.CUR_COMMIT_HASH == git(repository, 'rev-parse', 'HEAD')
    assert not updater.can_update()


def test_source_archive_preserves_configured_branch(tmp_path, monkeypatch):
    """A source install keeps its configured update target without requiring Git."""
    monkeypatch.setattr(app, 'PROG_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'RUNS_IN_DOCKER', False)
    monkeypatch.setattr(app, 'BRANCH', 'develop')
    updater = CheckVersion().updater
    assert isinstance(updater, SourceUpdateManager)
    assert updater.branch == 'develop'
