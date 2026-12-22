"""The guest-program runner and response parsers shared by the sync and async SVMs."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Literal, TypeVar, cast

from pydantic import BaseModel, Field, ValidationError, create_model

from ._agents import AgentSessionInfo
from ._errors import NotFoundError, SlashinfraError
from ._shared import JOB_LOG_DIR, PROGRAMS, RESPONSES
from ._svm_types import (
    CursorPosition,
    ExecResult,
    Service,
    TerminalInfo,
)

SVC = cast(str, PROGRAMS["svc"]["path"])
TERMINAL = cast(str, PROGRAMS["terminal"]["path"])
DESKTOP = cast(str, PROGRAMS["desktop"]["path"])
BROWSER = cast(str, PROGRAMS["browser"]["path"])
AGENT = cast(str, PROGRAMS["agent"]["path"])
JOB = cast(str, PROGRAMS["job"]["path"])

T = TypeVar("T")


def _field_type(spec: dict[str, Any]) -> Any:  # noqa: ANN401 - pydantic field type
    if isinstance(spec.get("enum"), list):
        return Literal.__getitem__(tuple(spec["enum"]))
    kinds: dict[str, object] = {
        "string": str,
        "integer": int,
        "number": float,
        "boolean": bool,
        "string_list": list[str],
        "string_map": dict[str, str],
    }
    kind = spec.get("type")
    annotation: Any = kinds.get(kind, object) if isinstance(kind, str) else object
    if spec.get("nullable") is True:
        return annotation | None
    return annotation


def _model(name: str, fields: dict[str, dict[str, Any]]) -> type[BaseModel]:
    definitions: dict[str, Any] = {}
    for field, spec in fields.items():
        constraints = {}
        if "min_length" in spec:
            constraints["min_length"] = spec["min_length"]
        definitions[field] = (_field_type(spec), Field(**constraints) if constraints else ...)
    return create_model(name, **definitions)


_MODELS: dict[str, type[BaseModel]] = {name: _model(name, fields) for name, fields in RESPONSES.items()}


def _record(text: str, schema: str, *, not_json: str, invalid: str) -> dict[str, Any]:
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise SlashinfraError(0, "invalid_response", not_json) from error
    try:
        return _MODELS[schema].model_validate(raw).model_dump()
    except ValidationError as error:
        raise SlashinfraError(0, "invalid_response", invalid) from error


def _records(text: str, schema: str, *, not_json: str, not_list: str, invalid: str) -> list[dict[str, Any]]:
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise SlashinfraError(0, "invalid_response", not_json) from error
    if not isinstance(raw, list):
        raise SlashinfraError(0, "invalid_response", not_list)
    model = _MODELS[schema]
    try:
        return [model.model_validate(item).model_dump() for item in raw]
    except ValidationError as error:
        raise SlashinfraError(0, "invalid_response", invalid) from error


def _make(kind: Callable[..., T], record: dict[str, Any]) -> T:
    return kind(**record)


def require_ok(result: ExecResult, program: str) -> ExecResult:
    if result.exit_code == 0:
        return result
    config = PROGRAMS[program]
    label = cast(str, config["label"])
    message = result.stderr.strip() or result.stdout.strip() or f"{label} exited with {result.exit_code}."
    not_found = config.get("not_found_exit")
    if isinstance(not_found, int) and result.exit_code == not_found:
        raise NotFoundError(404, "not_found", message)
    failure = config["failure"]
    raise SlashinfraError(cast(int, failure["status"]), cast(str, failure["code"]), message)


def parse_service(text: str) -> Service:
    record = _record(
        text,
        "Service",
        not_json="svc get did not return JSON.",
        invalid="svc get returned an invalid service.",
    )
    return _make(Service, record)


def parse_services(text: str) -> list[Service]:
    records = _records(
        text,
        "Service",
        not_json="svc ls did not return JSON.",
        not_list="svc ls did not return a list.",
        invalid="svc returned an invalid service.",
    )
    return [_make(Service, record) for record in records]


def parse_terminal_created(text: str) -> str:
    record = _record(
        text,
        "TerminalCreated",
        not_json="terminal new did not return JSON.",
        invalid="terminal new returned no name.",
    )
    return cast(str, record["name"])


def parse_terminal_info(text: str) -> TerminalInfo:
    record = _record(
        text,
        "Terminal",
        not_json="terminal get did not return JSON.",
        invalid="terminal returned an invalid terminal.",
    )
    return _make(TerminalInfo, record)


def parse_terminal_infos(text: str) -> list[TerminalInfo]:
    records = _records(
        text,
        "Terminal",
        not_json="terminal ls did not return JSON.",
        not_list="terminal ls did not return a list.",
        invalid="terminal returned an invalid terminal.",
    )
    return [_make(TerminalInfo, record) for record in records]


def parse_cursor(text: str) -> CursorPosition:
    record = _record(
        text,
        "Cursor",
        not_json="desktop cursor did not return JSON.",
        invalid="desktop cursor returned an invalid position.",
    )
    return _make(CursorPosition, record)


def parse_agent_sessions(text: str) -> list[AgentSessionInfo]:
    records = _records(
        text,
        "AgentSession",
        not_json="agent sessions did not return JSON.",
        not_list="agent sessions returned an invalid list.",
        invalid="agent sessions returned an invalid session.",
    )
    return [_make(AgentSessionInfo, record) for record in records]


__all__ = [
    "AGENT",
    "BROWSER",
    "DESKTOP",
    "JOB",
    "JOB_LOG_DIR",
    "SVC",
    "TERMINAL",
    "parse_agent_sessions",
    "parse_cursor",
    "parse_service",
    "parse_services",
    "parse_terminal_created",
    "parse_terminal_info",
    "parse_terminal_infos",
    "require_ok",
]
