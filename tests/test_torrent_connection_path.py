# coding=utf-8
"""Connection tests must validate the directory entered in the settings form."""

from medusa import app
from medusa.clients.torrent.downloadstation import DownloadStationAPI
from medusa.server.web.home.handler import Home

from mock import Mock

import pytest


@pytest.mark.parametrize('path', ['/volume1/new-downloads', '', None])
def test_connection_uses_unsaved_directory(path, monkeypatch):
    monkeypatch.setattr(app, 'TORRENT_PATH', 'saved/downloads')
    monkeypatch.setattr(DownloadStationAPI, '_get_auth', Mock(return_value=True))
    checked = []

    def check_path(client):
        checked.append(client.torrent_path)
        return True

    monkeypatch.setattr(DownloadStationAPI, '_check_path', check_path)
    assert Home.testTorrent('downloadstation', 'http://nas.test:5000', 'user', 'pass', path).startswith('Success')
    assert checked == ['saved/downloads' if path is None else path]
    assert app.TORRENT_PATH == 'saved/downloads'


def test_invalid_unsaved_directory_returns_validation_error(monkeypatch):
    monkeypatch.setattr(app, 'TORRENT_PATH', 'saved/downloads')
    monkeypatch.setattr(DownloadStationAPI, '_get_auth', Mock(return_value=True))

    def check_path(client):
        client.message = 'Invalid directory: ' + client.torrent_path
        return False

    monkeypatch.setattr(DownloadStationAPI, '_check_path', check_path)
    assert Home.testTorrent('downloadstation', 'http://nas.test', 'user', 'pass', 'invalid') == 'Invalid directory: invalid'
