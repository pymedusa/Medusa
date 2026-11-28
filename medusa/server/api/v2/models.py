"""Typed request bodies for API operations with stable payload shapes."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RequestModel(BaseModel):
    """Preserve extension fields used by providers and existing clients."""

    model_config = ConfigDict(extra='allow')


class AuthenticationRequest(RequestModel):
    username: str | None = None
    password: str | None = None
    exp: int = Field(default=86400, gt=0)


class SeriesCreateRequest(RequestModel):
    id: dict[str, int] | None = None
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator('id')
    @classmethod
    def reject_null_id(cls, value):
        if value is None:
            raise ValueError('Series id must be an object')
        return value


class SeriesOperationRequest(RequestModel):
    type: str | None = None
    season: int | None = None


class ChangeIndexerRequest(RequestModel):
    oldSlug: str
    newSlug: str


BODY_MODELS = {
    ('AuthHandler', 'post'): AuthenticationRequest,
    ('SeriesHandler', 'post'): SeriesCreateRequest,
    ('SeriesOperationHandler', 'post'): SeriesOperationRequest,
    ('SeriesChangeIndexer', 'post'): ChangeIndexerRequest,
}


class MassEditRequest(RequestModel):
    shows: list[str] = Field(default_factory=list)
    options: dict[str, Any]


class MassUpdateRequest(RequestModel):
    update: list[str] = Field(default_factory=list)
    rescan: list[str] = Field(default_factory=list)
    rename: list[str] = Field(default_factory=list)
    subtitle: list[str] = Field(default_factory=list)
    delete: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)
    image: list[str] = Field(default_factory=list)


class SystemOperationRequest(RequestModel):
    type: str
    pid: int | None = None
    branch: str | None = None
    backupDir: str | None = None
    backupFile: str | None = None

    @model_validator(mode='after')
    def validate_operation_arguments(self):
        required = {
            'RESTART': 'pid', 'SHUTDOWN': 'pid', 'CHECKOUT_BRANCH': 'branch',
            'BACKUPTOZIP': 'backupDir', 'RESTOREFROMZIP': 'backupFile',
        }.get(self.type)
        if required and not getattr(self, required):
            raise ValueError('{} is required for {}'.format(required, self.type))
        return self


class ConfigPatchRequest(RequestModel):
    webInterface: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class LogRequest(RequestModel):
    message: str
    level: str = 'INFO'
    thread: str = ''
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)


class AliasSourceOperationRequest(RequestModel):
    type: str


BODY_MODELS.update({
    ('SeriesMassEdit', 'post'): MassEditRequest,
    ('SeriesMassOperation', 'post'): MassUpdateRequest,
    ('SystemHandler', 'post'): SystemOperationRequest,
    ('ConfigHandler', 'patch'): ConfigPatchRequest,
    ('LogHandler', 'post'): LogRequest,
    ('AliasSourceOperationHandler', 'post'): AliasSourceOperationRequest,
})

# These operations have useful behavior without a JSON body. All DELETE
# operations use route/query parameters rather than reading a request body.
BODY_OPTIONAL = {
    ('AuthHandler', 'post'),
    ('SearchHandler', 'put'),
    ('InternalHandler', 'post'),
    ('NotificationsHandler', 'post'),
    ('RecommendedHandler', 'post'),
}
