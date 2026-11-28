"""Typed request bodies for API operations with stable payload shapes."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
