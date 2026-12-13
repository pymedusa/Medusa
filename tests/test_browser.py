# coding=utf-8
"""Filesystem browser listings and platform-specific navigation."""

import ctypes
import logging
import ntpath
import os
import posixpath
from types import SimpleNamespace
from unittest.mock import Mock

from medusa import browser

import pytest


@pytest.mark.parametrize('include_files', [False, True])
def test_file_list_filters_protected_names(tmp_path, include_files):
    """Filter protected names case-insensitively without hiding all dot directories."""
    for name in ('BOOT', 'bootmgr', 'Cache', 'config.msi', 'MSOCache', 'Recovery',
                 '$Recycle.Bin', 'Recycler', 'System Volume Information',
                 'Temporary Internet Files', '.fseventd', '.Spotlight', '.Trashes',
                 '.vol', 'CachedMessages', 'Caches', 'Trash', '.GIT'):
        (tmp_path / name).mkdir()
    for name in ('Series', '.library', 'café'):
        (tmp_path / name).mkdir()
    episode = tmp_path / 'episode.mkv'
    episode.write_text('episode content', encoding='utf-8')

    expected = [{'name': name, 'path': str(tmp_path / name)}
                for name in ('Series', '.library', 'café')]
    if include_files:
        expected.append({'name': episode.name, 'path': str(episode), 'isFile': True})
    assert sorted(browser.get_file_list(str(tmp_path), include_files), key=lambda entry: entry['name']) == sorted(
        expected, key=lambda entry: entry['name'])
    assert episode.read_text(encoding='utf-8') == 'episode content'


@pytest.mark.parametrize('include_parent', [False, True])
@pytest.mark.parametrize('include_files', [False, True])
def test_list_folders_sorted_payload(tmp_path, include_parent, include_files):
    for name in ('Zulu', 'alpha'):
        (tmp_path / name).mkdir()
    (tmp_path / 'Bravo.mkv').touch()
    expected = [{'currentPath': str(tmp_path)}]
    if include_parent:
        expected.append({'name': '..', 'path': str(tmp_path.parent)})
    expected.append({'name': 'alpha', 'path': str(tmp_path / 'alpha')})
    if include_files:
        expected.append({'name': 'Bravo.mkv', 'path': str(tmp_path / 'Bravo.mkv'), 'isFile': True})
    expected.append({'name': 'Zulu', 'path': str(tmp_path / 'Zulu')})

    assert browser.list_folders(str(tmp_path), include_parent, include_files) == expected


def test_empty_folder_and_relative_path(tmp_path, monkeypatch):
    (tmp_path / 'empty').mkdir()
    monkeypatch.chdir(tmp_path)
    assert browser.list_folders(os.path.join('empty', '..', 'empty', '.')) == [
        {'currentPath': str(tmp_path / 'empty')}]


@pytest.mark.parametrize('suffix', ['missing/nested', 'episode.mkv'])
def test_invalid_path_uses_nearest_existing_directory(tmp_path, suffix):
    (tmp_path / 'episode.mkv').touch()
    assert browser.list_folders(str(tmp_path / suffix)) == [{'currentPath': str(tmp_path)}]


@pytest.mark.parametrize('include_files', [False, True])
def test_unreadable_directory_falls_back_to_parent(tmp_path, monkeypatch, caplog, include_files):
    # Legacy test collection configures application loggers to stop propagation.
    logger = logging.Logger('test.browser', level=logging.WARNING)
    logger.addHandler(caplog.handler)
    monkeypatch.setattr(browser, 'log', logger)
    blocked = tmp_path / 'blocked'
    blocked.mkdir()
    (tmp_path / 'episode.mkv').touch()
    real_listdir = os.listdir

    def listdir(path):
        if path == str(blocked):
            raise PermissionError('access denied')
        return real_listdir(path)

    monkeypatch.setattr(browser.os, 'listdir', listdir)
    # The current contract keeps the requested path in the header on fallback.
    expected = [{'currentPath': str(blocked)}, {'name': '..', 'path': str(tmp_path)},
                {'name': 'blocked', 'path': str(blocked)}]
    if include_files:
        expected.append({'name': 'episode.mkv', 'path': str(tmp_path / 'episode.mkv'), 'isFile': True})
    assert browser.list_folders(str(blocked), True, include_files) == expected
    assert str(blocked) in caplog.text
    assert 'access denied' in caplog.text


def test_unreadable_parent_propagates_error(tmp_path, monkeypatch):
    def listdir(path):
        raise PermissionError('access denied: {0}'.format(path))

    monkeypatch.setattr(browser.os, 'listdir', listdir)
    with pytest.raises(PermissionError, match='access denied') as error:
        browser.list_folders(str(tmp_path))
    assert str(tmp_path.parent) in str(error.value)


@pytest.fixture
def simulated_os(monkeypatch):
    """Replace only browser's os reference, keeping pytest's platform intact."""
    def configure(name, path_module, isdir):
        path = SimpleNamespace(
            isdir=isdir, dirname=path_module.dirname, abspath=path_module.abspath,
            normpath=path_module.normpath, basename=path_module.basename, join=path_module.join)
        fake_os = SimpleNamespace(name=name, path=path, listdir=Mock(return_value=[]))
        monkeypatch.setattr(browser, 'os', fake_os)
        return fake_os
    return configure


@pytest.mark.parametrize('bitmask, expected', [
    (0, []), (1, ['A']), (1 << 25, ['Z']),
    ((1 << 2) | (1 << 3) | (1 << 25), ['C', 'D', 'Z']),
])
def test_windows_drive_bitmask(simulated_os, monkeypatch, bitmask, expected):
    simulated_os('nt', ntpath, lambda path: False)
    windll = SimpleNamespace(kernel32=SimpleNamespace(GetLogicalDrives=Mock(return_value=bitmask)))
    monkeypatch.setattr(ctypes, 'windll', windll, raising=False)
    assert browser.get_win_drives() == expected


def test_drive_detection_rejects_non_windows(simulated_os):
    simulated_os('posix', posixpath, lambda path: True)
    with pytest.raises(AssertionError):
        browser.get_win_drives()


@pytest.mark.parametrize('drives', [[], ['C', 'Z']])
def test_windows_root_lists_drives(simulated_os, monkeypatch, drives):
    fake_os = simulated_os('nt', ntpath, lambda path: False)
    monkeypatch.setattr(browser, 'get_win_drives', lambda: drives)
    assert browser.list_folders('', True, True) == [{'currentPath': 'Root'}] + [
        {'name': letter + ':\\', 'path': letter + ':\\'} for letter in drives]
    fake_os.listdir.assert_not_called()


def test_windows_drive_root_parent_is_drive_selector(simulated_os):
    simulated_os('nt', ntpath, lambda path: True)
    assert browser.list_folders('C:\\', True) == [
        {'currentPath': 'C:\\'}, {'name': '..', 'path': ''}]


@pytest.mark.parametrize('path', ['', '/', '/missing/nested'])
def test_posix_root_has_no_parent(simulated_os, path):
    simulated_os('posix', posixpath, lambda path: path == '/')
    assert browser.list_folders(path, True) == [{'currentPath': '/'}]


def test_unavailable_root_returns_to_drive_selector(simulated_os, monkeypatch):
    simulated_os('nt', ntpath, lambda path: False)
    monkeypatch.setattr(browser, 'get_win_drives', lambda: ['C'])
    assert browser.list_folders('Z:\\missing') == [
        {'currentPath': 'Root'}, {'name': 'C:\\', 'path': 'C:\\'}]
