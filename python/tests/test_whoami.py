import httpx
import pytest
from conftest import Harness, run_modes, whoami_payload

from slashinfra import KeyWhoami, SlashinfraError


def case_whoami_sends_bearer_header_and_parses(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=whoami_payload())

    whoami = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.whoami()
    )

    assert [str(request.url) for request in requests] == ["https://api.test/whoami"]
    assert requests[0].headers["Authorization"] == "Bearer si_test"
    assert whoami.root.org_name == "Acme Inc."


def case_unauthorized_response_raises_authentication_error(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Invalid API key", "code": "invalid_api_key"})

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
            lambda client: client.whoami()
        )

    assert (raised.value.status, raised.value.code, raised.value.summary) == (
        401,
        "invalid_api_key",
        "Invalid API key",
    )


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.parametrize("mode", ["sync", "async"])
def case_whoami_of_a_key_parses_permissions(mode: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "org": "acme",
                "permissions": ["svms:read", "svms:exec"],
                "key": {"id": "key_1", "name": "laptop", "expires_at": None},
            },
        )

    whoami = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.keys.whoami()
    )

    assert isinstance(whoami.root, KeyWhoami)
    assert whoami.root.permissions == ["svms:read", "svms:exec"]


def test_whoami(monkeypatch) -> None:
    run_modes(monkeypatch, case_whoami_sends_bearer_header_and_parses)
    run_modes(monkeypatch, case_unauthorized_response_raises_authentication_error)
    run_modes(monkeypatch, case_whoami_of_a_key_parses_permissions)
