"""A client view fixed to one project."""

from __future__ import annotations

from slashinfra._async._project import AsyncProjectClient
from slashinfra._sync._project import ProjectClient

__all__ = ["AsyncProjectClient", "ProjectClient"]
