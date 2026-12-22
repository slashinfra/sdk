"""Commands, jobs and files across SVMs of one project."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal, Protocol

from slashinfra import _models

if TYPE_CHECKING:
    pass


class AsyncProjectCommands(Protocol):
    """Commands, jobs and files across SVMs of the view's project, for AsyncProjectClient.

    Example:
        >>> result = await acme.commands.exec(["build-1"], "uname -a")
        >>> result.results[0].stdout
        'Linux\\n'
    """

    async def exec(
        self,
        svms: Sequence[str],
        script: str,
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> _models.CommandExecResults:
        """Run one shell script in 1 to 100 SVMs, each with its own result.

        Args:
            svms: The SVM references by id, name in the view's project, label or host.
            script: The shell script, run by `/bin/bash -c` as the SVM user.
            cwd: The absolute working directory; the home directory when omitted.
            env: The environment of the script.
            timeout: How long the script may run, in seconds; rounded up to whole seconds.

        Returns:
            One result per SVM, in the order of the request.

        Example:
            >>> (await acme.commands.exec(["build-1"], "echo hi", timeout=5)).results[0].exit_code
            0
        """
        ...

    async def start_jobs(
        self, svms: Sequence[str], script: str, *, cwd: str | None = None, env: Mapping[str, str] | None = None
    ) -> _models.CommandStartJobsResults:
        """Start one shell script as a background job in 1 to 100 SVMs.

        Args:
            svms: The SVM references by id, name in the view's project, label or host.
            script: The shell script, run by `/bin/bash -c` as the SVM user.
            cwd: The absolute working directory; the home directory when omitted.
            env: The environment of the job.

        Returns:
            One job number per SVM, in the order of the request.

        Example:
            >>> (await acme.commands.start_jobs(["build-1"], "make test")).results[0].job
            1
        """
        ...

    async def wait_jobs(
        self, jobs: Sequence[Mapping[str, object]], *, timeout: float | None = None
    ) -> _models.CommandWaitJobsResults:
        """Wait for 1 to 100 jobs until every job ended or the timeout passed.

        Args:
            jobs: The jobs, each with an `svm` reference and a `job` number.
            timeout: The longest wait in seconds; rounded up to whole seconds.

        Returns:
            One state, exit code and end of log per job, in the order of the request.

        Example:
            >>> result = await acme.commands.wait_jobs([{"svm": "build-1", "job": 1}], timeout=0)
            >>> result.results[0].state
            'running'
        """
        ...

    async def stop_jobs(self, jobs: Sequence[Mapping[str, object]]) -> _models.CommandStopJobsResults:
        """Stop 1 to 100 jobs and every process they started.

        Args:
            jobs: The jobs, each with an `svm` reference and a `job` number.

        Returns:
            One stopped result per job, in the order of the request.

        Example:
            >>> (await acme.commands.stop_jobs([{"svm": "build-1", "job": 1}])).results[0].stopped
            True
        """
        ...

    async def read_file(self, svm: str, path: str) -> _models.CommandReadFileResult:
        """Read one file of an SVM from its start, at most 512 KiB.

        Args:
            svm: The SVM reference by id, name in the view's project, label or host.
            path: The absolute path of the file in the SVM.

        Returns:
            The content, its encoding, the whole size and whether it was cut.

        Example:
            >>> (await acme.commands.read_file("build-1", "/home/user/notes.txt")).size
            5
        """
        ...

    async def write_files(
        self, svms: Sequence[str], path: str, content: str, *, encoding: Literal["utf8", "base64"] | None = None
    ) -> _models.CommandWriteFilesResults:
        """Write one file to 1 to 100 SVMs, replacing an existing file.

        Args:
            svms: The SVM references by id, name in the view's project, label or host.
            path: The absolute path of the file in the SVM.
            content: The bytes of the file as text.
            encoding: `utf8` by default, or `base64`.

        Returns:
            The path and bytes written per SVM, in the order of the request.

        Example:
            >>> (await acme.commands.write_files(["build-1"], "/home/user/notes.txt", "hello")).results[0].size
            5
        """
        ...
