"""Pure request, response, stream and retry helpers shared by the sync and async clients."""

from __future__ import annotations

import base64
import binascii
import json
import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from importlib.metadata import version
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import quote, urlencode, urljoin, urlsplit

if TYPE_CHECKING:
    import httpx

from pydantic import BaseModel, ValidationError

from ._errors import SlashinfraError, make_error, network_error
from ._shared import API_VERSION, JOB_LOG_DIR, STATUS_CODES

VERSION = version("slashinfra")

_UNAUTHORIZED = 401
_TOO_MANY_REQUESTS = 429
_SERVICE_UNAVAILABLE = 503
_RETRY_STATUSES = frozenset({_TOO_MANY_REQUESTS, _SERVICE_UNAVAILABLE})
_RETRY_METHODS = frozenset({"GET", "PUT", "DELETE"})
_MAX_RETRY_AFTER = 30.0
_MAX_STATUS_RETRIES = 4
_MIN_EXEC_TIMEOUT = 1
_MAX_EXEC_TIMEOUT = 30
_JOB_LIST_COLUMNS = 8
_MAX_BODY_CHARS = 200
_REDIRECT_MIN = 300
_REDIRECT_MAX = 400

ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(frozen=True)
class Config:
    api_key: str | None
    project: str | None
    base_url: str
    timeout: float
    max_retries: int
    fixed_project: bool = False


@dataclass(frozen=True)
class RequestSpec:
    method: str
    url: str
    headers: dict[str, str]
    content: bytes | None
    refresh_auth: Any = field(default=None, compare=False, repr=False)


def is_invalid_token_response(response: httpx.Response) -> bool:
    return (
        response.status_code == _UNAUTHORIZED
        and "invalid_token" in (response.headers.get("www-authenticate") or "").lower()
    )


@dataclass(frozen=True)
class ExecRequest:
    path: str
    query: list[tuple[str, str]]
    content: bytes | None


@dataclass(frozen=True)
class SseEvent:
    event: str
    data: str


@dataclass(frozen=True)
class JobInfo:
    """One row of the guest job list.

    Attributes:
        id: The job number.
        state: `running`, `exited`, `killed` or `oom`.
        code: The exit code, or None while the job runs.
        pid: The leader process id, or None unless the job runs.
        cpu_s: Seconds of CPU time, or None when the VM that ran it is gone.
        mem_mib: Peak memory in MiB, or None when the VM that ran it is gone.
        started: The start time as an ISO 8601 UTC timestamp.
        command: The command, shortened to its first line for a script.

    Example:
        >>> job = vm.jobs.list()[0]
        >>> job.id, job.state
        (3, 'exited')
    """

    id: int
    state: str
    code: int | None
    pid: int | None
    cpu_s: float | None
    mem_mib: float | None
    started: str
    command: str


@dataclass(frozen=True)
class JobResult:
    """The outcome of waiting for a job.

    Attributes:
        exit_code: The job's exit code, or None when the wait deadline passed while it ran.
        state: `exited`, `killed`, `oom` when the kernel killed it for memory, or `running` at a deadline.

    Example:
        >>> result = vm.jobs.get(3).wait(timeout=60)
        >>> result.exit_code, result.state
        (0, 'exited')
    """

    exit_code: int | None
    state: str


def user_agent() -> str:
    return f"slashinfra-python/{VERSION}"


def query_pairs(values: Mapping[str, object] | Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    items = values.items() if isinstance(values, Mapping) else values
    pairs: list[tuple[str, str]] = []
    for key, value in items:
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            pairs.extend((key, _query_value(item)) for item in value if item is not None)
        else:
            pairs.append((key, _query_value(value)))
    return pairs


def _query_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def build_url(base_url: str, path: str, query: Sequence[tuple[str, str]] = ()) -> str:
    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    if query:
        url = f"{url}?{urlencode(list(query))}"
    return url


def format_path(path: str, params: Mapping[str, object] | None) -> str:
    if not params:
        return path
    formatted = path
    for key, value in params.items():
        formatted = formatted.replace("{" + key + "}", quote(str(value), safe=""))
    if "{" in formatted:
        raise ValueError(  # noqa: TRY003 - public error copy
            f"missing path parameter for {formatted}"
        )
    return formatted


def project_query(config: Config, project: str | None) -> list[tuple[str, str]]:
    value = config.project if config.fixed_project or project is None else project
    return [("project", value)] if value else []


def with_project(payload: dict[str, object], config: Config) -> dict[str, object]:
    if config.fixed_project:
        if config.project:
            payload["project"] = config.project
        return payload
    if payload.get("project") is None and config.project:
        payload["project"] = config.project
    return payload


def json_bytes(body: object | None) -> bytes | None:
    if body is None:
        return None
    data = body.model_dump(mode="json", exclude_unset=True, by_alias=True) if isinstance(body, BaseModel) else body
    return json.dumps(data, separators=(",", ":")).encode()


def api_headers() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "si-api-version": API_VERSION,
        "User-Agent": user_agent(),
    }


def svm_headers(accept: str | None = None) -> dict[str, str]:
    headers = {
        "si-api-version": API_VERSION,
        "User-Agent": user_agent(),
    }
    if accept is not None:
        headers["Accept"] = accept
    return headers


def grant_headers(token: str, accept: str | None = None) -> dict[str, str]:
    headers = {
        "X-Si-Authorization": f"Bearer {token}",
        "si-api-version": API_VERSION,
        "User-Agent": user_agent(),
    }
    if accept is not None:
        headers["Accept"] = accept
    return headers


def api_spec(
    config: Config,
    method: str,
    path: str,
    *,
    query: Sequence[tuple[str, str]] = (),
    body: object | None = None,
) -> RequestSpec:
    headers = api_headers()
    content = json_bytes(body)
    if content is not None:
        headers["Content-Type"] = "application/json"
    return RequestSpec(method, build_url(config.base_url, path, query), headers, content)


def svm_spec(  # noqa: PLR0913 - one argument per request field
    origin: str,
    method: str,
    path: str,
    *,
    query: Sequence[tuple[str, str]] = (),
    content: bytes | None = None,
    accept: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> RequestSpec:
    return _svm_spec(
        origin,
        method,
        path,
        svm_headers(accept),
        query=query,
        content=content,
        headers=headers,
    )


def grant_spec(  # noqa: PLR0913 - one argument per request field
    token: str,
    origin: str,
    method: str,
    path: str,
    *,
    query: Sequence[tuple[str, str]] = (),
    content: bytes | None = None,
    accept: str | None = None,
    headers: Mapping[str, str] | None = None,
) -> RequestSpec:
    return _svm_spec(
        origin,
        method,
        path,
        grant_headers(token, accept),
        query=query,
        content=content,
        headers=headers,
    )


def _svm_spec(  # noqa: PLR0913 - one argument per request field
    origin: str,
    method: str,
    path: str,
    auth: dict[str, str],
    *,
    query: Sequence[tuple[str, str]],
    content: bytes | None,
    headers: Mapping[str, str] | None,
) -> RequestSpec:
    merged = dict(auth)
    if content is not None:
        merged["Content-Type"] = "application/octet-stream"
    if headers is not None:
        merged.update(headers)
    return RequestSpec(method, build_url(origin, quote(path, safe="/"), query), merged, content)


def decode_json(body: bytes) -> object:
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise SlashinfraError(0, "invalid_response", "The API returned a body that is not JSON.") from error


def response_json(response: httpx.Response) -> object:
    checked = api_checked(response)
    try:
        return json.loads(checked.content)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        content_type = checked.headers.get("content-type") or "no content type"
        summary = f"The API answered HTTP {checked.status_code} with a body that is not JSON ({content_type})."
        raise SlashinfraError(0, "invalid_response", summary) from error


def validate_model(model: type[ModelT], data: object) -> ModelT:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "the top level"
        raise SlashinfraError(
            0,
            "invalid_response",
            f"The API's answer did not match the SDK's model at {location}.",
        ) from error


def is_redirect_status(status: int) -> bool:
    return _REDIRECT_MIN <= status < _REDIRECT_MAX


def redirect_error(status: int, location: str | None, request_url: str) -> SlashinfraError:
    target = _redirect_target(location, request_url)
    summary = (
        f"The API answered with a redirect (HTTP {status}) to no valid address."
        if target is None
        else f"The API answered with a redirect to {target}."
    )
    return SlashinfraError(status, "unexpected_redirect", summary)


def _redirect_target(location: str | None, request_url: str) -> str | None:
    if not location:
        return None
    try:
        parts = urlsplit(urljoin(request_url, location))
    except ValueError:
        return None
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def clip_body(text: str) -> str:
    return text[:_MAX_BODY_CHARS]


def api_error(status: int, body: bytes, headers: Mapping[str, str] | None = None) -> SlashinfraError:
    message = body.decode("utf-8", errors="replace").strip() or f"HTTP {status}"
    data = _error_data(body)
    return make_error(
        status,
        _body_text(data, "code") or STATUS_CODES.get(status) or "http_error",
        clip_body(_body_text(data, "error") or message),
        fix=_body_text(data, "fix"),
        prevent=_body_text(data, "prevent"),
        docs=_body_text(data, "docs"),
        field=_body_text(data, "field"),
        request_id=_body_text(data, "ref"),
        retry_after=_retry_after(headers),
    )


def svm_error(status: int, headers: Mapping[str, str], body: bytes) -> SlashinfraError:
    text = body.decode("utf-8", errors="replace").strip()
    code = headers.get("x-si-error")
    data = _error_data(body)
    message = _body_text(data, "error") or text
    code = _body_text(data, "code") or code
    if data is None and message:
        message, suffix_code = _split_code_suffix(message)
        if suffix_code and not code:
            code = suffix_code
    if not message:
        message = f"HTTP {status}"
    return make_error(
        status,
        code or STATUS_CODES.get(status) or "http_error",
        clip_body(message),
        fix=_body_text(data, "fix"),
        prevent=_body_text(data, "prevent"),
        docs=_body_text(data, "docs"),
        field=_body_text(data, "field"),
        request_id=_body_text(data, "ref"),
        retry_after=_retry_after(headers),
    )


def api_checked(response: httpx.Response) -> httpx.Response:
    if response.is_error:
        raise api_error(response.status_code, response.content, response.headers)
    return response


def api_model(response: httpx.Response, model: type[ModelT]) -> ModelT:
    return validate_model(model, response_json(response))


def api_model_list(response: httpx.Response, model: type[ModelT]) -> list[ModelT]:
    body = response_json(response)
    if not isinstance(body, list):
        raise SlashinfraError(0, "invalid_response", "The API did not return a list.")
    return [validate_model(model, item) for item in body]


def quote_path(value: str) -> str:
    return quote(str(value), safe="")


def svm_checked(response: httpx.Response) -> None:
    if response.is_error:
        raise svm_error(response.status_code, response.headers, response.content)


def _error_data(body: bytes) -> dict[str, object] | None:
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _body_text(data: dict[str, object] | None, key: str) -> str | None:
    if data is None:
        return None
    value = data.get(key)
    return value if isinstance(value, str) and value else None


def _retry_after(headers: Mapping[str, str] | None) -> float | None:
    if headers is None:
        return None
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _split_code_suffix(message: str) -> tuple[str, str | None]:
    match = re.match(r"^(.*?)\s*\(([a-z0-9_]+)\)$", message, flags=re.DOTALL)
    if match is None:
        return message, None
    return match.group(1).strip(), match.group(2)


def connection_error(error: BaseException) -> SlashinfraError:
    return network_error(str(error) or type(error).__name__)


def can_retry(method: str, *, create_by_name: bool = False) -> bool:
    if create_by_name:
        return True
    return method.upper() in _RETRY_METHODS


def can_retry_status(
    status: int,
    method: str,
    *,
    retry: bool = True,
    create_by_name: bool = False,
) -> bool:
    if status == _TOO_MANY_REQUESTS:
        return True
    return status == _SERVICE_UNAVAILABLE and retry and can_retry(method, create_by_name=create_by_name)


def status_retry_limit(max_retries: int) -> int:
    return min(max_retries, _MAX_STATUS_RETRIES)


def retry_delay(headers: Mapping[str, str], attempt: int, jitter: float) -> float:
    retry_after = _retry_after(headers)
    if retry_after is not None:
        return min(_MAX_RETRY_AFTER, retry_after)
    return min(8.0, 0.5 * (2.0**attempt) * jitter)


def jitter() -> float:
    return random.uniform(0.5, 1.0)  # noqa: S311 - retry jitter needs no cryptographic randomness


def whole_seconds(seconds: float) -> int:
    return math.ceil(seconds)


def exec_timeout_seconds(timeout: float | None) -> int | None:
    if timeout is None:
        return None
    if not _MIN_EXEC_TIMEOUT <= timeout <= _MAX_EXEC_TIMEOUT:
        raise ValueError(  # noqa: TRY003 - public error copy
            "exec timeout must be between 1 and 30 seconds; use jobs for longer work"
        )
    return whole_seconds(timeout)


def program_argv(command: str | Sequence[str], what: str) -> list[str]:
    if isinstance(command, str):
        return ["/bin/bash", "-c", command]
    argv = list(command)
    if not argv:
        raise ValueError(f"{what} needs a program")  # noqa: TRY003 - public error copy
    return argv


def build_exec_request(  # noqa: PLR0913 - one argument per request option
    command: str | Sequence[str],
    *,
    cwd: str | None,
    env: Mapping[str, str] | None,
    stdin: str | bytes | None,
    timeout: float | None,
    user: str | None = None,
) -> ExecRequest:
    if isinstance(command, str):
        path = "/bin/bash"
        args = ["-c", command]
    else:
        argv = list(command)
        if not argv:
            raise ValueError("exec needs a program")  # noqa: TRY003 - public error copy
        if argv[0].startswith("/"):
            path, args = argv[0], argv[1:]
        else:
            path, args = "/usr/bin/env", argv
    query: list[tuple[str, str]] = [("arg", arg) for arg in args]
    if cwd is not None:
        query.append(("cwd", cwd))
    if user is not None:
        query.append(("user", user))
    seconds = exec_timeout_seconds(timeout)
    if seconds is not None:
        query.append(("timeout", str(seconds)))
    if env is not None:
        query.extend(("env", f"{key}={value}") for key, value in env.items())
    if isinstance(stdin, str):
        content: bytes | None = stdin.encode()
    else:
        content = stdin
    return ExecRequest(path, query, content)


def decode_exec_output(data: str) -> str:
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as error:
        raise SlashinfraError(0, "invalid_response", "The exec stream sent invalid JSON.") from error
    if isinstance(parsed, str):
        return parsed
    if isinstance(parsed, dict):
        raw = parsed.get("data")
        encoding = parsed.get("encoding")
        if isinstance(raw, str):
            if encoding == "base64":
                try:
                    return base64.b64decode(raw).decode("utf-8", errors="replace")
                except (binascii.Error, ValueError) as error:
                    raise SlashinfraError(0, "invalid_response", "The exec stream sent invalid base64.") from error
            return raw
    raise SlashinfraError(0, "invalid_response", "The exec stream sent an unknown chunk.")


def decode_exec_exit(data: str) -> tuple[int, bool]:
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as error:
        raise SlashinfraError(0, "invalid_response", "The exec stream sent invalid JSON.") from error
    if not isinstance(parsed, dict):
        raise SlashinfraError(0, "invalid_response", "The exec stream sent an unknown exit event.")
    code = parsed.get("code")
    timed_out = parsed.get("timed_out", False)
    if not isinstance(code, int) or not isinstance(timed_out, bool):
        raise SlashinfraError(0, "invalid_response", "The exec stream sent an unknown exit event.")
    return code, timed_out


def parse_job_list(text: str) -> list[JobInfo]:
    lines = text.splitlines()
    if not lines or not lines[0].startswith("JOB\t"):
        raise SlashinfraError(0, "invalid_response", "The job list did not have its header.")
    jobs: list[JobInfo] = []
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < _JOB_LIST_COLUMNS:
            continue
        jobs.append(
            JobInfo(
                id=int(parts[0]),
                state=parts[1],
                code=_int_or_none(parts[2]),
                pid=_int_or_none(parts[3]),
                cpu_s=_float_or_none(parts[4]),
                mem_mib=_float_or_none(parts[5]),
                started=parts[6],
                command="\t".join(parts[7:]),
            )
        )
    return jobs


def parse_job_wait(text: str) -> JobResult:
    match = re.search(r"job \d+ exited: code (-?\d+), [\d.]+s", text)
    if match is not None:
        return JobResult(int(match.group(1)), "exited")
    match = re.search(r"job \d+ killed: code (-?\d+)(, out of memory)?", text)
    if match is not None:
        return JobResult(int(match.group(1)), "oom" if match.group(2) else "killed")
    raise SlashinfraError(0, "invalid_response", "The job wait did not report an outcome.")


def parse_job_id(body: str, location: str | None) -> int:
    text = body.strip()
    if text.isascii() and text.isdigit():
        return int(text)
    if not text and location is not None:
        match = re.search(rf"{re.escape(JOB_LOG_DIR)}/(\d+)\.log", location)
        if match is not None:
            return int(match.group(1))
    if text:
        raise SlashinfraError(0, "invalid_response", text)
    raise SlashinfraError(0, "invalid_response", "The job start did not report a job number.")


def _int_or_none(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def _float_or_none(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


class SseDecoder:
    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, chunk: bytes) -> list[SseEvent]:
        self._buffer += chunk
        events: list[SseEvent] = []
        while True:
            index = self._buffer.find(b"\n\n")
            separator = 2
            if index < 0:
                index = self._buffer.find(b"\r\n\r\n")
                separator = 4
            if index < 0:
                return events
            block = self._buffer[:index]
            self._buffer = self._buffer[index + separator :]
            event = _parse_sse_block(block)
            if event is not None:
                events.append(event)


def _parse_sse_block(block: bytes) -> SseEvent | None:
    name = "message"
    data: list[str] = []
    for line in block.decode("utf-8", errors="replace").splitlines():
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            name = value
        elif field == "data":
            data.append(value)
    if not data:
        return None
    return SseEvent(name, "\n".join(data))
