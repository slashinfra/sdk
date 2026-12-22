import json
from typing import Any

import httpx
import pytest
from conftest import Harness, run_modes, sse_response, svm_payload

from slashinfra import SlashinfraError

CDP_URL = "https://9222-6f1c0f0e8a.slashinfra.dev"
PNG = b"\x89PNG\r\n\x1a\n"


def _exec(stdout: str = "", *, stderr: str = "", exit_code: int = 0) -> httpx.Response:
    events: list[tuple[str, str]] = []
    if stdout:
        events.append(("stdout", json.dumps(stdout)))
    if stderr:
        events.append(("stderr", json.dumps(stderr)))
    events.append(("exit", json.dumps({"code": exit_code, "timed_out": False})))
    return sse_response(events)


def _args(request: httpx.Request) -> list[str]:
    return request.url.params.get_list("arg")


def case_desktop_start_stop_and_link(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/svms/user-ada":
            return httpx.Response(200, json=svm_payload())
        if request.url.path.endswith("/ports/6080/url"):
            return httpx.Response(
                200,
                json={
                    "url": "https://6080-6f1c0f0e8a.slashinfra.dev/?si_access=tok",
                    "expires_at": 1767229200000,
                    "jti": "6f1c0f0e8a",
                },
            )
        return _exec("Desktop: https://6080-6f1c0f0e8a.slashinfra.dev/vnc.html\n")

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            vm.desktop.start()
            vm.desktop.start(width=1600, height=900)
            vm.desktop.stop()
            return vm.desktop.link(ttl=3600)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            await vm.desktop.start()
            await vm.desktop.start(width=1600, height=900)
            await vm.desktop.stop()
            return await vm.desktop.link(ttl=3600)

        return go()

    view = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert view.expires_at == 1767229200000
    assert view.url.startswith("https://6080-6f1c0f0e8a.slashinfra.dev/vnc.html?")
    assert "autoconnect=1" in view.url
    assert "resize=remote" in view.url
    assert "si_access=tok" in view.url
    execs = [request for request in requests if request.url.path == "/usr/bin/desktop"]
    assert [_args(request) for request in execs] == [["start"], ["start", "1600x900"], ["stop"]]
    presign = next(request for request in requests if request.url.path.endswith("/ports/6080/url"))
    assert json.loads(presign.content) == {"ttl_s": 3600}


def case_desktop_input_argv(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        action = _args(request)[0]
        if action == "cursor":
            return _exec('{"x":500,"y":300}\n')
        if action == "launch":
            return _exec("4242\n")
        return _exec("")

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            vm.desktop.click(500, 300)
            vm.desktop.click(500, 300, button="right", double=True)
            vm.desktop.move(10, 20)
            vm.desktop.drag((100, 100), (400, 300))
            vm.desktop.scroll(dy=3)
            vm.desktop.scroll(dx=-1, dy=2)
            vm.desktop.type("Hello")
            vm.desktop.press(["ctrl", "l"])
            cursor = vm.desktop.cursor()
            pid = vm.desktop.launch(["xterm"])
            pid2 = vm.desktop.launch("xterm -ls")
            return cursor, pid, pid2

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            await vm.desktop.click(500, 300)
            await vm.desktop.click(500, 300, button="right", double=True)
            await vm.desktop.move(10, 20)
            await vm.desktop.drag((100, 100), (400, 300))
            await vm.desktop.scroll(dy=3)
            await vm.desktop.scroll(dx=-1, dy=2)
            await vm.desktop.type("Hello")
            await vm.desktop.press(["ctrl", "l"])
            cursor = await vm.desktop.cursor()
            pid = await vm.desktop.launch(["xterm"])
            pid2 = await vm.desktop.launch("xterm -ls")
            return cursor, pid, pid2

        return go()

    cursor, pid, pid2 = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (cursor.x, cursor.y) == (500, 300)
    assert pid == 4242
    assert pid2 == 4242
    assert [_args(request) for request in requests] == [
        ["click", "500", "300"],
        ["click", "500", "300", "--button", "right", "--double"],
        ["move", "10", "20"],
        ["drag", "100", "100", "400", "300"],
        ["scroll", "--dy", "3"],
        ["scroll", "--dx", "-1", "--dy", "2"],
        ["type", "Hello"],
        ["key", "ctrl", "l"],
        ["cursor"],
        ["launch", "--", "xterm"],
        ["launch", "--", "/bin/bash", "-c", "xterm -ls"],
    ]


def case_desktop_validation_and_failure(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return _exec(stderr="desktop: not started; run desktop start\n", exit_code=1)

    def run_invalid(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            with pytest.raises(ValueError, match="width and height together"):
                vm.desktop.start(width=1280)
            with pytest.raises(ValueError, match="needs dx or dy"):
                vm.desktop.scroll()
            with pytest.raises(ValueError, match="needs at least one key"):
                vm.desktop.press([])
            return vm.desktop.click(1, 2)

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            with pytest.raises(ValueError, match="width and height together"):
                await vm.desktop.start(width=1280)
            with pytest.raises(ValueError, match="needs dx or dy"):
                await vm.desktop.scroll()
            with pytest.raises(ValueError, match="needs at least one key"):
                await vm.desktop.press([])
            return await vm.desktop.click(1, 2)

        return go()

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run_invalid)

    assert raised.value.code == "desktop_failed"
    assert raised.value.summary == "desktop: not started; run desktop start"


def case_desktop_screenshot_round_trip(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        requests.append(request)
        if request.url.path.startswith("/tmp/si-screenshot-"):  # noqa: S108 - the SDK's screenshot prefix
            return httpx.Response(200, content=PNG)
        return _exec("")

    def run(si: Any) -> object:
        if mode == "sync":
            return si.svms.get("user-ada").desktop.screenshot()

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            return await vm.desktop.screenshot()

        return go()

    png = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert png == PNG
    shot = _args(requests[0])
    assert shot[0] == "screenshot"
    assert shot[1].startswith("/tmp/si-screenshot-")  # noqa: S108 - the SDK's screenshot prefix
    assert shot[1].endswith(".png")
    assert requests[1].url.path == shot[1]
    assert _args(requests[2]) == ["rm", "-f", shot[1]]


class _FakeSyncChromium:
    def __init__(self, seen: dict[str, Any]) -> None:
        self._seen = seen

    def connect_over_cdp(self, url: str, headers: dict[str, str] | None = None) -> object:
        self._seen["url"] = url
        self._seen["headers"] = headers
        return self._seen["browser"]


class _FakeAsyncChromium:
    def __init__(self, seen: dict[str, Any]) -> None:
        self._seen = seen

    async def connect_over_cdp(self, url: str, headers: dict[str, str] | None = None) -> object:
        self._seen["url"] = url
        self._seen["headers"] = headers
        return self._seen["browser"]


def case_browser_cdp_mcp_stop_and_connect(mode: str) -> None:
    requests: list[httpx.Request] = []
    seen: dict[str, Any] = {"browser": object()}

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "9222-6f1c0f0e8a.slashinfra.dev":
            return httpx.Response(200, json={"webSocketDebuggerUrl": "ws://localhost:9222/devtools/browser/abc123"})
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        action = _args(request)[0]
        if action == "cdp":
            return _exec(f"Chromium DevTools protocol: {CDP_URL}\n  playwright: chromium.connectOverCDP('{CDP_URL}')\n")
        if action == "mcp":
            return _exec("Playwright MCP (streamable HTTP): https://8931-6f1c0f0e8a.slashinfra.dev/mcp\n")
        return _exec("browser: stopped\n")

    def run(si: Any) -> object:
        if mode == "sync":
            vm = si.svms.get("user-ada")
            cdp = vm.browser.cdp()
            headed = vm.browser.cdp(headed=True)
            mcp = vm.browser.mcp()
            vm.browser.stop()
            playwright = type("P", (), {"chromium": _FakeSyncChromium(seen)})()
            browser = vm.browser.connect(playwright, headed=True)
            return cdp, headed, mcp, browser

        async def go() -> object:
            vm = await si.svms.get("user-ada")
            cdp = await vm.browser.cdp()
            headed = await vm.browser.cdp(headed=True)
            mcp = await vm.browser.mcp()
            await vm.browser.stop()
            playwright = type("P", (), {"chromium": _FakeAsyncChromium(seen)})()
            browser = await vm.browser.connect(playwright, headed=True)
            return cdp, headed, mcp, browser

        return go()

    cdp, headed, mcp, browser = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        run
    )

    assert cdp.url == CDP_URL
    assert headed.url == CDP_URL
    assert mcp.url == "https://8931-6f1c0f0e8a.slashinfra.dev/mcp"
    assert browser is seen["browser"]
    assert seen["url"] == "wss://9222-6f1c0f0e8a.slashinfra.dev/devtools/browser/abc123"
    assert seen["headers"] == {
        "Authorization": "Bearer si_test",
        "X-Si-Authorization": "Bearer si_test",
    }
    execs = [request for request in requests if request.url.path == "/usr/bin/browser"]
    assert [_args(request) for request in execs] == [
        ["cdp"],
        ["cdp", "--headed"],
        ["mcp"],
        ["stop"],
        ["cdp", "--headed"],
    ]
    version = [request for request in requests if request.url.path == "/json/version"]
    assert len(version) == 1
    assert version[0].headers["x-si-authorization"] == "Bearer si_test"


def test_desktop(monkeypatch) -> None:
    run_modes(monkeypatch, case_desktop_start_stop_and_link)
    run_modes(monkeypatch, case_desktop_input_argv)
    run_modes(monkeypatch, case_desktop_validation_and_failure)
    run_modes(monkeypatch, case_desktop_screenshot_round_trip)
    run_modes(monkeypatch, case_browser_cdp_mcp_stop_and_connect)
