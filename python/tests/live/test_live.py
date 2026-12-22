import asyncio
import importlib.util
import os
import time
import uuid
from collections.abc import Iterator
from contextlib import suppress
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from conftest import step

from slashinfra import (
    AgentDone,
    AgentText,
    AsyncSlashinfra,
    ExecExit,
    ExecOutput,
    PreconditionFailedError,
    Slashinfra,
    SlashinfraError,
    Svm,
)

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not (os.environ.get("SI_API_KEY") and os.environ.get("SI_BASE_URL")),
        reason="set SI_API_KEY and SI_BASE_URL to run live tests",
    ),
]


@pytest.fixture
def si() -> Iterator[Slashinfra]:
    client = Slashinfra(
        api_key=os.environ["SI_API_KEY"],
        base_url=os.environ["SI_BASE_URL"],
    )
    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def vm(si: Slashinfra) -> Iterator[Svm]:
    name = f"sdk-live-{uuid.uuid4().hex[:10]}"
    handle = si.svms.create(name=name)
    try:
        yield handle
    finally:
        si.svms.delete(handle.id)


def case_get_or_create_by_name(si: Slashinfra, vm: Svm) -> None:
    assert vm.name is not None
    same = si.svms.get_or_create(name=vm.name)
    assert same.id == vm.id


def case_exec_exit_stdout_stderr(vm: Svm) -> None:
    result = vm.exec("printf out; printf err >&2; exit 3")
    assert (result.exit_code, result.stdout, result.stderr) == (3, "out", "err")


def case_stream_event_order_ends_in_exit(vm: Svm) -> None:
    # The pause makes two reads: without it the guest may send both lines in one chunk.
    events = list(vm.exec_stream("echo one; sleep 1; echo two"))
    assert [event.data for event in events if isinstance(event, ExecOutput)] == ["one\n", "two\n"]
    assert isinstance(events[-1], ExecExit)
    assert events[-1].exit_code == 0


def case_file_write_read_and_etag_conflict(vm: Svm) -> None:
    path = "/home/user/sdk-live-file.txt"
    try:
        vm.files.write(path, "first\n")
        assert vm.files.read(path) == "first\n"
        etag = vm.files.get(path).etag
        assert etag is not None
        vm.files.write(path, "second\n")
        with pytest.raises(PreconditionFailedError):
            vm.files.write(path, "third\n", if_match=etag)
        assert vm.files.read(path) == "second\n"
    finally:
        vm.exec(f"rm -f {path}")


def case_job_wait(vm: Svm) -> None:
    job = vm.jobs.start("sleep 1; echo job-done")
    result = job.wait(timeout=60)
    assert (result.exit_code, result.state) == (0, "exited")
    assert "job-done" in job.logs()


def case_port_open_preview_answers(vm: Svm) -> None:
    job = vm.jobs.start("python3 -m http.server 3000")
    preview = None
    try:
        preview = vm.ports.open(3000, access="public")
        url = preview.url
        deadline = time.monotonic() + 20
        status = None
        while time.monotonic() < deadline:
            try:
                status = httpx.get(url, timeout=5).status_code
            except httpx.TransportError:
                status = None
            if status == 200:
                break
            time.sleep(0.5)
        assert status == 200
    finally:
        job.kill()
        if preview is not None:
            vm.ports.close(3000)


def case_grant_limits_a_path(vm: Svm) -> None:
    try:
        vm.exec("mkdir -p /home/user/allowed; printf ok > /home/user/allowed/ok.txt; printf no > /home/user/secret.txt")
        grant = vm.grants.create(methods=["GET"], paths=["/home/user/allowed/**"])
        token = parse_qs(urlparse(grant.url).query)["si_access"][0]
        headers = {"Authorization": f"Bearer {token}"}
        allowed = httpx.get(f"{vm.url}/home/user/allowed/ok.txt", headers=headers)
        denied = httpx.get(f"{vm.url}/home/user/secret.txt", headers=headers)
        assert allowed.status_code == 200
        assert denied.status_code == 403
    finally:
        vm.exec("rm -rf /home/user/allowed /home/user/secret.txt")


def case_list_paginates_past_one_page(si: Slashinfra, vm: Svm) -> None:
    other = si.svms.create(name=f"sdk-live-{uuid.uuid4().hex[:10]}")
    try:
        ids = [item.id for item in si.svms.list(limit=1)]
        assert vm.id in ids
        assert other.id in ids
    finally:
        si.svms.delete(other.id)


# An agent answers only where it is signed in: SI_LIVE_AGENT_BASE names a VM with Claude Code
# signed in, and the test forks it.
def case_agents_run_a_one_line_prompt(si: Slashinfra) -> None:
    vm = si.svms.create(name=f"sdk-live-agent-{uuid.uuid4().hex[:10]}", fork_of=os.environ["SI_LIVE_AGENT_BASE"])
    try:
        _agents_run_a_one_line_prompt(vm)
    finally:
        si.svms.delete(vm.id)


def case_terminal_persists_across_attach(si: Slashinfra) -> None:
    vm = si.svms.create(name=f"sdk-live-terminal-{uuid.uuid4().hex[:10]}")
    try:
        terminal = vm.terminals.create(name="dev")
        terminal.send("echo hi")
        terminal.wait(output="hi", timeout=30)
        _attach_detach_reattach(vm.id)
        assert "hi" in terminal.read()
        assert vm.terminals.get("dev").info.state == "running"
    finally:
        with suppress(SlashinfraError):
            vm.terminals.get("dev").kill()
            vm.terminals.get("dev").remove()
        si.svms.delete(vm.id)


def _attach_detach_reattach(vm_id: str) -> None:
    async def go() -> None:
        async with AsyncSlashinfra(
            api_key=os.environ["SI_API_KEY"],
            base_url=os.environ["SI_BASE_URL"],
        ) as asi:
            avm = await asi.svms.get(vm_id)
            async with avm.terminals.attach("dev"):
                pass
            async with avm.terminals.attach("dev"):
                pass

    asyncio.run(go())


def case_desktop_live(si: Slashinfra) -> None:
    vm = si.svms.create(name=f"sdk-live-desktop-{uuid.uuid4().hex[:10]}", toolsets=["desktop", "browser"])
    try:
        vm.desktop.start(width=1024, height=768)
        before = vm.desktop.screenshot()
        pid = vm.desktop.launch(["xterm"])
        assert pid > 0
        deadline = time.monotonic() + 3
        changed = False
        while time.monotonic() < deadline:
            if vm.desktop.screenshot() != before:
                changed = True
                break
            time.sleep(0.25)
        assert changed
        vm.desktop.type("echo ok")
        vm.desktop.press(["enter"])
        png = vm.desktop.screenshot()
        assert png[:4] == b"\x89PNG"
        width = int.from_bytes(png[16:20], "big")
        height = int.from_bytes(png[20:24], "big")
        assert (width, height) == (1024, 768)
    finally:
        with suppress(SlashinfraError):
            vm.desktop.stop()
        si.svms.delete(vm.id)


def case_browser_connect_live(si: Slashinfra) -> None:
    from playwright.sync_api import sync_playwright  # noqa: PLC0415 - optional dependency of the live suite

    vm = si.svms.create(name=f"sdk-live-browser-{uuid.uuid4().hex[:10]}", toolsets=["desktop", "browser"])
    try:
        with sync_playwright() as playwright:
            browser = vm.browser.connect(playwright, headed=True)
            page = browser.new_page()
            page.goto("data:text/html,<title>live-ok</title>")
            assert page.title() == "live-ok"
    finally:
        with suppress(SlashinfraError):
            vm.browser.stop()
        si.svms.delete(vm.id)


def _agents_run_a_one_line_prompt(vm: Svm) -> None:
    run = vm.agents.run(agent="claude", prompt="Say hi in one word.")
    events = list(run.events())
    result = run.wait()
    assert result.exit_code == 0
    assert result.session == run.session
    assert any(isinstance(event, AgentText) for event in events)
    assert events[-1] == AgentDone(result.session, 0)


def test_live(si: Slashinfra, vm: Svm) -> None:
    step("get_or_create_by_name", lambda: case_get_or_create_by_name(si, vm))
    step("exec_exit_stdout_stderr", lambda: case_exec_exit_stdout_stderr(vm))
    step("stream_event_order_ends_in_exit", lambda: case_stream_event_order_ends_in_exit(vm))
    step("file_write_read_and_etag_conflict", lambda: case_file_write_read_and_etag_conflict(vm))
    step("job_wait", lambda: case_job_wait(vm))
    step("port_open_preview_answers", lambda: case_port_open_preview_answers(vm))
    step("grant_limits_a_path", lambda: case_grant_limits_a_path(vm))
    step("list_paginates_past_one_page", lambda: case_list_paginates_past_one_page(si, vm))
    if os.environ.get("SI_LIVE_AGENT_BASE"):
        step("agents_run_a_one_line_prompt", lambda: case_agents_run_a_one_line_prompt(si))
    step("terminal_persists_across_attach", lambda: case_terminal_persists_across_attach(si))
    step("desktop_live", lambda: case_desktop_live(si))
    if importlib.util.find_spec("playwright") is not None:
        step("browser_connect_live", lambda: case_browser_connect_live(si))
