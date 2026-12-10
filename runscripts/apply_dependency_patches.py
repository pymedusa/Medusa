#!/usr/bin/env python3
"""Apply versioned patch-package patches to the active Python environment."""

import argparse
import hashlib
import importlib.metadata
import json
import sys
from pathlib import Path

from patch_package_py.core import apply_patch, find_site_packages


PATCHES = Path(__file__).resolve().parents[1] / 'medusa' / 'patches'


def digest(data):
    """Hash exact package contents, including newlines."""
    return hashlib.sha256(data).hexdigest() if data is not None else None


def apply(patch_dir=PATCHES, environment=None, check=False):
    """Preflight every patch, apply pending patches, and roll back failed writes."""
    environment = Path(environment or sys.prefix).resolve()
    site = find_site_packages(environment).resolve()
    installed = {
        dist.metadata['Name'].lower().replace('_', '-'): dist.version
        for dist in importlib.metadata.distributions(path=[str(site)])
    }
    manifest = json.loads((patch_dir / 'manifest.json').read_text())
    pending = []
    originals = {}
    for filename, files in manifest.items():
        name, expected_version = filename.removesuffix('.patch').rsplit('+', 1)
        actual_version = installed.get(name.lower().replace('_', '-'))
        if actual_version != expected_version:
            raise RuntimeError(f'{name}: expected {expected_version}, installed {actual_version}; regenerate its patch')
        states = set()
        for relative, hashes in files.items():
            target = (site / relative).resolve()
            if not target.is_relative_to(site):
                raise RuntimeError(f'Patch target escapes site-packages: {relative}')
            original = target.read_bytes() if target.exists() else None
            actual = digest(original)
            if actual == hashes['after']:
                states.add('after')
            elif actual == hashes['before']:
                states.add('before')
                originals[target] = original
            else:
                raise RuntimeError(f'{relative}: installed contents differ from the recorded upstream and patched versions')
        if len(states) > 1:
            raise RuntimeError(f'{filename}: partially patched package; reinstall it before retrying')
        if states == {'before'}:
            pending.append(filename)
    if check and pending:
        raise RuntimeError('Unapplied dependency patches: ' + ', '.join(pending))
    if not pending:
        print('All dependency patches are applied.')
        return

    try:
        for target, original in originals.items():
            if original is None:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'')
        for filename in pending:
            apply_patch(patch_dir / filename, environment)
            for relative, hashes in manifest[filename].items():
                if digest((site / relative).read_bytes()) != hashes['after']:
                    raise RuntimeError(f'{relative}: patched output did not match the reviewed result')
    except BaseException:
        for target, original in originals.items():
            if original is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(original)
        raise
    print(f'Applied {len(pending)} dependency patches.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify patches without changing installed files')
    parser.add_argument('--tests', action='store_true', help='Also apply test dependency patches')
    arguments = parser.parse_args()
    apply(check=arguments.check)
    if arguments.tests:
        apply(patch_dir=PATCHES / 'test', check=arguments.check)
