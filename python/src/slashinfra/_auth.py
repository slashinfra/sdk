"""OAuth credential types shared by the sync and async implementations."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Token:
    access_token: str
    expires_at: float
    expires_at_ms: int
