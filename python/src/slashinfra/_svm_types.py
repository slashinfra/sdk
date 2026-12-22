"""Result types of the SVM API."""

from __future__ import annotations

import builtins
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ExecResult:
    """The collected output of one exec.

    Attributes:
        exit_code: The exit code of the program; 124 when the timeout ended it.
        stdout: Everything the program wrote to standard output.
        stderr: Everything the program wrote to standard error.
        timed_out: Whether the server's timeout ended the program.

    Example:
        >>> result = vm.exec("echo hi")
        >>> result.exit_code, result.stdout
        (0, 'hi\\n')
    """

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool


@dataclass(frozen=True)
class ExecOutput:
    """One output chunk of an exec stream.

    Attributes:
        type: `stdout` or `stderr`.
        data: The text of the chunk; non-UTF-8 bytes are decoded lossily.

    Example:
        >>> [event.data for event in vm.exec_stream("ls") if event.type == "stdout"]
        ['README.md\\n']
    """

    type: Literal["stdout", "stderr"]
    data: str


@dataclass(frozen=True)
class ExecExit:
    """The last event of an exec stream.

    Attributes:
        type: Always `exit`.
        exit_code: The exit code of the program.
        timed_out: Whether the server's timeout ended the program.

    Example:
        >>> event = list(vm.exec_stream("true"))[-1]
        >>> event.type, event.exit_code
        ('exit', 0)
    """

    exit_code: int
    timed_out: bool
    type: Literal["exit"] = "exit"


ExecEvent = ExecOutput | ExecExit


@dataclass(frozen=True)
class File:
    """One file read from an SVM, with the ETag for a conditional write.

    Attributes:
        path: The path that was read.
        etag: The weak ETag of the file, or None.
        content_type: The Content-Type of the reply, or None.

    Example:
        >>> file = vm.files.get("/home/user/app.py")
        >>> file.etag
        'W/"1234-5-1720000000000000000"'
    """

    path: str
    etag: str | None
    content_type: str | None
    _content: builtins.bytes

    def text(self) -> str:
        """Return the file as text, decoding non-UTF-8 bytes lossily.

        Returns:
            The file content as a string.

        Example:
            >>> vm.files.get("/home/user/app.py").text()
            "print('hi')\\n"
        """
        return self._content.decode("utf-8", errors="replace")

    def bytes(self) -> builtins.bytes:
        """Return the file as raw bytes.

        Returns:
            The file content.

        Example:
            >>> vm.files.get("/home/user/logo.png").bytes()[:4]
            b'\\x89PNG'
        """
        return self._content


@dataclass(frozen=True)
class DirEntry:
    """One entry of a directory listing.

    Attributes:
        name: The file name.
        type: `file`, `dir`, `symlink` or `other`.
        size: The size in bytes.
        mode: The Unix permission bits as a number.
        mtime: The modification time in seconds since the Unix epoch.

    Example:
        >>> vm.files.list("/home/user")[0].name
        'app.py'
    """

    name: str
    type: str
    size: int
    mode: int
    mtime: int


@dataclass(frozen=True)
class WatchEvent:
    """One change under a watched path.

    Attributes:
        path: The absolute path that changed.
        kind: `created`, `modified`, `deleted` or `moved`.

    Example:
        >>> next(vm.files.watch("/home/user/out")).kind
        'created'
    """

    path: str
    kind: str


PortAccess = Literal["authenticated", "public"]


@dataclass(frozen=True)
class Preview:
    """One open port and its preview URL.

    Attributes:
        port: The TCP port in the SVM.
        access: `authenticated` or `public`.
        url: The address of the port: a fresh presigned link for an authenticated port,
            the plain address of a public one.

    Example:
        >>> preview = vm.ports.open(3000, access="public")
        >>> preview.url
        'https://3000-6f1c0f0e8a.slashinfra.dev/'
    """

    port: int
    access: PortAccess
    url: str


ServiceState = Literal["stopped", "starting", "running", "backoff"]


@dataclass(frozen=True)
class Service:
    """One supervised service of an SVM, as `svc ls --json` reports it.

    Attributes:
        name: The service name.
        state: `stopped`, `starting`, `running` or `backoff`.
        pid: The leader's PID, or None when it does not run.
        restarts: How often the service restarted after a crash.
        port: The TCP port the service listens on, or None without one.
        command: The program and its arguments, as an argv list.
        dir: The working directory, or None for the home directory.
        env: The environment variables of the service.
        needs: The services that must run before this one starts.

    Example:
        >>> service = vm.services.add("web", ["npm", "start"], port=3000)
        >>> service.state
        'running'
    """

    name: str
    state: ServiceState
    pid: int | None
    restarts: int
    port: int | None
    command: builtins.list[str]
    dir: str | None
    env: dict[str, str]
    needs: builtins.list[str]


@dataclass(frozen=True)
class PortShare:
    """One shared preview: the open port and its link.

    Attributes:
        url: The address of the port: a fresh presigned link for an authenticated port,
            the plain address of a public one.
        expires_at: When the link expires, as Unix epoch milliseconds, or None for a public port.

    Example:
        >>> share = vm.ports.share(3000, ttl=3600)
        >>> share.url.startswith("https://3000-")
        True
    """

    url: str
    expires_at: int | None


@dataclass(frozen=True)
class Grant:
    """An SVM API grant: its browser link, its exchanged token and its expiry.

    Attributes:
        url: The link `https://<host>/?si_access=<token>`, which opens in a browser.
        token: The exchanged access token; a client sends it in `Authorization` or
            `X-Si-Authorization`.
        expires_at: The expiry of the grant, as Unix epoch milliseconds.

    Example:
        >>> grant = vm.grants.create(methods=["GET"], paths=["/home/user/**"])
        >>> grant.url.startswith("https://")
        True
    """

    url: str
    token: str
    expires_at: int


@dataclass(frozen=True)
class TerminalInfo:
    """One persistent terminal, as the guest `terminal` program reports it.

    Attributes:
        name: The terminal name.
        command: The program and its arguments, as an argv list.
        state: `running`, or `exited` when its program ended.
        exit_code: The exit code, or None while it runs.
        labels: The labels of the terminal.
        created_ms: The creation time, as Unix epoch milliseconds.

    Example:
        >>> terminal = vm.terminals.create(name="dev", command=["claude"])
        >>> terminal.info.state
        'running'
    """

    name: str
    command: builtins.list[str]
    state: Literal["running", "exited"]
    exit_code: int | None
    labels: dict[str, str]
    created_ms: int


@dataclass(frozen=True)
class CursorPosition:
    """The pointer position on the desktop.

    Attributes:
        x: The horizontal pixel.
        y: The vertical pixel.

    Example:
        >>> position = vm.desktop.cursor()
        >>> position.x, position.y
        (500, 300)
    """

    x: int
    y: int


@dataclass(frozen=True)
class BrowserEndpoint:
    """The address of the browser toolset endpoint of an SVM.

    Attributes:
        url: The preview address of the endpoint.

    Example:
        >>> cdp = vm.browser.cdp()
        >>> cdp.url.startswith("https://9222-")
        True
    """

    url: str


@dataclass(frozen=True)
class JobRunResult:
    """The outcome of `vm.jobs.run`.

    Attributes:
        exit_code: The exit code, or None when the wait's own timeout ended first.
        logs: The job's output so far.

    Example:
        >>> result = vm.jobs.run("make test")
        >>> result.exit_code
        0
    """

    exit_code: int | None
    logs: str
