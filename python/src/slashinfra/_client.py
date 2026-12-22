"""The sync and async SlashInfra clients."""

from __future__ import annotations

from ._async._client import AsyncSlashinfra
from ._sync._client import Slashinfra

__all__ = ["AsyncSlashinfra", "Slashinfra"]
