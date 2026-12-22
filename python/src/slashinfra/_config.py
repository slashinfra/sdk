"""Configuration loading shared by the sync and async clients."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

from . import _core, _models
from ._core import Config, RequestSpec
from ._shared import DEFAULT_BASE_URL


def _resolve_config(
    api_key: str | None,
    project: str | None,
    base_url: str | None,
    timeout: float | None,
    max_retries: int | None,
) -> Config:
    key = api_key if api_key is not None else os.environ.get("SI_API_KEY")
    chosen_project = project if project is not None else os.environ.get("SI_PROJECT")
    chosen_url = (
        base_url
        if base_url is not None
        else os.environ.get("SI_BASE_URL") or os.environ.get("SI_API_URL") or _config_api_url()
    )
    seconds = 60.0 if timeout is None else float(timeout)
    retries = 2 if max_retries is None else int(max_retries)
    if seconds <= 0:
        raise ValueError("timeout must be greater than zero")  # noqa: TRY003 - public error copy
    if retries < 0:
        raise ValueError("max_retries must not be negative")  # noqa: TRY003 - public error copy
    return Config(key or None, chosen_project, (chosen_url or DEFAULT_BASE_URL).rstrip("/"), seconds, retries)


def _config_api_url() -> str | None:
    directory = os.environ.get("SI_CONFIG_DIR")
    if directory:
        path = Path(directory) / "config.json"
    else:
        home = os.environ.get("HOME")
        if not home:
            return None
        path = Path(home) / ".config" / "si" / "config.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):
        api_url = data.get("api_url")
        if isinstance(api_url, str) and api_url:
            return api_url
    return None


def _whoami_spec(config: Config) -> RequestSpec:
    return _core.api_spec(config, "GET", "/whoami")


def _parse_whoami(response: httpx.Response) -> _models.Whoami:
    return _core.api_model(response, _models.Whoami)
