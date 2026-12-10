# coding=utf-8
"""Exercise dependency patching against real packages in an isolated directory."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / 'runscripts' / 'apply_dependency_patches.py'
spec = importlib.util.spec_from_file_location('dependency_patches', SCRIPT)
patcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)


@pytest.fixture
def patch_environment(tmp_path):
    """Build a minimal installed distribution for the real patch-package resolver."""
    environment = tmp_path / 'venv'
    library = 'Lib' if os.name == 'nt' else f'lib/python{sys.version_info.major}.{sys.version_info.minor}'
    site = environment / library / 'site-packages'
    package = site / 'example'
    package.mkdir(parents=True)
    original = b'value = 1\n'
    patched = b'value = 2\n'
    (package / '__init__.py').write_bytes(original)
    metadata = site / 'example-1.0.dist-info'
    metadata.mkdir()
    (metadata / 'METADATA').write_text('Name: example\nVersion: 1.0\n')
    (metadata / 'RECORD').write_text('example/__init__.py,,\n')
    patches = tmp_path / 'patches'
    patches.mkdir()
    (patches / 'example+1.0.patch').write_text(
        '--- a/example/__init__.py\n+++ b/example/__init__.py\n'
        '@@ -1 +1 @@\n-value = 1\n+value = 2\n'
        '--- /dev/null\n+++ b/example/added.py\n'
        '@@ -0,0 +1 @@\n+added = True\n'
    )
    manifest = {'example+1.0.patch': {
        'example/__init__.py': {'before': patcher.digest(original), 'after': patcher.digest(patched)},
        'example/added.py': {'before': None, 'after': patcher.digest(b'added = True\n')},
    }}
    (patches / 'manifest.json').write_text(json.dumps(manifest))
    return environment, site, patches


def test_apply_installed_dependency_and_repeat(patch_environment):
    """Apply modifications and added files, then verify repeated execution is a no-op."""
    environment, site, patches = patch_environment
    patcher.apply(patches, environment)
    target = site / 'example/__init__.py'
    assert target.read_bytes() == b'value = 2\n'
    assert (site / 'example/added.py').read_bytes() == b'added = True\n'
    modified = target.stat().st_mtime_ns
    patcher.apply(patches, environment)
    patcher.apply(patches, environment, check=True)
    assert target.stat().st_mtime_ns == modified


@pytest.mark.parametrize('failure', ['version', 'contents', 'partial', 'check'])
def test_preflight_does_not_write(patch_environment, failure):
    """Reject mismatches and unapplied check mode without creating added files."""
    environment, site, patches = patch_environment
    target = site / 'example/__init__.py'
    if failure == 'version':
        (site / 'example-1.0.dist-info/METADATA').write_text('Name: example\nVersion: 2.0\n')
    elif failure == 'contents':
        target.write_bytes(b'user modification\n')
    elif failure == 'partial':
        target.write_bytes(b'value = 2\n')
    original = target.read_bytes()
    with pytest.raises(RuntimeError):
        patcher.apply(patches, environment, check=failure == 'check')
    assert target.read_bytes() == original
    assert not (site / 'example/added.py').exists()


@pytest.mark.parametrize('raise_error', [True, False])
def test_failed_patch_rolls_back_and_can_retry(patch_environment, monkeypatch, raise_error):
    """Restore original content and remove new files after a partial write or silent failure."""
    environment, site, patches = patch_environment
    target = site / 'example/__init__.py'

    def failed_apply(*args):
        target.write_bytes(b'incomplete write\n')
        if raise_error:
            raise OSError('simulated write failure')

    with monkeypatch.context() as context:
        context.setattr(patcher, 'apply_patch', failed_apply)
        with pytest.raises((OSError, RuntimeError)):
            patcher.apply(patches, environment)
    assert target.read_bytes() == b'value = 1\n'
    assert not (site / 'example/added.py').exists()
    patcher.apply(patches, environment)
    assert target.read_bytes() == b'value = 2\n'


def test_boto_loads_python_plugin(tmp_path):
    """The installed boto patch loads a real Python plugin without removed imp APIs."""
    from boto.plugin import _import_module

    path = tmp_path / 'medusa_test_plugin.py'
    path.write_text('value = 42\n')
    module = _import_module(str(path))
    assert module.value == 42
