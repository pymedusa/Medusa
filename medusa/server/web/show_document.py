"""HTML documents for an existing show, with real resource HTTP status codes."""
import re

from starlette.responses import HTMLResponse

from medusa.server.frontend import render_frontend
from medusa.tv.series import Series, SeriesIdentifier


def show_document(showslug=None):
    """Return the frontend even for missing shows so its not-found UI can render."""
    identifier = None
    if isinstance(showslug, str) and re.fullmatch(r'[a-z]+[1-9][0-9]*', showslug):
        identifier = SeriesIdentifier.from_slug(showslug)
    exists = identifier is not None and Series.find_by_identifier(identifier) is not None
    return HTMLResponse(render_frontend(), status_code=200 if exists else 404)
