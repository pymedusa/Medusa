#!/usr/bin/env python3
"""Export API v2 contracts without starting Medusa or loading user data.

Example: .venv/bin/python scripts/export_openapi.py --output /tmp/medusa-openapi.json
This does not run a frontend generator or update its checked-in snapshot.
"""
import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def build_schema(web_root=''):
    """Build the same API routes and documentation used by the live server."""
    sys.path.insert(0, str(ROOT))
    from fastapi import FastAPI
    # Match normal application domain import order without starting services.
    import medusa.tv  # noqa: F401
    from medusa.server.api.v2.contracts import configure_api_schema
    from medusa.server.api.v2.router import build_api_router
    from medusa.server.core import get_api_controllers

    application = FastAPI(title='Medusa')
    configure_api_schema(application)
    prefix = '/' + web_root.strip('/') if web_root.strip('/') else ''
    build_api_router(get_api_controllers(), prefix + '/api/v2', router=application)
    return application.openapi()


def main():
    """Write deterministic JSON to stdout or the explicitly requested file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--web-root', default='')
    arguments = parser.parse_args()
    text = json.dumps(build_schema(arguments.web_root), indent=2, sort_keys=True) + '\n'
    if arguments.output:
        arguments.output.write_text(text, encoding='utf-8')
    else:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
