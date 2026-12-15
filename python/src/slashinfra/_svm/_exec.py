"""The pure request builder and event parser for exec."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Iterator
from typing import TYPE_CHECKING

from slashinfra import _core
from slashinfra._errors import SlashinfraError

from ._types import ExecEvent, ExecExit, ExecOutput, ExecResult

if TYPE_CHECKING:
    from ._base import _AsyncSvmBase, _SvmBase


def _exec_spec(svm: _SvmBase | _AsyncSvmBase, request: _core.ExecRequest) -> _core.RequestSpec:
    return svm._spec(
        "POST",
        request.path,
        query=request.query,
        content=request.content,
        accept="text/event-stream",
    )


def _parse_exec_event(event: _core.SseEvent) -> ExecEvent | None:
    if event.event == "stdout":
        return ExecOutput("stdout", _core.decode_exec_output(event.data))
    if event.event == "stderr":
        return ExecOutput("stderr", _core.decode_exec_output(event.data))
    if event.event == "exit":
        code, timed_out = _core.decode_exec_exit(event.data)
        return ExecExit(code, timed_out)
    return None


def _exec_events(chunks: Iterable[bytes]) -> Iterator[ExecEvent]:
    decoder = _core.SseDecoder()
    for chunk in chunks:
        for event in decoder.feed(chunk):
            parsed = _parse_exec_event(event)
            if parsed is None:
                continue
            yield parsed
            if isinstance(parsed, ExecExit):
                return
    raise SlashinfraError(0, "stream_ended", "The exec stream ended without an exit event.")


async def _aexec_events(chunks: AsyncIterator[bytes]) -> AsyncIterator[ExecEvent]:
    decoder = _core.SseDecoder()
    async for chunk in chunks:
        for event in decoder.feed(chunk):
            parsed = _parse_exec_event(event)
            if parsed is None:
                continue
            yield parsed
            if isinstance(parsed, ExecExit):
                return
    raise SlashinfraError(0, "stream_ended", "The exec stream ended without an exit event.")


def _collect_exec(events: Iterable[ExecEvent]) -> ExecResult:
    stdout: list[str] = []
    stderr: list[str] = []
    exit_code: int | None = None
    timed_out = False
    for event in events:
        if isinstance(event, ExecOutput):
            (stdout if event.type == "stdout" else stderr).append(event.data)
        else:
            exit_code = event.exit_code
            timed_out = event.timed_out
    if exit_code is None:
        raise SlashinfraError(0, "stream_ended", "The exec stream ended without an exit event.")
    return ExecResult(exit_code, "".join(stdout), "".join(stderr), timed_out)


async def _acollect_exec(events: AsyncIterator[ExecEvent]) -> ExecResult:
    stdout: list[str] = []
    stderr: list[str] = []
    exit_code: int | None = None
    timed_out = False
    async for event in events:
        if isinstance(event, ExecOutput):
            (stdout if event.type == "stdout" else stderr).append(event.data)
        else:
            exit_code = event.exit_code
            timed_out = event.timed_out
    if exit_code is None:
        raise SlashinfraError(0, "stream_ended", "The exec stream ended without an exit event.")
    return ExecResult(exit_code, "".join(stdout), "".join(stderr), timed_out)
