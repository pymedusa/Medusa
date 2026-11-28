"""Serve the packaged React application under Medusa's configured web root."""
from html import escape
from pathlib import Path

from medusa import app


def render_frontend():
    """Use absolute asset URLs so direct links and prefixed installations work."""
    index = Path(app.PROG_DIR) / 'static' / 'web' / 'index.html'
    if not index.is_file():
        raise RuntimeError('React frontend is not built. Run pnpm --filter @medusa/web build.')
    root = escape(app.WEB_ROOT.rstrip('/'), quote=True)
    content = index.read_text(encoding='utf-8')
    content = content.replace('<html lang="en">', '<html lang="en" data-theme="' + escape(app.THEME_NAME, quote=True) + '">')
    content = content.replace('./assets/', root + '/react/assets/')
    return content.replace('<head>', '<head><meta name="medusa-web-root" content="' + root + '">', 1)
