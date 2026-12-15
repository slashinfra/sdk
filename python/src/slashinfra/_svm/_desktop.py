"""The desktop and browser of one SVM."""

from __future__ import annotations

import re
import secrets
from collections.abc import Sequence
from contextlib import suppress
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from slashinfra import _core, _models
from slashinfra._errors import SlashinfraError

from ._types import BrowserEndpoint, CursorPosition, ExecResult, PortShare

if TYPE_CHECKING:
    from ._handle import AsyncSvm, Svm


class SvmDesktop:
    """The desktop of one SVM, driven by the guest `desktop` program.

    The view link is full control of the SVM, like the desktop itself.

    Example:
        >>> vm.desktop.start(width=1280, height=800)
        >>> view = vm.desktop.link(ttl=900)
        >>> view.url.startswith("https://6080-")
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def start(self, *, width: int | None = None, height: int | None = None) -> None:
        """Start the desktop display and its web view.

        Args:
            width: The width in pixels; 1280 by default.
            height: The height in pixels; 800 by default.

        Example:
            >>> vm.desktop.start(width=1280, height=800)
        """
        _require_ok(self._svm.exec(_start_argv(width, height)))

    def stop(self) -> None:
        """Stop the desktop display and its web view.

        Example:
            >>> vm.desktop.stop()
        """
        _require_ok(self._svm.exec(_stop_argv()))

    def link(self, *, ttl: float | None = None) -> PortShare:
        """Mint a view link for the desktop web view.

        The link is full control of the SVM, like the desktop itself.

        Args:
            ttl: The life of the link in seconds; rounded up to whole seconds.

        Returns:
            The view address and its expiry.

        Example:
            >>> vm.desktop.link(ttl=900).url.startswith("https://6080-")
            True
        """
        return _parse_desktop_link(self._svm.ports.presign(6080, ttl=ttl))

    def screenshot(self) -> bytes:
        """Take a screenshot of the desktop as PNG bytes.

        Returns:
            The PNG bytes.

        Example:
            >>> vm.desktop.screenshot()[:4]
            b'\\x89PNG'
        """
        path = _screenshot_path()
        try:
            _require_ok(self._svm.exec(_screenshot_argv(path)))
            return self._svm.files.read_bytes(path)
        finally:
            with suppress(SlashinfraError):
                self._svm.exec(_remove_argv(path))

    def click(
        self,
        x: int,
        y: int,
        *,
        button: Literal["left", "middle", "right"] | None = None,
        double: bool = False,
    ) -> None:
        """Click at a pixel.

        Args:
            x: The horizontal pixel.
            y: The vertical pixel.
            button: The mouse button; `left` by default.
            double: Click twice.

        Example:
            >>> vm.desktop.click(500, 300, button="right", double=True)
        """
        _require_ok(self._svm.exec(_click_argv(x, y, button, double=double)))

    def move(self, x: int, y: int) -> None:
        """Move the pointer to a pixel.

        Args:
            x: The horizontal pixel.
            y: The vertical pixel.

        Example:
            >>> vm.desktop.move(500, 300)
        """
        _require_ok(self._svm.exec(_move_argv(x, y)))

    def drag(self, source: tuple[int, int], target: tuple[int, int]) -> None:
        """Drag from one pixel to another.

        Args:
            source: The start pixel as `(x, y)`.
            target: The end pixel as `(x, y)`.

        Example:
            >>> vm.desktop.drag((100, 100), (400, 300))
        """
        _require_ok(self._svm.exec(_drag_argv(source, target)))

    def scroll(self, *, dx: int | None = None, dy: int | None = None) -> None:
        """Scroll by whole steps.

        Args:
            dx: The horizontal steps; positive is right.
            dy: The vertical steps; positive is down.

        Example:
            >>> vm.desktop.scroll(dy=3)
        """
        _require_ok(self._svm.exec(_scroll_argv(dx, dy)))

    def type(self, text: str) -> None:
        """Type text into the focused window.

        Args:
            text: The text to type.

        Example:
            >>> vm.desktop.type("Hello")
        """
        _require_ok(self._svm.exec(_type_argv(text)))

    def press(self, keys: Sequence[str]) -> None:
        """Press one key chord, such as `ctrl` then `l`.

        Args:
            keys: The key names.

        Example:
            >>> vm.desktop.press(["ctrl", "l"])
        """
        _require_ok(self._svm.exec(_press_argv(keys)))

    def cursor(self) -> CursorPosition:
        """Read the pointer position.

        Returns:
            The pointer pixel.

        Example:
            >>> vm.desktop.cursor().x
            500
        """
        return _parse_cursor(self._svm.exec(_cursor_argv()))

    def launch(self, command: str | Sequence[str]) -> int:
        """Launch a GUI program on the desktop and return its pid.

        Args:
            command: A shell script run with `bash -c`, or an argv list.

        Returns:
            The pid of the launched program.

        Example:
            >>> vm.desktop.launch(["xterm"]) > 0
            True
        """
        return _parse_launch_pid(self._svm.exec(_launch_argv(command)))


class SvmBrowser:
    """The browser of one SVM, driven by the guest `browser` program.

    Example:
        >>> cdp = vm.browser.cdp()
        >>> cdp.url.startswith("https://9222-")
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def cdp(self, *, headed: bool = False) -> BrowserEndpoint:
        """Start (or reuse) Chromium with the DevTools protocol and return its address.

        Args:
            headed: Show the same Chromium on the desktop, starting it first.

        Returns:
            The CDP preview address.

        Example:
            >>> vm.browser.cdp(headed=True).url.startswith("https://9222-")
            True
        """
        return _parse_browser_endpoint(self._svm.exec(_cdp_argv(headed=headed)), "browser cdp")

    def mcp(self) -> BrowserEndpoint:
        """Start (or reuse) the Playwright MCP server over streamable HTTP and return its address.

        Returns:
            The MCP preview address.

        Example:
            >>> vm.browser.mcp().url.endswith("/mcp")
            True
        """
        return _parse_browser_endpoint(self._svm.exec(_mcp_argv()), "browser mcp")

    def stop(self) -> None:
        """Stop the Chromium and the MCP server.

        Example:
            >>> vm.browser.stop()
        """
        _require_browser_ok(self._svm.exec(_browser_stop_argv()))

    def connect(self, playwright: Any, *, headed: bool = False) -> Any:  # noqa: ANN401 - public API
        """Connect Playwright to the Chromium of this SVM over CDP.

        The DevTools address is read from `GET /json/version` and rewritten to the preview
        host (`wss://9222-<id>.<domain>/devtools/browser/<id>`), with a token exchanged for
        the preview host in the `Authorization` and `X-Si-Authorization` headers, so the
        connection works from outside the SVM.

        Args:
            playwright: The caller's `sync_playwright()` object; Playwright stays the caller's dependency.
            headed: Show the browser on the desktop (starting it first).

        Returns:
            The connected Playwright browser.

        Example:
            >>> with sync_playwright() as playwright:
            ...     browser = vm.browser.connect(playwright, headed=True)
            ...     page = browser.new_page()
        """
        endpoint = self.cdp(headed=headed)
        token = self._svm._client._auth.host_token(_origin_of_url(endpoint.url))
        headers = _cdp_headers(token)
        ws_url = _parse_ws_url(
            self._svm._client._transport.send(_cdp_version_spec(endpoint.url, headers)), endpoint.url
        )
        return playwright.chromium.connect_over_cdp(ws_url, headers=headers)


class AsyncSvmDesktop:
    """The desktop of one SVM, for AsyncSvm.

    Example:
        >>> await vm.desktop.start(width=1280, height=800)
        >>> view = await vm.desktop.link(ttl=900)
        >>> view.url.startswith("https://6080-")
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def start(self, *, width: int | None = None, height: int | None = None) -> None:
        """Start the desktop display and its web view.

        Args:
            width: The width in pixels; 1280 by default.
            height: The height in pixels; 800 by default.

        Example:
            >>> await vm.desktop.start(width=1280, height=800)
        """
        _require_ok(await self._svm.exec(_start_argv(width, height)))

    async def stop(self) -> None:
        """Stop the desktop display and its web view.

        Example:
            >>> await vm.desktop.stop()
        """
        _require_ok(await self._svm.exec(_stop_argv()))

    async def link(self, *, ttl: float | None = None) -> PortShare:
        """Mint a view link for the desktop web view.

        The link is full control of the SVM, like the desktop itself.

        Args:
            ttl: The life of the link in seconds; rounded up to whole seconds.

        Returns:
            The view address and its expiry.

        Example:
            >>> (await vm.desktop.link(ttl=900)).url.startswith("https://6080-")
            True
        """
        return _parse_desktop_link(await self._svm.ports.presign(6080, ttl=ttl))

    async def screenshot(self) -> bytes:
        """Take a screenshot of the desktop as PNG bytes.

        Returns:
            The PNG bytes.

        Example:
            >>> (await vm.desktop.screenshot())[:4]
            b'\\x89PNG'
        """
        path = _screenshot_path()
        try:
            _require_ok(await self._svm.exec(_screenshot_argv(path)))
            return await self._svm.files.read_bytes(path)
        finally:
            with suppress(SlashinfraError):
                await self._svm.exec(_remove_argv(path))

    async def click(
        self,
        x: int,
        y: int,
        *,
        button: Literal["left", "middle", "right"] | None = None,
        double: bool = False,
    ) -> None:
        """Click at a pixel.

        Args:
            x: The horizontal pixel.
            y: The vertical pixel.
            button: The mouse button; `left` by default.
            double: Click twice.

        Example:
            >>> await vm.desktop.click(500, 300, button="right", double=True)
        """
        _require_ok(await self._svm.exec(_click_argv(x, y, button, double=double)))

    async def move(self, x: int, y: int) -> None:
        """Move the pointer to a pixel.

        Args:
            x: The horizontal pixel.
            y: The vertical pixel.

        Example:
            >>> await vm.desktop.move(500, 300)
        """
        _require_ok(await self._svm.exec(_move_argv(x, y)))

    async def drag(self, source: tuple[int, int], target: tuple[int, int]) -> None:
        """Drag from one pixel to another.

        Args:
            source: The start pixel as `(x, y)`.
            target: The end pixel as `(x, y)`.

        Example:
            >>> await vm.desktop.drag((100, 100), (400, 300))
        """
        _require_ok(await self._svm.exec(_drag_argv(source, target)))

    async def scroll(self, *, dx: int | None = None, dy: int | None = None) -> None:
        """Scroll by whole steps.

        Args:
            dx: The horizontal steps; positive is right.
            dy: The vertical steps; positive is down.

        Example:
            >>> await vm.desktop.scroll(dy=3)
        """
        _require_ok(await self._svm.exec(_scroll_argv(dx, dy)))

    async def type(self, text: str) -> None:
        """Type text into the focused window.

        Args:
            text: The text to type.

        Example:
            >>> await vm.desktop.type("Hello")
        """
        _require_ok(await self._svm.exec(_type_argv(text)))

    async def press(self, keys: Sequence[str]) -> None:
        """Press one key chord, such as `ctrl` then `l`.

        Args:
            keys: The key names.

        Example:
            >>> await vm.desktop.press(["ctrl", "l"])
        """
        _require_ok(await self._svm.exec(_press_argv(keys)))

    async def cursor(self) -> CursorPosition:
        """Read the pointer position.

        Returns:
            The pointer pixel.

        Example:
            >>> (await vm.desktop.cursor()).x
            500
        """
        return _parse_cursor(await self._svm.exec(_cursor_argv()))

    async def launch(self, command: str | Sequence[str]) -> int:
        """Launch a GUI program on the desktop and return its pid.

        Args:
            command: A shell script run with `bash -c`, or an argv list.

        Returns:
            The pid of the launched program.

        Example:
            >>> await vm.desktop.launch(["xterm"]) > 0
            True
        """
        return _parse_launch_pid(await self._svm.exec(_launch_argv(command)))


class AsyncSvmBrowser:
    """The browser of one SVM, for AsyncSvm.

    Example:
        >>> cdp = await vm.browser.cdp()
        >>> cdp.url.startswith("https://9222-")
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def cdp(self, *, headed: bool = False) -> BrowserEndpoint:
        """Start (or reuse) Chromium with the DevTools protocol and return its address.

        Args:
            headed: Show the same Chromium on the desktop, starting it first.

        Returns:
            The CDP preview address.

        Example:
            >>> (await vm.browser.cdp(headed=True)).url.startswith("https://9222-")
            True
        """
        return _parse_browser_endpoint(await self._svm.exec(_cdp_argv(headed=headed)), "browser cdp")

    async def mcp(self) -> BrowserEndpoint:
        """Start (or reuse) the Playwright MCP server over streamable HTTP and return its address.

        Returns:
            The MCP preview address.

        Example:
            >>> (await vm.browser.mcp()).url.endswith("/mcp")
            True
        """
        return _parse_browser_endpoint(await self._svm.exec(_mcp_argv()), "browser mcp")

    async def stop(self) -> None:
        """Stop the Chromium and the MCP server.

        Example:
            >>> await vm.browser.stop()
        """
        _require_browser_ok(await self._svm.exec(_browser_stop_argv()))

    async def connect(self, playwright: Any, *, headed: bool = False) -> Any:  # noqa: ANN401 - public API
        """Connect Playwright to the Chromium of this SVM over CDP.

        The DevTools address is read from `GET /json/version` and rewritten to the preview
        host (`wss://9222-<id>.<domain>/devtools/browser/<id>`), with a token exchanged for
        the preview host in the `Authorization` and `X-Si-Authorization` headers, so the
        connection works from outside the SVM.

        Args:
            playwright: The caller's `async_playwright()` object; Playwright stays the caller's dependency.
            headed: Show the browser on the desktop (starting it first).

        Returns:
            The connected Playwright browser.

        Example:
            >>> async with async_playwright() as playwright:
            ...     browser = await vm.browser.connect(playwright, headed=True)
            ...     page = await browser.new_page()
        """
        endpoint = await self.cdp(headed=headed)
        token = await self._svm._client._auth.host_token(_origin_of_url(endpoint.url))
        headers = _cdp_headers(token)
        ws_url = _parse_ws_url(
            await self._svm._client._transport.send(_cdp_version_spec(endpoint.url, headers)),
            endpoint.url,
        )
        return await playwright.chromium.connect_over_cdp(ws_url, headers=headers)


def _start_argv(width: int | None, height: int | None) -> list[str]:
    argv = ["/usr/bin/desktop", "start"]
    if width is not None or height is not None:
        if width is None or height is None or width <= 0 or height <= 0:
            raise ValueError(  # noqa: TRY003 - public error copy
                "desktop.start needs a positive width and height together"
            )
        argv.append(f"{width}x{height}")
    return argv


def _stop_argv() -> list[str]:
    return ["/usr/bin/desktop", "stop"]


def _screenshot_path() -> str:
    return f"/tmp/si-screenshot-{secrets.token_hex(16)}.png"  # noqa: S108 - random suffix


def _screenshot_argv(path: str) -> list[str]:
    return ["/usr/bin/desktop", "screenshot", path]


def _remove_argv(path: str) -> list[str]:
    return ["rm", "-f", path]


def _click_argv(x: int, y: int, button: Literal["left", "middle", "right"] | None, *, double: bool) -> list[str]:
    argv = ["/usr/bin/desktop", "click", str(x), str(y)]
    if button is not None:
        argv.extend(["--button", button])
    if double:
        argv.append("--double")
    return argv


def _move_argv(x: int, y: int) -> list[str]:
    return ["/usr/bin/desktop", "move", str(x), str(y)]


def _drag_argv(source: tuple[int, int], target: tuple[int, int]) -> list[str]:
    return [
        "/usr/bin/desktop",
        "drag",
        str(source[0]),
        str(source[1]),
        str(target[0]),
        str(target[1]),
    ]


def _scroll_argv(dx: int | None, dy: int | None) -> list[str]:
    if dx is None and dy is None:
        raise ValueError("desktop.scroll needs dx or dy")  # noqa: TRY003 - public error copy
    argv = ["/usr/bin/desktop", "scroll"]
    if dx is not None:
        argv.extend(["--dx", str(dx)])
    if dy is not None:
        argv.extend(["--dy", str(dy)])
    return argv


def _type_argv(text: str) -> list[str]:
    return ["/usr/bin/desktop", "type", text]


def _press_argv(keys: Sequence[str]) -> list[str]:
    argv = list(keys)
    if not argv:
        raise ValueError("desktop.press needs at least one key")  # noqa: TRY003 - public error copy
    return ["/usr/bin/desktop", "key", *argv]


def _cursor_argv() -> list[str]:
    return ["/usr/bin/desktop", "cursor"]


def _launch_argv(command: str | Sequence[str]) -> list[str]:
    return ["/usr/bin/desktop", "launch", "--", *_core.program_argv(command, "desktop.launch")]


def _cdp_argv(*, headed: bool) -> list[str]:
    argv = ["/usr/bin/browser", "cdp"]
    if headed:
        argv.append("--headed")
    return argv


def _mcp_argv() -> list[str]:
    return ["/usr/bin/browser", "mcp"]


def _browser_stop_argv() -> list[str]:
    return ["/usr/bin/browser", "stop"]


def _cdp_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Si-Authorization": f"Bearer {token}"}


def _origin_of_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _cdp_version_spec(endpoint_url: str, headers: dict[str, str]) -> _core.RequestSpec:
    return _core.RequestSpec(
        "GET", f"{endpoint_url.rstrip('/')}/json/version", {**headers, "Accept": "application/json"}, None
    )


def _require_ok(result: ExecResult) -> None:
    _desktop_checked(result)


def _require_browser_ok(result: ExecResult) -> None:
    _browser_checked(result)


def _parse_desktop_link(presigned: _models.PortLink) -> PortShare:
    return PortShare(_desktop_link_url(presigned.url), presigned.expires_at)


def _parse_cursor(result: ExecResult) -> CursorPosition:
    return _cursor_position(_desktop_checked(result).stdout)


def _parse_launch_pid(result: ExecResult) -> int:
    text = _desktop_checked(result).stdout
    try:
        pid = int(text.strip())
    except ValueError as error:
        raise SlashinfraError(0, "invalid_response", "desktop launch did not return a pid.") from error
    if pid <= 0:
        raise SlashinfraError(0, "invalid_response", "desktop launch did not return a pid.")
    return pid


def _parse_browser_endpoint(result: ExecResult, what: str) -> BrowserEndpoint:
    return BrowserEndpoint(_printed_url(_browser_checked(result).stdout, what))


def _parse_ws_url(response: httpx.Response, endpoint_url: str) -> str:
    return _rewrite_cdp_url(endpoint_url, _core.response_json(response))


def _program_message(result: ExecResult) -> str:
    return result.stderr.strip() or result.stdout.strip() or f"program exited with {result.exit_code}"


def _desktop_checked(result: ExecResult) -> ExecResult:
    if result.exit_code != 0:
        raise SlashinfraError(200, "desktop_failed", _program_message(result))
    return result


def _browser_checked(result: ExecResult) -> ExecResult:
    if result.exit_code != 0:
        raise SlashinfraError(200, "browser_failed", _program_message(result))
    return result


def _cursor_position(text: str) -> CursorPosition:
    body = _core.decode_json(text.encode())
    if not isinstance(body, dict) or not isinstance(body.get("x"), int) or not isinstance(body.get("y"), int):
        raise SlashinfraError(0, "invalid_response", "desktop cursor returned an invalid position.")
    return CursorPosition(body["x"], body["y"])


def _printed_url(text: str, what: str) -> str:
    match = re.search(r"https?://[^\s'\"]+", text)
    if match is None:
        raise SlashinfraError(0, "invalid_response", f"{what} printed no URL.")
    return match.group(0)


def _rewrite_cdp_url(endpoint_url: str, version: object) -> str:
    if not isinstance(version, dict) or not isinstance(version.get("webSocketDebuggerUrl"), str):
        raise SlashinfraError(0, "invalid_response", "GET /json/version returned no webSocketDebuggerUrl.")
    parsed = urlsplit(version["webSocketDebuggerUrl"])
    parts = [part for part in parsed.path.split("/") if part]
    browser_id = parts[-1] if parts else None
    preview = urlsplit(endpoint_url)
    path = f"/devtools/browser/{browser_id}" if browser_id is not None else parsed.path
    scheme = "wss" if preview.scheme == "https" else "ws"
    return urlunsplit((scheme, preview.netloc, path, "", ""))


def _desktop_link_url(presigned_url: str) -> str:
    parts = urlsplit(presigned_url)
    query = parse_qsl(parts.query)
    query = [(key, value) for key, value in query if key not in {"autoconnect", "resize"}]
    query.extend([("autoconnect", "1"), ("resize", "remote")])
    return urlunsplit((parts.scheme, parts.netloc, "/vnc.html", urlencode(query), parts.fragment))
