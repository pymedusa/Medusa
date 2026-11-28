"""Metadata for explicit FastAPI browser action route groups."""
from dataclasses import dataclass


@dataclass
class ControllerGroup:
    prefix: str
    controller: type
    name: str


class route:
    """Declare the URL prefix for a group of browser actions."""

    _routes = []

    def __init__(self, prefix, name=None):
        self.prefix = prefix
        self.name = name

    def __call__(self, controller):
        self._routes.append(ControllerGroup(self.prefix, controller, self.name or controller.__name__))
        return controller

    @classmethod
    def get_routes(cls):
        return cls._routes
