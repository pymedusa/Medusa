"""Check a staged package with the running interpreter, isolated from vendored modules."""

import json
import sys
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement


def check_requirements(root):
    """Require installed versions and direct URLs to match the package's runtime pins."""
    for filename in ('requirements.txt', 'requirements-release.txt'):
        for line in (root / filename).read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#') or line == '-r requirements.txt':
                continue
            requirement = Requirement(line)
            if requirement.marker and not requirement.marker.evaluate():
                continue
            installed = distribution(requirement.name)
            if installed.version not in requirement.specifier:
                raise ValueError('Incompatible package: {0}'.format(requirement.name))
            if requirement.url:
                origin = json.loads(installed.read_text('direct_url.json') or '{}')
                if origin.get('url') != requirement.url:
                    raise ValueError('Different package source: {0}'.format(requirement.name))


if __name__ == '__main__':
    check_requirements(Path(sys.argv[1]))
