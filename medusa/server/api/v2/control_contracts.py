"""Authentication, system operations and legacy quality-preview wire contracts."""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from medusa.server.api.v2.models import AuthenticationRequest, RequestModel


class ApiErrorResponse(BaseModel):
    """Controller and HTTPException errors use the same envelope."""

    error: Any


class AuthenticationResponse(BaseModel):
    token: str = Field(description='Short-lived bearer token for API requests.')


class SystemOperationBody(RequestModel):
    type: Literal['RESTART', 'SHUTDOWN', 'CHECKOUT_BRANCH', 'NEED_UPDATE', 'UPDATE',
                  'BACKUP', 'CHECKFORUPDATE', 'FORCEADH', 'BACKUPTOZIP', 'RESTOREFROMZIP']
    pid: int | None = Field(default=None, description='Required for RESTART and SHUTDOWN.')
    branch: str | None = Field(default=None, description='Required for CHECKOUT_BRANCH.')
    backupDir: str | None = Field(default=None, description='Required for BACKUPTOZIP.')
    backupFile: str | None = Field(default=None, description='Required for RESTOREFROMZIP.')


class BackupOperationResponse(BaseModel):
    result: str = Field(description='Backup/restore result message, possibly containing HTML line breaks.')


class BackloggedQualityPreview(BaseModel):
    model_config = ConfigDict(extra='allow')
    new: int = Field(description='New backlog count; -1 if no qualities were supplied.')
    existing: int = Field(description='Existing backlog count; -1 if no qualities were supplied.')


ERROR_400 = {'model': ApiErrorResponse, 'description': 'Invalid operation, arguments, or unsuccessful operation.'}

CONTRACTS = {
    ('AuthHandler', 'POST', 0): {
        'operation_id': 'authenticate',
        'body_model': AuthenticationRequest,
        'body_optional': True,
        'responses': {200: {'model': AuthenticationResponse, 'description': 'Authenticated API session.'},
                      401: {'model': ApiErrorResponse, 'description': 'Invalid or absent credentials.'}},
    },
    ('SystemHandler', 'POST', 0): {
        'operation_id': 'rejectSystemOperationWithoutIdentifier',
        'body_model': SystemOperationBody,
        'responses': {400: ERROR_400},
    },
    ('SystemHandler', 'POST', 1): {
        'operation_id': 'runSystemOperation',
        'body_model': SystemOperationBody,
        'description': 'Use identifier=operation. Backup/restore-to-zip returns a result message; '
                       'other successful actions return an empty 201 response. '
                       'Invalid operation arguments are rejected before execution.',
        'responses': {200: {'model': BackupOperationResponse, 'description': 'Backup/restore result.'},
                      201: {'description': 'Operation completed or scheduled; no response body.'},
                      400: ERROR_400},
    },
    ('SeriesLegacyHandler', 'GET', 0): {
        'operation_id': 'rejectLegacySeriesRequestWithoutIdentifier',
        'responses': {400: ERROR_400, 404: {'model': ApiErrorResponse, 'description': 'Series not found.'}},
    },
    ('SeriesLegacyHandler', 'GET', 1): {
        'operation_id': 'previewSeriesBacklog',
        'description': 'Use identifier=backlogged to preview backlog counts for proposed qualities.',
        'responses': {200: {'model': BackloggedQualityPreview}, 400: ERROR_400,
                      404: {'model': ApiErrorResponse, 'description': 'Series not found.'}},
        'openapi_extra': {'parameters': [
            {'name': name, 'in': 'query', 'required': False, 'schema': {'type': 'string'},
             'description': 'Comma-separated integer quality codes.'}
            for name in ('allowed', 'preferred')
        ]},
    },
}
