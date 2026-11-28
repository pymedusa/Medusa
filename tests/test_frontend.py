"""The React entry point must work on old deep links and prefixed installs."""
from html.parser import HTMLParser

from medusa import app
from medusa.server.frontend import render_frontend

import pytest


class EntryParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


@pytest.mark.parametrize('root', ['', '/medusa', '/medusa/'])
@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_frontend_assets_and_configuration(tmp_path, monkeypatch, root, theme):
    index = tmp_path / 'static' / 'web' / 'index.html'
    index.parent.mkdir(parents=True)
    index.write_text('<html lang="en"><head><script src="./assets/app.js"></script>'
                     '<link rel="stylesheet" href="./assets/app.css"></head></html>')
    monkeypatch.setattr(app, 'PROG_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'WEB_ROOT', root)
    monkeypatch.setattr(app, 'THEME_NAME', theme)
    parsed = EntryParser()
    parsed.feed(render_frontend())
    assert ('html', {'lang': 'en', 'data-theme': theme}) in parsed.elements
    assert ('meta', {'name': 'medusa-web-root', 'content': root.rstrip('/')}) in parsed.elements
    assert ('script', {'src': root.rstrip('/') + '/react/assets/app.js'}) in parsed.elements
    assert ('link', {'rel': 'stylesheet', 'href': root.rstrip('/') + '/react/assets/app.css'}) in parsed.elements


def test_frontend_escapes_configuration(tmp_path, monkeypatch):
    index = tmp_path / 'static' / 'web' / 'index.html'
    index.parent.mkdir(parents=True)
    index.write_text('<html lang="en"><head></head></html>')
    monkeypatch.setattr(app, 'PROG_DIR', str(tmp_path))
    monkeypatch.setattr(app, 'WEB_ROOT', '/test" onload="alert(1)')
    monkeypatch.setattr(app, 'THEME_NAME', 'dark')
    parsed = EntryParser()
    parsed.feed(render_frontend())
    assert all('onload' not in attrs for _, attrs in parsed.elements)


def test_frontend_missing_build_has_actionable_error(tmp_path, monkeypatch):
    monkeypatch.setattr(app, 'PROG_DIR', str(tmp_path))
    with pytest.raises(RuntimeError, match='pnpm --filter @medusa/web build'):
        render_frontend()
