"""Native FastAPI routes for Medusa's resource controllers."""
import inspect
from typing import Any

from fastapi import APIRouter, Body, Depends, Path, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from medusa.server.api.v2.base import require_api_auth
from medusa.server.api.v2.contracts import route_contract
from medusa.server.api.v2.models import BODY_MODELS, BODY_OPTIONAL


def _endpoint(controller, method, parameters, response_model=None):
    """Expose each operation as a synchronous endpoint (FastAPI runs its pool)."""
    def endpoint(request: Request, response: Response, **values):
        body = values.pop('body', None)
        if isinstance(body, BaseModel):
            body = body.model_dump(exclude_unset=True)
        if body is None and controller.__name__ == 'InternalHandler':
            body = {}
        operation = controller(request, response, body)
        arguments = {name: None for name, _ in parameters}
        arguments.update(values)
        result = getattr(operation, method.lower())(**arguments)
        if isinstance(result, Response) or response_model is not None:
            return result
        return operation._ok(data=result)

    endpoint.__name__ = '{}_{}'.format(controller.name.replace('-', '_'), method.lower())
    endpoint.__doc__ = inspect.getdoc(getattr(controller, method.lower()))
    return endpoint


def build_api_router(controllers, prefix='/api/v2', router=None):
    """Register native routes, optionally directly on their owning application."""
    path_prefix = prefix if router is not None else ''
    if router is None:
        router = APIRouter(prefix=prefix)
    for controller in controllers:
        parent = controller.parent_handler
        base = ''
        required = []
        if parent:
            key, pattern = parent.identifier
            base = '/{}/{{{}}}'.format(parent.name, key)
            required.append((key, pattern))
        base += '/' + controller.name
        optional = [item for item in (controller.identifier, controller.path_param) if item]
        all_params = required + optional
        for count in range(len(optional) + 1):
            path_params = required + optional[:count]
            path = base + ''.join('/{{{}}}'.format(name) for name, _ in optional[:count])
            for method in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE'):
                if not hasattr(controller, method.lower()):
                    continue
                response_model = getattr(controller, 'response_models', {}).get((method, count))
                response_class = JSONResponse if response_model else Response
                endpoint = _endpoint(controller, method, all_params, response_model)
                parameters = [
                    inspect.Parameter('request', inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Request),
                    inspect.Parameter('response', inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Response),
                ]
                for name, pattern in path_params:
                    parameters.append(inspect.Parameter(
                        name, inspect.Parameter.KEYWORD_ONLY, annotation=str,
                        default=Path(pattern='^(?:{})$'.format(pattern)),
                    ))
                if method in ('POST', 'PUT', 'PATCH'):
                    operation_key = (controller.__name__, method.lower())
                    body_type = BODY_MODELS.get(operation_key, dict[str, Any])
                    optional_body = operation_key in BODY_OPTIONAL
                    if optional_body:
                        body_type = body_type | None
                    parameters.append(inspect.Parameter(
                        'body', inspect.Parameter.KEYWORD_ONLY, annotation=body_type,
                        default=Body(default=None) if optional_body else Body(),
                    ))
                endpoint.__signature__ = inspect.Signature(parameters)
                dependencies = [] if controller.name == 'authenticate' else [Depends(require_api_auth)]
                route_name = '{}_{}_{}'.format(controller.__name__, method.lower(), count)
                contract = route_contract(controller, method, count)
                route_name = contract.pop('operation_id', route_name)
                router.add_api_route(path_prefix + path, endpoint, methods=[method], dependencies=dependencies,
                                     tags=[parent.name if parent else controller.name],
                                     operation_id=route_name, response_class=response_class,
                                     response_model=response_model, **contract)
                # Preserve URLs with trailing slashes without redirecting POST bodies.
                router.add_api_route(path_prefix + path + '/', endpoint, methods=[method], dependencies=dependencies,
                                     include_in_schema=False, response_class=response_class,
                                     response_model=response_model)
    return router
