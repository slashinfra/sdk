import asyncio
from typing import Any

import httpx
import pytest
from conftest import Harness, modes, run_modes, step, svm_payload, with_svm
from pydantic import ValidationError

from slashinfra import (
    AuthenticationError,
    ConflictError,
    ConnectionFailedError,
    NotFoundError,
    PermissionDeniedError,
    PreconditionFailedError,
    RateLimitError,
    SlashinfraError,
)


def case_api_errors_map_to_subclasses(mode: str, status: int, error_class: type[SlashinfraError]) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "nope", "code": "some_code"})

    with pytest.raises(error_class) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert (raised.value.status, raised.value.code, raised.value.summary) == (status, "some_code", "nope")
    assert raised.value.fix is None
    assert raised.value.prevent is None
    assert raised.value.docs == "https://slashinfra.com/docs/reference/errors#some_code"
    assert raised.value.field is None
    assert raised.value.request_id is None
    assert raised.value.retry_after is None
    assert not hasattr(raised.value, "next")
    assert not hasattr(raised.value, "message")


def case_error_fields_are_keyword_only() -> None:
    untyped: Any = SlashinfraError
    with pytest.raises(TypeError):
        untyped(0, "invalid_response", "x", "fix")


def case_invalid_response_is_a_client_error(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text="<html>login</html>")

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.request("GET", "/whoami")
        )

    assert (raised.value.status, raised.value.code) == (0, "invalid_response")
    assert raised.value.summary == (
        "The API answered HTTP 200 with a body that is not JSON (text/html; charset=utf-8)."
    )
    assert raised.value.fix == "Retry; if it repeats, update the SDK."
    assert raised.value.docs == "https://slashinfra.com/docs/reference/sdks"


def case_redirect_is_unexpected_redirect(mode: str, location: str | None, expected: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        headers = {"content-type": "text/html"}
        if location is not None:
            headers["location"] = location
        return httpx.Response(302, headers=headers, text="<html>login</html>")

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert (raised.value.status, raised.value.code) == (302, "unexpected_redirect")
    assert raised.value.summary == expected
    assert raised.value.fix == (
        "Check SI_BASE_URL: an access gate or another server answered instead of the SlashInfra API."
    )
    assert raised.value.prevent is None
    assert raised.value.docs == "https://slashinfra.com/docs/reference/sdks"
    assert len(requests) == 1


def case_model_mismatch_is_invalid_response(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "6f1c0f0e8a"})

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.svms.get("user-ada")
        )

    assert (raised.value.status, raised.value.code) == (0, "invalid_response")
    assert raised.value.summary == "The API's answer did not match the SDK's model at compute_mode."
    assert isinstance(raised.value.__cause__, ValidationError)


def case_error_body_is_capped_at_200_characters(mode: str) -> None:
    body = "x" * 300

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=body)

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert raised.value.summary == "x" * 200
    assert len(str(raised.value)) < len(body)


def case_api_error_carries_the_fix(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={"error": "name taken", "code": "name_taken", "fix": "pick another name"},
        )

    with pytest.raises(ConflictError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert raised.value.fix == "pick another name"


def case_rendered_error_with_fix_prevent_and_docs(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={
                "error": "The name is taken.",
                "code": "name_taken",
                "fix": "Pick another name, or get the SVM that has it.",
                "prevent": "Use get_or_create when the name may already exist.",
                "docs": "https://slashinfra.com/docs/platform/vms",
            },
        )

    with pytest.raises(ConflictError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert str(raised.value) == (
        "The name is taken. (name_taken)\n"
        "  fix: Pick another name, or get the SVM that has it.\n"
        "  prevent: Use get_or_create when the name may already exist.\n"
        "  docs: https://slashinfra.com/docs/platform/vms"
    )


def case_rendered_error_with_only_a_code_uses_the_fallback_docs(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "Nope.", "code": "some_code"})

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert str(raised.value) == ("Nope. (some_code)\n  docs: https://slashinfra.com/docs/reference/errors#some_code")


def case_rendered_error_with_field_and_ref(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={
                "error": "The name is taken.",
                "code": "name_taken",
                "fix": "Pick another name.",
                "field": "name",
                "ref": "req_123",
            },
        )

    with pytest.raises(ConflictError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert raised.value.field == "name"
    assert raised.value.request_id == "req_123"
    assert str(raised.value) == (
        "The name is taken. (name_taken) [field: name]\n"
        "  fix: Pick another name.\n"
        "  docs: https://slashinfra.com/docs/reference/errors#name_taken\n"
        "  ref: req_123"
    )


def case_missing_api_key_error(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SI_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected request to {request.url}")  # noqa: TRY003 - test fixture

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, base_url="https://api.test").run(lambda client: client.whoami())

    error = raised.value
    assert (error.status, error.code, error.summary) == (0, "api_key_missing", "No API key was found.")
    assert error.fix == "Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass the client option."
    assert error.prevent == "Keep the key in a secret store or SI_API_KEY, never in code."
    assert error.docs == "https://slashinfra.com/docs/platform/api-keys"
    assert str(error) == (
        "No API key was found. (api_key_missing)\n"
        "  fix: Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass the client option.\n"
        "  prevent: Keep the key in a secret store or SI_API_KEY, never in code.\n"
        "  docs: https://slashinfra.com/docs/platform/api-keys"
    )


def case_unauthorized_fix_is_overridden(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "error": "The API key is not valid.",
                "code": "unauthorized",
                "fix": "server copy",
                "prevent": "server prevent",
                "docs": "https://slashinfra.com/docs/platform/api-keys",
            },
        )

    with pytest.raises(AuthenticationError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert raised.value.fix == "Set SI_API_KEY to a valid key from https://console.slashinfra.com/keys."
    assert raised.value.prevent == "server prevent"
    assert raised.value.docs == "https://slashinfra.com/docs/platform/api-keys"


def case_retry_after_header_becomes_retry_after(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"retry-after": "2.5"},
            json={"error": "Busy.", "code": "too_many_requests"},
        )

    with pytest.raises(RateLimitError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", max_retries=0).run(
            lambda client: client.whoami()
        )

    assert raised.value.retry_after == 2.5


def case_api_text_error_keeps_the_body(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="the server is stopping")

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", max_retries=0).run(
            lambda client: client.whoami()
        )

    assert (raised.value.status, raised.value.code, raised.value.summary) == (
        503,
        "unavailable",
        "the server is stopping",
    )


def case_svm_text_error_maps_through_x_si_error(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(
            404,
            headers={"x-si-error": "not_found"},
            text="svm: /home/user/missing: No such file or directory (not_found)\n",
        )

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.files.read("/home/user/missing"))

    with pytest.raises(NotFoundError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert raised.value.code == "not_found"
    assert raised.value.summary == "svm: /home/user/missing: No such file or directory"


def case_svm_json_error_maps_to_permission_denied(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(
            403,
            headers={"x-si-error": "forbidden"},
            json={"error": "outside the grant", "code": "forbidden"},
        )

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.files.list("/home/user"))

    with pytest.raises(PermissionDeniedError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (raised.value.status, raised.value.code, raised.value.summary) == (403, "forbidden", "outside the grant")


def case_svm_error_without_header_reads_the_code_suffix(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("slashinfra._wait.time.sleep", sleeps.append)

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.test":
            return httpx.Response(200, json=svm_payload())
        return httpx.Response(400, text="invalid cwd (bad_request)\n")

    def run(si: Any) -> object:
        return with_svm(mode, si, lambda vm: vm.exec("true", cwd="relative"))

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(run)

    assert (raised.value.status, raised.value.code, raised.value.summary) == (400, "bad_request", "invalid cwd")


def case_connection_failure_after_retries(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("slashinfra._wait.time.sleep", sleeps.append)

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise httpx.ConnectError("connection reset", request=request)  # noqa: TRY003 - test fixture

    with pytest.raises(ConnectionFailedError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", max_retries=2).run(
            lambda client: client.whoami()
        )

    assert raised.value.code == "network_error"
    assert raised.value.summary == "The API could not be reached: connection reset."
    assert raised.value.fix == "Check the network and any proxy, then retry."
    assert raised.value.prevent == "Raise the client's retry limit for unstable networks."
    assert raised.value.docs == "https://slashinfra.com/docs/reference/sdks#retries-and-timeouts"
    assert "connection reset" in str(raised.value)
    assert len(requests) == 3
    assert len(sleeps) == 2


def test_errors(monkeypatch) -> None:
    for status, error_class in [
        (401, AuthenticationError),
        (403, PermissionDeniedError),
        (404, NotFoundError),
        (409, ConflictError),
        (412, PreconditionFailedError),
        (429, RateLimitError),
    ]:
        modes(
            monkeypatch,
            "test_api_errors_map_to_subclasses",
            lambda mode, _, status=status, error_class=error_class: case_api_errors_map_to_subclasses(
                mode, status, error_class
            ),
        )
    step(case_error_fields_are_keyword_only.__name__, case_error_fields_are_keyword_only)
    run_modes(monkeypatch, case_invalid_response_is_a_client_error)
    for location, expected in [
        (
            "https://login.example.com/sso?next=/svms",
            "The API answered with a redirect to https://login.example.com.",
        ),
        ("/login", "The API answered with a redirect to https://api.test."),
        (None, "The API answered with a redirect (HTTP 302) to no valid address."),
    ]:
        modes(
            monkeypatch,
            "test_redirect_is_unexpected_redirect",
            lambda mode, _, location=location, expected=expected: case_redirect_is_unexpected_redirect(
                mode, location, expected
            ),
        )
    run_modes(monkeypatch, case_model_mismatch_is_invalid_response)
    run_modes(monkeypatch, case_error_body_is_capped_at_200_characters)
    run_modes(monkeypatch, case_api_error_carries_the_fix)
    run_modes(monkeypatch, case_rendered_error_with_fix_prevent_and_docs)
    run_modes(monkeypatch, case_rendered_error_with_only_a_code_uses_the_fallback_docs)
    run_modes(monkeypatch, case_rendered_error_with_field_and_ref)
    run_modes(monkeypatch, case_missing_api_key_error)
    run_modes(monkeypatch, case_unauthorized_fix_is_overridden)
    run_modes(monkeypatch, case_retry_after_header_becomes_retry_after)
    run_modes(monkeypatch, case_api_text_error_keeps_the_body)
    run_modes(monkeypatch, case_svm_text_error_maps_through_x_si_error)
    run_modes(monkeypatch, case_svm_json_error_maps_to_permission_denied)
    run_modes(monkeypatch, case_svm_error_without_header_reads_the_code_suffix)
    run_modes(monkeypatch, case_connection_failure_after_retries)
