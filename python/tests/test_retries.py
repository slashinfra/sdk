import asyncio
import json
from typing import Any

import httpx
import pytest
from conftest import Harness, run_modes, sse_response, svm_created_payload, svm_payload, with_svm

from slashinfra import RateLimitError, SlashinfraError


def patch_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr("slashinfra._wait.time.sleep", sleeps.append)

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    return sleeps


def case_get_429_is_retried_with_retry_after(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    responses = [429, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        status = responses.pop(0)
        if status == 429:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})
        assert "project=staging" in str(request.url)
        return httpx.Response(200, json=svm_payload())

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        lambda client: client.svms.get("6f1c0f0e8a")
    )

    assert vm.id == "6f1c0f0e8a"
    assert sleeps == [0.0]


def case_get_503_uses_exponential_backoff(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    monkeypatch.setattr("slashinfra._core.jitter", lambda: 1.0)
    responses = [503, 200]

    def handler(_request: httpx.Request) -> httpx.Response:
        status = responses.pop(0)
        if status == 503:
            return httpx.Response(503, text="overloaded")
        return httpx.Response(200, json=svm_payload())

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.get("6f1c0f0e8a")
    )

    assert sleeps == [0.5]


def case_retry_after_is_capped_at_thirty_seconds(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    responses = [429, 200]

    def handler(_request: httpx.Request) -> httpx.Response:
        status = responses.pop(0)
        if status == 429:
            return httpx.Response(429, headers={"retry-after": "999"}, json={"error": "busy", "code": "busy"})
        return httpx.Response(200, json=svm_payload())

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.get("6f1c0f0e8a")
    )

    assert sleeps == [30.0]


def case_retries_stop_after_the_configured_count(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})

    with pytest.raises(RateLimitError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", max_retries=2).run(
            lambda client: client.svms.get("6f1c0f0e8a")
        )

    assert len(requests) == 3
    assert len(sleeps) == 2


def case_exec_is_never_retried(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    patch_sleeps(monkeypatch)
    svm_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        svm_requests.append(request)
        return sse_response([], status=503, headers={"x-si-error": "wake_timeout"})

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("true"))

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert raised.value.status == 503
    assert len(svm_requests) == 1


def case_watch_is_never_retried(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    svm_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        svm_requests.append(request)
        return httpx.Response(503, headers={"retry-after": "0", "x-si-error": "wake_timeout"}, text="busy")

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.files.watch("/home/user"))

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert raised.value.status == 503
    assert len(svm_requests) == 1
    assert sleeps == []


def case_get_or_create_is_retried(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    posts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal posts
        if request.method == "POST":
            posts += 1
            if posts == 1:
                return httpx.Response(503, headers={"retry-after": "0"}, text="wake queue full")
            return httpx.Response(201, json=svm_created_payload())
        return httpx.Response(200, json=svm_payload())

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.get_or_create(name="user-ada")
    )

    assert posts == 2
    assert vm.id == "6f1c0f0e8a"
    assert sleeps == [0.0]


def case_plain_create_is_not_retried(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(503, text="wake queue full")

    with pytest.raises(SlashinfraError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.svms.create(name="user-ada")
        )

    assert len(requests) == 1
    assert json.loads(requests[0].content) == {"name": "user-ada"}
    assert sleeps == []


def case_create_without_a_name_is_not_retried(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    posts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal posts
        posts += 1
        return httpx.Response(503, text="wake queue full")

    with pytest.raises(SlashinfraError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.svms.create()
        )

    assert posts == 1
    assert sleeps == []


def case_429_is_retried_on_a_post_patch_or_exec(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    posts = 0

    def create_handler(request: httpx.Request) -> httpx.Response:
        nonlocal posts
        if request.method == "POST":
            posts += 1
            if posts == 1:
                return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})
            return httpx.Response(201, json=svm_payload())
        return httpx.Response(200, json=svm_payload())

    vm = Harness(mode, create_handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.create(name="user-ada")
    )
    assert vm.id == "6f1c0f0e8a"
    assert posts == 2

    patches = 0

    def patch_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal patches
        patches += 1
        if patches == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})
        return httpx.Response(200, json={"id": "proj_1", "name": "stage", "created_ms": 0, "default_profile": None})

    project = Harness(mode, patch_handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.projects.update("staging", "stage")
    )
    assert project.name == "stage"
    assert patches == 2

    execs: list[httpx.Request] = []

    def exec_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        execs.append(request)
        if len(execs) == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})
        return sse_response([("exit", json.dumps({"code": 0, "timed_out": False}))])

    result = Harness(mode, exec_handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: with_svm(mode, client, lambda svm: svm.exec("true"))
    )
    assert result.exit_code == 0
    assert len(execs) == 2
    assert sleeps == [0.0, 0.0, 0.0]


def case_patch_is_not_retried_on_a_503(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(503, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})

    with pytest.raises(SlashinfraError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.projects.update("staging", "stage")
        )

    assert len(requests) == 1
    assert sleeps == []


def case_429_stops_after_five_tries(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps = patch_sleeps(monkeypatch)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "busy", "code": "busy"})

    with pytest.raises(RateLimitError):
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", max_retries=10).run(
            lambda client: client.svms.get("6f1c0f0e8a")
        )

    assert len(requests) == 5
    assert sleeps == [0.0] * 4


def test_retries(monkeypatch) -> None:
    run_modes(monkeypatch, case_get_429_is_retried_with_retry_after)
    run_modes(monkeypatch, case_get_503_uses_exponential_backoff)
    run_modes(monkeypatch, case_retry_after_is_capped_at_thirty_seconds)
    run_modes(monkeypatch, case_retries_stop_after_the_configured_count)
    run_modes(monkeypatch, case_exec_is_never_retried)
    run_modes(monkeypatch, case_watch_is_never_retried)
    run_modes(monkeypatch, case_get_or_create_is_retried)
    run_modes(monkeypatch, case_plain_create_is_not_retried)
    run_modes(monkeypatch, case_create_without_a_name_is_not_retried)
    run_modes(monkeypatch, case_429_is_retried_on_a_post_patch_or_exec)
    run_modes(monkeypatch, case_patch_is_not_retried_on_a_503)
    run_modes(monkeypatch, case_429_stops_after_five_tries)
