"""OpenAPI-only contracts; runtime parsers and response bytes remain unchanged."""
from copy import deepcopy
from functools import lru_cache
from typing import Any

from pydantic import TypeAdapter

from medusa.server.api.v2.control_contracts import ApiErrorResponse, CONTRACTS as CONTROL_CONTRACTS


@lru_cache(maxsize=1)
def api_contracts():
    """Load documentation without reading configuration values or starting services."""
    from medusa.server.api.v2.configuration_contracts import CONTRACTS as configuration
    from medusa.server.api.v2.library_contracts import CONTRACTS as library
    from medusa.server.api.v2.operations_contracts import CONTRACTS as operations

    result = {}
    for group in (CONTROL_CONTRACTS, configuration, library, operations):
        overlap = result.keys() & group.keys()
        if overlap:
            raise ValueError(f'Duplicate API contracts: {overlap}')
        result.update(group)
    return result


def inline_body_schema(model):
    """Inline body definitions so docs-only models need no hidden response components.

    Recursive arbitrary JSON values resolve to an unconstrained JSON schema at
    the recursion edge. Concrete nonrecursive request fields retain their types.
    """
    schema = TypeAdapter(model).json_schema()
    definitions = schema.pop('$defs', {})

    def expand(value: Any, visiting: frozenset[str] = frozenset()) -> Any:
        if isinstance(value, list):
            return [expand(item, visiting) for item in value]
        if not isinstance(value, dict):
            return value
        reference = value.get('$ref', '')
        if reference.startswith('#/$defs/'):
            name = reference.rsplit('/', 1)[1]
            if name in visiting:
                return {'description': 'Arbitrary JSON value.'}
            resolved = expand(definitions[name], visiting | {name})
            return {**resolved, **{key: expand(item, visiting) for key, item in value.items() if key != '$ref'}}
        return {key: expand(item, visiting) for key, item in value.items()}

    return expand(schema)


def route_contract(controller, method, count):
    """Return independent route kwargs, without changing endpoint validation."""
    contract = deepcopy(api_contracts().get((controller.__name__, method, count), {}))
    if not contract:
        return {}
    body_model = contract.pop('body_model', None)
    optional_body = contract.pop('body_optional', False)
    if body_model is not None:
        extra = contract.setdefault('openapi_extra', {})
        extra['requestBody'] = {
            'required': not optional_body,
            'content': {'application/json': {'schema': inline_body_schema(body_model)}},
        }
    responses = contract.setdefault('responses', {})
    for status, response in responses.items():
        if str(status) in {'400', '401', '403', '404', '405', '409', '500'}:
            if 'model' not in response and 'content' not in response:
                response['model'] = ApiErrorResponse
    if controller.name != 'authenticate':
        responses.setdefault(401, {'model': ApiErrorResponse, 'description': 'Missing, invalid or expired API credentials.'})
        contract.setdefault('openapi_extra', {}).setdefault('parameters', []).append({
            'name': 'X-Auth', 'in': 'header', 'required': False, 'schema': {'type': 'string'},
            'description': 'Legacy bearer token header; Authorization: Bearer is also supported.',
        })
    # Avoid FastAPI adding a fictitious 200 to empty-201, 204, 207, or rejection-only routes.
    statuses = [int(status) for status in responses if str(status).isdigit()]
    successes = [status for status in statuses if 200 <= status < 300]
    if statuses:
        contract.setdefault('status_code', min(successes or statuses))
    return contract


def configure_api_schema(application):
    """Replace documented request bodies after FastAPI's additive schema merge.

    FastAPI deep-merges openapi_extra into inferred schemas. For docs-only body
    contracts that can leave an old generic $ref alongside the precise schema.
    Replace that one document node; retain FastAPI's route/security/components
    generation and its normal cached OpenAPI document.
    """
    original_openapi = application.openapi

    def openapi():
        document = original_openapi()
        for route in application.routes:
            extra = getattr(route, 'openapi_extra', None) or {}
            if not getattr(route, 'include_in_schema', False) or 'requestBody' not in extra:
                continue
            path = document.get('paths', {}).get(route.path_format, {})
            for method in route.methods:
                operation = path.get(method.lower())
                if operation is not None:
                    operation['requestBody'] = deepcopy(extra['requestBody'])
        return document

    application.openapi = openapi
