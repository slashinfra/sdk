import httpx
import pytest
from conftest import Harness, whoami_payload

from slashinfra import KeyWhoami, SlashinfraError


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_whoami_sends_bearer_header_and_parses(mode: str) -> None:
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


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_unauthorized_response_raises_authentication_error(mode: str) -> None:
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
def test_missing_key_raises_at_the_first_request(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SI_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected request to {request.url}")  # noqa: TRY003 - test fixture

    with pytest.raises(SlashinfraError) as raised:
        Harness(mode, handler, base_url="https://api.test").run(lambda client: client.whoami())

    assert (raised.value.status, raised.value.code, raised.value.summary) == (
        0,
        "api_key_missing",
        "No API key was found.",
    )
    assert raised.value.docs == "https://slashinfra.com/docs/platform/api-keys"


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_api_key_falls_back_to_environment(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SI_API_KEY", "si_key_environment.secret")
    authorizations: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        authorizations.append(request.headers["Authorization"])
        return httpx.Response(200, json=whoami_payload())

    Harness(mode, handler, base_url="https://api.test").run(lambda client: client.whoami())

    assert authorizations == ["Bearer si_test"]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_whoami_of_a_key_parses_permissions(mode: str) -> None:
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
