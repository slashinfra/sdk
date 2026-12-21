"""The background jobs of one SVM."""

from __future__ import annotations

import builtins
import time
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import httpx

from slashinfra import _core
from slashinfra._errors import NotFoundError

from ._types import JobRunResult

if TYPE_CHECKING:
    from ._base import _AsyncSvmBase, _SvmBase


class SvmJobs:
    """The background jobs of one SVM.

    Example:
        >>> job = vm.jobs.start("npm run build")
        >>> job.wait().exit_code
        0
    """

    def __init__(self, svm: _SvmBase) -> None:
        self._svm = svm

    def start(
        self,
        command: str | Sequence[str],
        *,
        key: str | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        user: str | None = None,
    ) -> Job:
        """Start a background job.

        Args:
            command: A shell script sent on standard input, or an argv list.
            key: A key that returns the existing job instead of starting it again.
            cwd: The absolute working directory; the home directory when omitted.
            env: Variables of the job only.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Returns:
            A handle for the new job.

        Example:
            >>> job = vm.jobs.start("npm run build")
            >>> job.id > 0
            True
        """
        args, content = _start_args(command, key)
        response = self._svm._send(_job_spec(self._svm, args, content=content, cwd=cwd, env=env, user=user))
        return Job(self, _parse_started_id(response))

    def list(self) -> builtins.list[_core.JobInfo]:
        """Return the job rows, newest first.

        Returns:
            One row per job.

        Example:
            >>> vm.jobs.list()[0].state
            'exited'
        """
        return _parse_job_list(self._svm._send(_job_spec(self._svm, ["ls"])))

    def get(self, id: int | str) -> Job:
        """Return a job by number.

        Args:
            id: The job number.

        Returns:
            A handle for the job.

        Raises:
            NotFoundError: No job has that number.

        Example:
            >>> vm.jobs.get(3).id
            3
        """
        number = int(id)
        _require_job(self._svm._send(_job_spec(self._svm, ["ls", str(number)])), number)
        return Job(self, number)

    def run(
        self,
        command: str | Sequence[str],
        *,
        timeout: float | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        user: str | None = None,
    ) -> JobRunResult:
        """Start a job, wait for it and return its exit code and logs.

        Args:
            command: A shell script sent on standard input, or an argv list.
            timeout: The longest total wait in seconds; wait until the job ends when omitted.
            cwd: The absolute working directory; the home directory when omitted.
            env: Variables of the job only.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Returns:
            The exit code (None at the deadline) and the job's output so far.

        Example:
            >>> result = vm.jobs.run("make test", timeout=600)
            >>> result.exit_code
            0
        """
        job = self.start(command, cwd=cwd, env=env, user=user)
        waited = job.wait(timeout=timeout)
        return JobRunResult(waited.exit_code, job.logs())


class AsyncSvmJobs:
    """The background jobs of one SVM, for AsyncSvm.

    Example:
        >>> job = await vm.jobs.start("npm run build")
        >>> (await job.wait()).exit_code
        0
    """

    def __init__(self, svm: _AsyncSvmBase) -> None:
        self._svm = svm

    async def start(
        self,
        command: str | Sequence[str],
        *,
        key: str | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        user: str | None = None,
    ) -> AsyncJob:
        """Start a background job.

        Args:
            command: A shell script sent on standard input, or an argv list.
            key: A key that returns the existing job instead of starting it again.
            cwd: The absolute working directory; the home directory when omitted.
            env: Variables of the job only.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Returns:
            A handle for the new job.

        Example:
            >>> job = await vm.jobs.start("npm run build")
            >>> job.id > 0
            True
        """
        args, content = _start_args(command, key)
        response = await self._svm._send(_job_spec(self._svm, args, content=content, cwd=cwd, env=env, user=user))
        return AsyncJob(self, _parse_started_id(response))

    async def list(self) -> builtins.list[_core.JobInfo]:
        """Return the job rows, newest first.

        Returns:
            One row per job.

        Example:
            >>> (await vm.jobs.list())[0].state
            'exited'
        """
        return _parse_job_list(await self._svm._send(_job_spec(self._svm, ["ls"])))

    async def get(self, id: int | str) -> AsyncJob:
        """Return a job by number.

        Args:
            id: The job number.

        Returns:
            A handle for the job.

        Raises:
            NotFoundError: No job has that number.

        Example:
            >>> (await vm.jobs.get(3)).id
            3
        """
        number = int(id)
        _require_job(await self._svm._send(_job_spec(self._svm, ["ls", str(number)])), number)
        return AsyncJob(self, number)

    async def run(
        self,
        command: str | Sequence[str],
        *,
        timeout: float | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        user: str | None = None,
    ) -> JobRunResult:
        """Start a job, wait for it and return its exit code and logs.

        Args:
            command: A shell script sent on standard input, or an argv list.
            timeout: The longest total wait in seconds; wait until the job ends when omitted.
            cwd: The absolute working directory; the home directory when omitted.
            env: Variables of the job only.
            user: Run as this user, a name or uid in the SVM; the image's user or the default user otherwise.

        Returns:
            The exit code (None at the deadline) and the job's output so far.

        Example:
            >>> result = await vm.jobs.run("make test", timeout=600)
            >>> result.exit_code
            0
        """
        job = await self.start(command, cwd=cwd, env=env, user=user)
        waited = await job.wait(timeout=timeout)
        return JobRunResult(waited.exit_code, await job.logs())


class Job:
    """One background job of an SVM.

    Example:
        >>> job = vm.jobs.start("sleep 1; echo done")
        >>> job.wait().state
        'exited'
    """

    def __init__(self, jobs: SvmJobs, id: int) -> None:
        self._jobs = jobs
        self.id = id

    def wait(self, *, timeout: float | None = None) -> _core.JobResult:
        """Wait for the job and report its outcome.

        Args:
            timeout: The longest total wait in seconds; wait until the job ends when omitted.

        Returns:
            The exit code and state; at the deadline it returns `(None, "running")` without raising.

        Example:
            >>> result = vm.jobs.start("true").wait(timeout=60)
            >>> (result.exit_code, result.state)
            (0, 'exited')
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            slice_s = 25
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return _core.JobResult(None, "running")
                slice_s = max(1, min(25, _core.whole_seconds(remaining)))
            spec = _job_spec(self._jobs._svm, ["wait", str(self.id)], timeout=slice_s)
            response = self._jobs._svm._send(spec, timeout=slice_s + 5)
            outcome = _parse_wait_outcome(response, self.id)
            if outcome is not None:
                return outcome

    def logs(self) -> str:
        """Return the job's output so far.

        Returns:
            The contents of the job log.

        Example:
            >>> job = vm.jobs.start("echo done")
            >>> job.wait().state
            'exited'
        """
        return _parse_logs(self._jobs._svm._send(_logs_spec(self._jobs._svm, self.id)))

    def kill(self) -> None:
        """Stop every process of the job.

        Example:
            >>> job.kill()
        """
        _require_killed(self._jobs._svm._send(_job_spec(self._jobs._svm, ["kill", str(self.id)])), self.id)


class AsyncJob:
    """One background job of an SVM, for AsyncSvm.

    Example:
        >>> job = await vm.jobs.start("sleep 1; echo done")
        >>> (await job.wait()).state
        'exited'
    """

    def __init__(self, jobs: AsyncSvmJobs, id: int) -> None:
        self._jobs = jobs
        self.id = id

    async def wait(self, *, timeout: float | None = None) -> _core.JobResult:
        """Wait for the job and report its outcome.

        Args:
            timeout: The longest total wait in seconds; wait until the job ends when omitted.

        Returns:
            The exit code and state; at the deadline it returns `(None, "running")` without raising.

        Example:
            >>> job = await vm.jobs.start("true")
            >>> (await job.wait(timeout=60)).exit_code
            0
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            slice_s = 25
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return _core.JobResult(None, "running")
                slice_s = max(1, min(25, _core.whole_seconds(remaining)))
            spec = _job_spec(self._jobs._svm, ["wait", str(self.id)], timeout=slice_s)
            response = await self._jobs._svm._send(spec, timeout=slice_s + 5)
            outcome = _parse_wait_outcome(response, self.id)
            if outcome is not None:
                return outcome

    async def logs(self) -> str:
        """Return the job's output so far.

        Returns:
            The contents of the job log.

        Example:
            >>> job = await vm.jobs.start("echo done")
            >>> await job.wait()
            >>> await job.logs()
            'done\\n'
        """
        return _parse_logs(await self._jobs._svm._send(_logs_spec(self._jobs._svm, self.id)))

    async def kill(self) -> None:
        """Stop every process of the job.

        Example:
            >>> await job.kill()
        """
        _require_killed(await self._jobs._svm._send(_job_spec(self._jobs._svm, ["kill", str(self.id)])), self.id)


def _start_args(command: str | Sequence[str], key: str | None) -> tuple[builtins.list[str], bytes | None]:
    args = ["-q"]
    if key is not None:
        args.extend(["--key", key])
    if isinstance(command, str):
        return args, command.encode()
    argv = list(command)
    if not argv:
        raise ValueError("jobs.start needs a program")  # noqa: TRY003 - public error copy
    args.extend(argv)
    return args, None


def _job_spec(  # noqa: PLR0913 - one argument per request option
    svm: _SvmBase | _AsyncSvmBase,
    args: Sequence[str],
    *,
    content: bytes | None = None,
    timeout: float | None = None,
    cwd: str | None = None,
    env: Mapping[str, str] | None = None,
    user: str | None = None,
) -> _core.RequestSpec:
    query = [("arg", arg) for arg in args]
    if cwd is not None:
        query.append(("cwd", cwd))
    if user is not None:
        query.append(("user", user))
    if timeout is not None:
        query.append(("timeout", str(_core.whole_seconds(timeout))))
    if env is not None:
        query.extend(("env", f"{key}={value}") for key, value in env.items())
    return svm._spec("POST", "/usr/bin/job", query=query, content=content)


def _logs_spec(svm: _SvmBase | _AsyncSvmBase, job_id: int) -> _core.RequestSpec:
    return svm._spec("GET", f"/var/log/jobs/{job_id}.log")


def _parse_started_id(response: httpx.Response) -> int:
    _core.svm_checked(response)
    return _core.parse_job_id(response.text, response.headers.get("location"))


def _parse_job_list(response: httpx.Response) -> builtins.list[_core.JobInfo]:
    _core.svm_checked(response)
    return _core.parse_job_list(response.text)


def _require_job(response: httpx.Response, number: int) -> None:
    _core.svm_checked(response)
    if response.headers.get("x-exit-code") not in (None, "0"):
        raise NotFoundError(404, "not_found", f"job {number} does not exist")
    for row in _core.parse_job_list(response.text):
        if row.id == number:
            return
    raise NotFoundError(404, "not_found", f"job {number} does not exist")


def _parse_wait_outcome(response: httpx.Response, job_id: int) -> _core.JobResult | None:
    _core.svm_checked(response)
    if response.headers.get("x-timeout") == "1":
        return None
    if response.headers.get("x-exit-code") == "127":
        raise NotFoundError(404, "not_found", f"job {job_id} does not exist")
    return _core.parse_job_wait(response.text)


def _require_killed(response: httpx.Response, job_id: int) -> None:
    _core.svm_checked(response)
    if response.headers.get("x-exit-code") == "127":
        raise NotFoundError(404, "not_found", f"job {job_id} does not exist")


def _parse_logs(response: httpx.Response) -> str:
    _core.svm_checked(response)
    return response.text
