"""Configuration schemas describe actual generated sections and partial patches."""
import ast
import inspect
import json
from types import SimpleNamespace

from medusa import app
from medusa.metadata.generic import GenericMetadata
from medusa.server.api.v2 import config as config_api
from medusa.server.api.v2.base import json_default_encoder
from medusa.server.api.v2.configuration_contracts import (
    CONTRACTS, PATCH_FIELDS, RESPONSE_FIELDS, SECTION_MODELS, ConfigurationPatch,
)
from pydantic import TypeAdapter
import pytest


@pytest.mark.parametrize('section', sorted(set(SECTION_MODELS) - {'system'}))
def test_actual_configuration_section_serializes_against_contract(section, monkeypatch):
    # No configuration files, providers, indexers or filesystem data are read.
    monkeypatch.setattr(app, 'AVAILABLE_THEMES', [])
    monkeypatch.setattr(app, 'metadata_provider_dict', {'generic': GenericMetadata()})
    monkeypatch.setattr(config_api.DataGenerator, '_generated_data_consts', {})
    payload = config_api.DataGenerator.get_data(section)
    SECTION_MODELS[section].model_validate_json(json.dumps(payload, default=json_default_encoder))


def test_system_information_contract_without_touching_disks_or_workers(monkeypatch):
    monkeypatch.setattr(config_api, 'generate_schedulers', lambda: [{'key': 'test', 'name': 'Uninitialized'}])
    monkeypatch.setattr(config_api, 'generate_show_queue', lambda: [])
    monkeypatch.setattr(config_api, 'generate_postprocessing_queue', lambda: [])
    monkeypatch.setattr(config_api, 'generate_location_disk_space', lambda: {
        'tvDownloadDir': {'type': 'TV Download Directory', 'location': '', 'freeSpace': False}, 'rootDir': [],
    })
    monkeypatch.setattr(config_api.db, 'DBConnection', lambda: SimpleNamespace(path='/fixture/database.db'))
    monkeypatch.setattr(config_api, 'FfMpeg', lambda: SimpleNamespace(get_ffprobe_version=lambda: 'fixture'))
    monkeypatch.setattr(config_api.helpers, 'memory_usage', lambda **kwargs: '100 MiB')
    monkeypatch.setattr(config_api.helpers, 'peak_memory_usage', lambda **kwargs: '120 MiB')
    for name in ['PROG_DIR', 'DATA_DIR', 'CONFIG_FILE', 'CACHE_DIR', 'LOG_DIR']:
        monkeypatch.setattr(app, name, '/fixture')
    monkeypatch.setattr(app, 'PID', 12)
    monkeypatch.setattr(app, 'MAJOR_DB_VERSION', 44)
    monkeypatch.setattr(app, 'MINOR_DB_VERSION', 24)
    monkeypatch.setattr(app, 'MY_ARGS', [])
    monkeypatch.setattr(app, 'GIT_REMOTE_BRANCHES', [])
    payload = config_api.DataGenerator.data_system()
    SECTION_MODELS['system'].model_validate_json(json.dumps(payload, default=json_default_encoder))


def test_every_config_section_and_writable_path_is_documented():
    assert set(SECTION_MODELS) == set(config_api.DataGenerator.sections())
    assert set(config_api.ConfigHandler.patches) <= set(PATCH_FIELDS)
    for name, fields in RESPONSE_FIELDS.items():
        # Guard named assignments against omission when a generator grows.
        function = ast.parse(inspect.getsource(config_api.DataGenerator).strip())
        method = next(node for node in function.body[0].body if isinstance(node, ast.FunctionDef) and node.name == 'data_' + name)
        for node in ast.walk(method):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                keys = []
                while isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    keys.insert(0, target.slice.value)
                    target = target.value
                if keys and isinstance(target, ast.Name) and target.id == 'section_data':
                    path = '.'.join(keys)
                    assert path in fields or any(field.startswith(path + '.') for field in fields), (name, path)


def test_partial_patch_has_named_settings_without_injecting_defaults():
    data = {'layout': {'fuzzyDating': True}, 'webInterface': {'port': 8081}, 'extension': {'key': 'value'}}
    value = ConfigurationPatch.model_validate(data)
    assert value.model_dump(exclude_unset=True) == data
    schema = ConfigurationPatch.model_json_schema()
    assert not schema.get('required')
    layout_ref = schema['properties']['layout']['$ref'].split('/')[-1]
    assert schema['$defs'][layout_ref]['properties']['fuzzyDating']['type'] == 'boolean'
    assert schema['additionalProperties'] is True


def test_route_variants_and_projection_are_explicit():
    assert set(CONTRACTS) == {('ConfigHandler', method, count) for method in ('GET', 'PATCH') for count in range(3)}
    assert 200 not in CONTRACTS[('ConfigHandler', 'PATCH', 0)]['responses']
    projected = CONTRACTS[('ConfigHandler', 'GET', 2)]['responses'][200]['model']
    for value in (True, 4, 'dark', ['a'], {'enabled': True}, None):
        assert TypeAdapter(projected).validate_python(value) == value


def test_patch_enum_and_metadata_provider_contracts():
    schema = ConfigurationPatch.model_json_schema()
    layout = schema['$defs'][schema['properties']['layout']['$ref'].split('/')[-1]]
    assert layout['properties']['home']['enum'] == ['poster', 'small', 'banner', 'simple', 'coverflow']
    provider = schema['$defs']['MetadataProviderPatch']
    assert provider['required'] == ['name']
    assert 'episodeThumbnails' in provider['properties']
    patch = {'metadata': {'metadataProviders': {'kodi': {'name': 'KODI', 'poster': True}}}}
    assert ConfigurationPatch.model_validate(patch).model_dump(exclude_unset=True) == patch
