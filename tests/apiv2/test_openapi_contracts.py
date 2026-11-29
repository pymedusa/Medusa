"""Complete API documentation is generated without invoking live controllers."""
import ast
import inspect
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, JsonValue

from medusa import app as settings
from medusa.server.api.v2.contracts import api_contracts, configure_api_schema, inline_body_schema
from medusa.server.api.v2.router import build_api_router
from medusa.server.core import configure_api_errors, get_api_controllers


HTTP_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')


def test_every_registered_api_variant_has_a_unique_contract():
    expected = set()
    for controller in get_api_controllers():
        count = sum(item is not None for item in (controller.identifier, controller.path_param))
        for method in HTTP_METHODS:
            if hasattr(controller, method.lower()):
                expected.update((controller.__name__, method, number) for number in range(count + 1))
    contracts = api_contracts()
    assert set(contracts) == expected
    names = [contract['operation_id'] for contract in contracts.values()]
    assert len(names) == len(set(names))
    assert contracts['StatsHandler', 'GET', 0]['operation_id'] == 'StatsHandler_get_0'


def test_literal_query_parameters_are_documented():
    """New handler query inputs cannot silently disappear from code generation."""
    for controller in get_api_controllers():
        tree = ast.parse(inspect.getsource(inspect.getmodule(controller)))
        declared = set()
        for key, contract in api_contracts().items():
            if key[0] == controller.__name__:
                declared.update(parameter['name'] for parameter in contract.get('openapi_extra', {}).get('parameters', [])
                                if parameter['in'] == 'query')
        used = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ('get', 'getlist') and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
                    and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == 'query_params'):
                used.add(node.args[0].value)
        assert used <= declared, f'{controller.__name__}: undocumented query parameters {used - declared}'


def test_full_schema_references_bodies_statuses_and_prefixes(monkeypatch):
    monkeypatch.setattr(settings, 'WEB_PASSWORD', 'must-not-appear-in-openapi')
    application = FastAPI()
    configure_api_errors(application)
    configure_api_schema(application)
    build_api_router(get_api_controllers(), prefix='/medusa/api/v2', router=application)
    schema = application.openapi()
    assert 'must-not-appear-in-openapi' not in json.dumps(schema)
    operations = [operation for path in schema['paths'].values() for operation in path.values()]
    assert len(operations) == len(api_contracts())
    assert all(not path.endswith('/') for path in schema['paths'])
    assert all('422' in operation['responses'] for operation in operations if 'requestBody' in operation)
    for operation in operations:
        for response in operation['responses'].values():
            assert response.get('description')
        if any(contract.get('body_model') is not None and contract['operation_id'] == operation['operationId']
               for contract in api_contracts().values()):
            # Generic runtime-body $refs must not shadow the documented fields.
            body = operation['requestBody']['content']['application/json']['schema']
            assert '$ref' not in body
    assert '200' not in schema['paths']['/medusa/api/v2/system']['post']['responses']
    assert '201' in schema['paths']['/medusa/api/v2/system/{identifier}']['post']['responses']

    def check_refs(value):
        if isinstance(value, dict):
            if '$ref' in value:
                reference = value['$ref']
                assert reference.startswith('#/'), reference
                resolved = schema
                for segment in reference[2:].split('/'):
                    resolved = resolved[segment.replace('~1', '/').replace('~0', '~')]
            for item in value.values():
                check_refs(item)
        elif isinstance(value, list):
            for item in value:
                check_refs(item)
    check_refs(schema)
    assert application.openapi() is schema


def test_recursive_json_body_schema_is_finite_and_keeps_named_fields():
    class Body(BaseModel):
        name: str
        settings: dict[str, JsonValue]
    schema = inline_body_schema(Body)
    assert schema['properties']['name']['type'] == 'string'
    assert '$defs' not in json.dumps(schema)
    assert '$ref' not in json.dumps(schema)


def test_documented_system_contract_keeps_invalid_operation_behavior(app, auth_headers):
    with TestClient(app) as client:
        response = client.post('/system', json={'type': 'BACKUP'}, **auth_headers)
        assert response.status_code == 400
        assert response.json() == {'error': 'Invalid operation'}


def test_export_from_unrelated_directory_is_deterministic_and_needs_no_database(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / 'scripts' / 'export_openapi.py'
    command = [sys.executable, str(script), '--web-root', '/medusa']
    first = subprocess.run(command, cwd=tmp_path, check=True, capture_output=True, text=True, timeout=30)
    second = subprocess.run(command, cwd=tmp_path, check=True, capture_output=True, text=True, timeout=30)
    assert first.stdout == second.stdout
    assert not list(tmp_path.iterdir())
    schema = json.loads(first.stdout)
    assert '/medusa/api/v2/series' in schema['paths']
    assert len(schema['paths']) > 1
