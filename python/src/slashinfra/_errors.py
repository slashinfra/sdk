"""Errors raised by the SlashInfra SDK."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from slashinfra import _models

from ._shared import CLIENT_ERRORS, FIX_OVERRIDES

_CLIENT_ERRORS = CLIENT_ERRORS
_FIX_OVERRIDES = FIX_OVERRIDES


def _render_error(  # noqa: PLR0913, PLR0917 - one argument per rendered line
    summary: str,
    code: str,
    fix: str | None,
    prevent: str | None,
    docs: str,
    field: str | None,
    request_id: str | None,
) -> str:
    first = f"{summary} ({code})"
    if field is not None:
        first = f"{first} [field: {field}]"
    lines = [first]
    if fix is not None:
        lines.append(f"  fix: {fix}")
    if prevent is not None:
        lines.append(f"  prevent: {prevent}")
    lines.append(f"  docs: {docs}")
    if request_id is not None:
        lines.append(f"  ref: {request_id}")
    return "\n".join(lines)


class SlashinfraError(Exception):
    """An error returned by SlashInfra or raised before a request was sent.

    Attributes:
        status: The HTTP status code, or 0 for a client-side error.
        code: The stable error code from the SlashInfra error catalog.
        summary: The one-sentence description of what happened.
        fix: The immediate fix, when one is known.
        prevent: The permanent fix, when there is one.
        docs: A docs page for the error; always set.
        field: The request field the error is about, when the API sent one.
        request_id: The API's reference id for the request, when it sent one.
        retry_after: The `Retry-After` delay in seconds, when the API sent one.

    Example:
        >>> try:
        ...     client.whoami()
        ... except SlashinfraError as error:
        ...     print(error.status, error.code, error.fix)
    """

    def __init__(  # noqa: PLR0913 - public API
        self,
        status: int,
        code: str,
        summary: str,
        *,
        fix: str | None = None,
        prevent: str | None = None,
        docs: str | None = None,
        field: str | None = None,
        request_id: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        client = _CLIENT_ERRORS.get(code)
        self.status = status
        self.code = code
        self.summary = summary
        self.fix = fix if fix is not None else (client[0] if client is not None else None)
        self.prevent = prevent if prevent is not None else (client[1] if client is not None else None)
        self.docs = docs or (
            client[2] if client is not None else f"https://slashinfra.com/docs/reference/errors#{code}"
        )
        self.field = field
        self.request_id = request_id
        self.retry_after = retry_after
        super().__init__(_render_error(summary, code, self.fix, self.prevent, self.docs, field, request_id))

    def __str__(self) -> str:
        return _render_error(self.summary, self.code, self.fix, self.prevent, self.docs, self.field, self.request_id)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(status={self.status!r}, code={self.code!r}, summary={self.summary!r})"


class AuthenticationError(SlashinfraError):
    """The request was not authenticated (HTTP 401).

    Example:
        >>> try:
        ...     client.whoami()
        ... except AuthenticationError:
        ...     print("check SI_API_KEY")
    """


class PermissionDeniedError(SlashinfraError):
    """The key or grant does not allow the request (HTTP 403).

    Example:
        >>> try:
        ...     vm.files.read("/root/secret")
        ... except PermissionDeniedError:
        ...     print("outside the grant")
    """


class NotFoundError(SlashinfraError):
    """The requested resource does not exist (HTTP 404).

    Example:
        >>> try:
        ...     client.svms.get("missing")
        ... except NotFoundError:
        ...     print("no such SVM")
    """


class ConflictError(SlashinfraError):
    """The request conflicts with the current state (HTTP 409).

    Example:
        >>> try:
        ...     client.svms.get("busy")
        ... except ConflictError as error:
        ...     print(error.code)
    """


class PreconditionFailedError(SlashinfraError):
    """A conditional request did not match (HTTP 412).

    Example:
        >>> try:
        ...     vm.files.write(path, data, if_match=etag)
        ... except PreconditionFailedError:
        ...     print("the file changed")
    """


class RateLimitError(SlashinfraError):
    """The request was rate limited (HTTP 429).

    Example:
        >>> try:
        ...     client.svms.list()
        ... except RateLimitError:
        ...     print("retry later")
    """


class ConnectionFailedError(SlashinfraError):
    """The network connection failed after the configured retries.

    Example:
        >>> try:
        ...     client.whoami()
        ... except ConnectionFailedError as error:
        ...     print(error.summary)
    """

    code_default: ClassVar[str] = "network_error"


class SnapshotFailedError(SlashinfraError):
    """A snapshot import or capture failed.

    Attributes:
        code: The catalog code of the failure, from the snapshot's `error`.
        detail: The last lines of the import log, from the snapshot's `error_detail`.
        snapshot: The failed snapshot record.

    Example:
        >>> try:
        ...     client.snapshots.create(image="postgres:17")
        ... except SnapshotFailedError as error:
        ...     print(error.code, error.detail)
    """

    def __init__(self, snapshot: _models.Snapshot, detail: str | None = None) -> None:
        code = snapshot.error or "snapshot_failed"
        self.detail = snapshot.error_detail if detail is None else detail
        self.snapshot = snapshot
        super().__init__(0, code, "The snapshot failed.")


_ERROR_CLASSES: dict[int, type[SlashinfraError]] = {
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    412: PreconditionFailedError,
    429: RateLimitError,
}


def make_error(  # noqa: PLR0913, PLR0917 - one argument per error field
    status: int,
    code: str,
    summary: str,
    fix: str | None = None,
    prevent: str | None = None,
    docs: str | None = None,
    field: str | None = None,
    request_id: str | None = None,
    retry_after: float | None = None,
) -> SlashinfraError:
    override = _FIX_OVERRIDES.get(code)
    if override is not None:
        fix = override
    error_class = _ERROR_CLASSES.get(status, SlashinfraError)
    return error_class(
        status,
        code,
        summary,
        fix=fix,
        prevent=prevent,
        docs=docs,
        field=field,
        request_id=request_id,
        retry_after=retry_after,
    )


def network_error(cause: str) -> ConnectionFailedError:
    return ConnectionFailedError(0, ConnectionFailedError.code_default, f"The API could not be reached: {cause}.")
