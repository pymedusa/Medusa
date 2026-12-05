"""Scope NZB history identifiers to the client connection that accepted them."""
import hashlib
import json

from medusa import app


def task_prefix(method):
    """Return an opaque namespace for the configured server and account."""
    if method == 'sabnzbd':
        identity = [app.SAB_HOST, app.SAB_USERNAME, app.SAB_APIKEY]
    else:
        identity = [app.NZBGET_HOST, app.NZBGET_USE_HTTPS, app.NZBGET_USERNAME]
    digest = hashlib.sha256(json.dumps(identity).encode('utf-8')).hexdigest()
    return '{}:{}:'.format(method, digest)


def native_id(task_id, method):
    """Resolve owned identifiers, retaining read support for legacy records."""
    value = str(task_id)
    if ':' not in value:
        return value
    prefix = task_prefix(method)
    return value[len(prefix):] if value.startswith(prefix) else None
