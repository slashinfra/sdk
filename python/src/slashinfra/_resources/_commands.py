"""Commands, jobs and files across SVMs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class Commands:
    """Commands, jobs and files across SVMs.

    Example:
        >>> si.commands.exec(["build-1"], "uname -a").results[0].stdout
        'Linux\\n'
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def exec(  # noqa: PLR0913 - public API
        self,
        svms: Sequence[str],
        script: str,
        *,
        project: str | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> _models.CommandExecResults:
        """Run one shell script in 1 to 100 SVMs, each with its own result.

        Args:
            svms: The SVM references by id, name in the project, label or host.
            script: The shell script, run by `/bin/bash -c` as the SVM user.
            project: The project id or name; the client's project when omitted.
            cwd: The absolute working directory; the home directory when omitted.
            env: The environment of the script.
            timeout: How long the script may run, in seconds; rounded up to whole seconds.

        Returns:
            One result per SVM, in the order of the request.

        Example:
            >>> si.commands.exec(["build-1"], "echo hi", timeout=5).results[0].exit_code
            0
        """
        payload: dict[str, object] = {"svms": list(svms), "script": script}
        if project is not None:
            payload["project"] = project
        if cwd is not None:
            payload["cwd"] = cwd
        if env is not None:
            payload["env"] = dict(env)
        if timeout is not None:
            payload["timeout_s"] = _whole_seconds("timeout", timeout)
        body = _models.CommandExec.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/exec", body=body)
        return _parse_exec_results(self._client._send(spec))

    def start_jobs(
        self,
        svms: Sequence[str],
        script: str,
        *,
        project: str | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> _models.CommandStartJobsResults:
        """Start one shell script as a background job in 1 to 100 SVMs.

        Args:
            svms: The SVM references by id, name in the project, label or host.
            script: The shell script, run by `/bin/bash -c` as the SVM user.
            project: The project id or name; the client's project when omitted.
            cwd: The absolute working directory; the home directory when omitted.
            env: The environment of the job.

        Returns:
            One job number per SVM, in the order of the request.

        Example:
            >>> si.commands.start_jobs(["build-1"], "make test").results[0].job
            1
        """
        payload: dict[str, object] = {"svms": list(svms), "script": script}
        if project is not None:
            payload["project"] = project
        if cwd is not None:
            payload["cwd"] = cwd
        if env is not None:
            payload["env"] = dict(env)
        body = _models.CommandStartJobs.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/jobs", body=body)
        return _parse_start_jobs_results(self._client._send(spec))

    def wait_jobs(
        self,
        jobs: Sequence[Mapping[str, object]],
        *,
        project: str | None = None,
        timeout: float | None = None,
    ) -> _models.CommandWaitJobsResults:
        """Wait for 1 to 100 jobs until every job ended or the timeout passed.

        Args:
            jobs: The jobs, each with an `svm` reference and a `job` number.
            project: The project id or name; the client's project when omitted.
            timeout: The longest wait in seconds; rounded up to whole seconds.

        Returns:
            One state, exit code and end of log per job, in the order of the request.

        Example:
            >>> si.commands.wait_jobs([{"svm": "build-1", "job": 1}], timeout=0).results[0].state
            'running'
        """
        payload: dict[str, object] = {"jobs": [dict(job) for job in jobs]}
        if project is not None:
            payload["project"] = project
        if timeout is not None:
            payload["timeout_s"] = _whole_seconds("timeout", timeout)
        body = _models.CommandWaitJobs.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/jobs/wait", body=body)
        return _parse_wait_jobs_results(self._client._send(spec))

    def stop_jobs(
        self,
        jobs: Sequence[Mapping[str, object]],
        *,
        project: str | None = None,
    ) -> _models.CommandStopJobsResults:
        """Stop 1 to 100 jobs and every process they started.

        Args:
            jobs: The jobs, each with an `svm` reference and a `job` number.
            project: The project id or name; the client's project when omitted.

        Returns:
            One stopped result per job, in the order of the request.

        Example:
            >>> si.commands.stop_jobs([{"svm": "build-1", "job": 1}]).results[0].stopped
            True
        """
        payload: dict[str, object] = {"jobs": [dict(job) for job in jobs]}
        if project is not None:
            payload["project"] = project
        body = _models.CommandStopJobs.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/jobs/stop", body=body)
        return _parse_stop_jobs_results(self._client._send(spec))

    def read_file(self, svm: str, path: str, *, project: str | None = None) -> _models.CommandReadFileResult:
        """Read one file of an SVM from its start, at most 512 KiB.

        Args:
            svm: The SVM reference by id, name in the project, label or host.
            path: The absolute path of the file in the SVM.
            project: The project id or name; the client's project when omitted.

        Returns:
            The content, its encoding, the whole size and whether it was cut.

        Example:
            >>> si.commands.read_file("build-1", "/home/user/notes.txt").size
            5
        """
        payload: dict[str, object] = {"svm": svm, "path": path}
        if project is not None:
            payload["project"] = project
        body = _models.CommandReadFile.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/files/read", body=body)
        return _parse_read_file(self._client._send(spec))

    def write_files(
        self,
        svms: Sequence[str],
        path: str,
        content: str,
        *,
        project: str | None = None,
        encoding: Literal["utf8", "base64"] | None = None,
    ) -> _models.CommandWriteFilesResults:
        """Write one file to 1 to 100 SVMs, replacing an existing file.

        Args:
            svms: The SVM references by id, name in the project, label or host.
            path: The absolute path of the file in the SVM.
            content: The bytes of the file as text.
            project: The project id or name; the client's project when omitted.
            encoding: `utf8` by default, or `base64`.

        Returns:
            The path and bytes written per SVM, in the order of the request.

        Example:
            >>> si.commands.write_files(["build-1"], "/home/user/notes.txt", "hello").results[0].size
            5
        """
        payload: dict[str, object] = {"svms": list(svms), "path": path, "content": content}
        if project is not None:
            payload["project"] = project
        if encoding is not None:
            payload["encoding"] = encoding
        body = _models.CommandWriteFiles.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/files/write", body=body)
        return _parse_write_files_results(self._client._send(spec))


class AsyncCommands:
    """Commands, jobs and files across SVMs, for AsyncSlashinfra.

    Example:
        >>> result = await si.commands.exec(["build-1"], "uname -a")
        >>> result.results[0].stdout
        'Linux\\n'
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def exec(  # noqa: PLR0913 - public API
        self,
        svms: Sequence[str],
        script: str,
        *,
        project: str | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> _models.CommandExecResults:
        """Run one shell script in 1 to 100 SVMs, each with its own result.

        Args:
            svms: The SVM references by id, name in the project, label or host.
            script: The shell script, run by `/bin/bash -c` as the SVM user.
            project: The project id or name; the client's project when omitted.
            cwd: The absolute working directory; the home directory when omitted.
            env: The environment of the script.
            timeout: How long the script may run, in seconds; rounded up to whole seconds.

        Returns:
            One result per SVM, in the order of the request.

        Example:
            >>> (await si.commands.exec(["build-1"], "echo hi", timeout=5)).results[0].exit_code
            0
        """
        payload: dict[str, object] = {"svms": list(svms), "script": script}
        if project is not None:
            payload["project"] = project
        if cwd is not None:
            payload["cwd"] = cwd
        if env is not None:
            payload["env"] = dict(env)
        if timeout is not None:
            payload["timeout_s"] = _whole_seconds("timeout", timeout)
        body = _models.CommandExec.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/exec", body=body)
        return _parse_exec_results(await self._client._send(spec))

    async def start_jobs(
        self,
        svms: Sequence[str],
        script: str,
        *,
        project: str | None = None,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> _models.CommandStartJobsResults:
        """Start one shell script as a background job in 1 to 100 SVMs.

        Args:
            svms: The SVM references by id, name in the project, label or host.
            script: The shell script, run by `/bin/bash -c` as the SVM user.
            project: The project id or name; the client's project when omitted.
            cwd: The absolute working directory; the home directory when omitted.
            env: The environment of the job.

        Returns:
            One job number per SVM, in the order of the request.

        Example:
            >>> (await si.commands.start_jobs(["build-1"], "make test")).results[0].job
            1
        """
        payload: dict[str, object] = {"svms": list(svms), "script": script}
        if project is not None:
            payload["project"] = project
        if cwd is not None:
            payload["cwd"] = cwd
        if env is not None:
            payload["env"] = dict(env)
        body = _models.CommandStartJobs.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/jobs", body=body)
        return _parse_start_jobs_results(await self._client._send(spec))

    async def wait_jobs(
        self,
        jobs: Sequence[Mapping[str, object]],
        *,
        project: str | None = None,
        timeout: float | None = None,
    ) -> _models.CommandWaitJobsResults:
        """Wait for 1 to 100 jobs until every job ended or the timeout passed.

        Args:
            jobs: The jobs, each with an `svm` reference and a `job` number.
            project: The project id or name; the client's project when omitted.
            timeout: The longest wait in seconds; rounded up to whole seconds.

        Returns:
            One state, exit code and end of log per job, in the order of the request.

        Example:
            >>> result = await si.commands.wait_jobs([{"svm": "build-1", "job": 1}], timeout=0)
            >>> result.results[0].state
            'running'
        """
        payload: dict[str, object] = {"jobs": [dict(job) for job in jobs]}
        if project is not None:
            payload["project"] = project
        if timeout is not None:
            payload["timeout_s"] = _whole_seconds("timeout", timeout)
        body = _models.CommandWaitJobs.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/jobs/wait", body=body)
        return _parse_wait_jobs_results(await self._client._send(spec))

    async def stop_jobs(
        self,
        jobs: Sequence[Mapping[str, object]],
        *,
        project: str | None = None,
    ) -> _models.CommandStopJobsResults:
        """Stop 1 to 100 jobs and every process they started.

        Args:
            jobs: The jobs, each with an `svm` reference and a `job` number.
            project: The project id or name; the client's project when omitted.

        Returns:
            One stopped result per job, in the order of the request.

        Example:
            >>> (await si.commands.stop_jobs([{"svm": "build-1", "job": 1}])).results[0].stopped
            True
        """
        payload: dict[str, object] = {"jobs": [dict(job) for job in jobs]}
        if project is not None:
            payload["project"] = project
        body = _models.CommandStopJobs.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/jobs/stop", body=body)
        return _parse_stop_jobs_results(await self._client._send(spec))

    async def read_file(self, svm: str, path: str, *, project: str | None = None) -> _models.CommandReadFileResult:
        """Read one file of an SVM from its start, at most 512 KiB.

        Args:
            svm: The SVM reference by id, name in the project, label or host.
            path: The absolute path of the file in the SVM.
            project: The project id or name; the client's project when omitted.

        Returns:
            The content, its encoding, the whole size and whether it was cut.

        Example:
            >>> (await si.commands.read_file("build-1", "/home/user/notes.txt")).size
            5
        """
        payload: dict[str, object] = {"svm": svm, "path": path}
        if project is not None:
            payload["project"] = project
        body = _models.CommandReadFile.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/files/read", body=body)
        return _parse_read_file(await self._client._send(spec))

    async def write_files(
        self,
        svms: Sequence[str],
        path: str,
        content: str,
        *,
        project: str | None = None,
        encoding: Literal["utf8", "base64"] | None = None,
    ) -> _models.CommandWriteFilesResults:
        """Write one file to 1 to 100 SVMs, replacing an existing file.

        Args:
            svms: The SVM references by id, name in the project, label or host.
            path: The absolute path of the file in the SVM.
            content: The bytes of the file as text.
            project: The project id or name; the client's project when omitted.
            encoding: `utf8` by default, or `base64`.

        Returns:
            The path and bytes written per SVM, in the order of the request.

        Example:
            >>> (await si.commands.write_files(["build-1"], "/home/user/notes.txt", "hello")).results[0].size
            5
        """
        payload: dict[str, object] = {"svms": list(svms), "path": path, "content": content}
        if project is not None:
            payload["project"] = project
        if encoding is not None:
            payload["encoding"] = encoding
        body = _models.CommandWriteFiles.model_validate(_core.with_project(payload, self._client._config))
        spec = _core.api_spec(self._client._config, "POST", "/files/write", body=body)
        return _parse_write_files_results(await self._client._send(spec))


def _whole_seconds(field: str, seconds: object) -> int:
    if not isinstance(seconds, (int, float)):
        raise TypeError(f"{field} must be a number of seconds")  # noqa: TRY003 - public error copy
    return _core.whole_seconds(seconds)


def _parse_exec_results(response: httpx.Response) -> _models.CommandExecResults:
    return _core.api_model(response, _models.CommandExecResults)


def _parse_start_jobs_results(response: httpx.Response) -> _models.CommandStartJobsResults:
    return _core.api_model(response, _models.CommandStartJobsResults)


def _parse_wait_jobs_results(response: httpx.Response) -> _models.CommandWaitJobsResults:
    return _core.api_model(response, _models.CommandWaitJobsResults)


def _parse_stop_jobs_results(response: httpx.Response) -> _models.CommandStopJobsResults:
    return _core.api_model(response, _models.CommandStopJobsResults)


def _parse_read_file(response: httpx.Response) -> _models.CommandReadFileResult:
    return _core.api_model(response, _models.CommandReadFileResult)


def _parse_write_files_results(response: httpx.Response) -> _models.CommandWriteFilesResults:
    return _core.api_model(response, _models.CommandWriteFilesResults)
