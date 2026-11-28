"""Keep the rendered settings catalog aligned with the native read API."""
import inspect
import json
from pathlib import Path

from medusa.server.api.v2.config import ConfigHandler, DataGenerator
import pytest

CATALOG = json.loads((Path(__file__).parents[2] / 'apps/web/src/features/settings/fields.json').read_text())


@pytest.mark.parametrize('field', CATALOG, ids=lambda field: field['path'])
def test_declared_setting_has_a_writable_backend_path(field):
    assert field['path'] in ConfigHandler.patches


@pytest.mark.parametrize('section', ['main', 'search', 'clients', 'anime', 'subtitles', 'postprocessing', 'notifiers', 'layout'])
def test_settings_read_shapes_match_the_declared_controls(section, monkeypatch):
    # The test process does not load config.ini. Seed local typed values by
    # replacing property descriptors, never calling setters that run schedulers.
    defaults = {'boolean': False, 'integer': 1, 'number': 1.0, 'list': [], 'string': ''}
    for spec in CATALOG:
        field = ConfigHandler.patches[spec['path']]
        value = {'fixture.logger': 20} if spec['path'] == 'logs.custom' else defaults[spec['type']]
        if isinstance(inspect.getattr_static(type(field.target), field.attr, None), property):
            monkeypatch.setattr(type(field.target), field.attr, value)
        else:
            monkeypatch.setattr(field.target, field.attr, value)
    # Static section generators expose only local configuration; no mutation, network,
    # scheduler, credential verification, or download operation is executed here.
    data = DataGenerator.get_data(section)
    namespace = 'postProcessing' if section == 'postprocessing' else section
    wrapped = data if section == 'main' else {namespace: data}
    types = {'boolean': bool, 'integer': int, 'number': (int, float), 'list': list, 'string': str}
    for field in CATALOG:
        path = field['path']
        if section == 'main':
            if path.split('.')[0] in {'search', 'clients', 'anime', 'subtitles', 'postProcessing', 'notifiers', 'layout', 'metadata'}:
                continue
        elif not path.startswith(namespace + '.'):
            continue
        value = wrapped
        for part in path.split('.'):
            assert isinstance(value, dict) and part in value, f'{path} is writable but absent from GET config/{section}'
            value = value[part]
        # The logging editor intentionally reads a mapping and writes identifier/level rows.
        expected = dict if path == 'logs.custom' else types[field['type']]
        assert isinstance(value, expected), f'{path}: {type(value).__name__}, expected {expected}'
