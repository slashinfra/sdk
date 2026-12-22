import importlib.metadata
import json

import httpx
import pytest
from conftest import Harness, run_modes, step, svm_created_payload, svm_payload

from slashinfra import Slashinfra


def case_headers_carry_the_api_version_and_user_agent(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=svm_payload())

    Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.svms.get("6f1c0f0e8a")
    )

    headers = requests[0].headers
    assert headers["si-api-version"] == "2026-12-10"
    assert headers["User-Agent"] == f"slashinfra-python/{importlib.metadata.version('slashinfra')}"
    assert headers["Authorization"] == "Bearer si_test"


def case_environment_supplies_key_project_and_base_url(mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SI_API_KEY", "si_key_environment.secret")
    monkeypatch.setenv("SI_PROJECT", "staging")
    monkeypatch.setenv("SI_BASE_URL", "https://api.env.test/")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer si_test"
        assert str(request.url) == "https://api.env.test/svms?project=staging"
        return httpx.Response(200, json={"svms": [], "next_cursor": None})

    rows = Harness(mode, handler).run(lambda client: client.svms.list())
    assert rows == []


def case_project_is_sent_on_project_scoped_routes(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=svm_created_payload(project="proj_staging"))
        return httpx.Response(200, json=svm_payload(project="proj_staging", name="user-ada"))

    vm = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test", project="staging").run(
        lambda client: client.svms.create(name="user-ada")
    )

    body = json.loads(requests[0].content)
    assert body["project"] == "staging"
    assert "get_or_create" not in body
    assert str(requests[1].url) == "https://api.test/svms/6f1c0f0e8a?project=staging"
    assert vm.name == "user-ada"


def case_request_escape_hatch(mode: str) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[{"port": 3000, "access": "public", "url": None}])

    ports = Harness(mode, handler, api_key="si_key_test.secret", base_url="https://api.test").run(
        lambda client: client.request(
            "GET",
            "/svms/{ref}/ports",
            params={"ref": "user-ada"},
            query={"limit": 1, "flag": True},
        )
    )

    assert ports == [{"port": 3000, "access": "public", "url": None}]
    assert str(requests[0].url) == "https://api.test/svms/user-ada/ports?limit=1&flag=true"


def case_timeout_and_retries_are_validated() -> None:
    with pytest.raises(ValueError, match="timeout must be greater than zero"):
        Slashinfra(api_key="si_key_test.secret", timeout=0)
    with pytest.raises(ValueError, match="max_retries must not be negative"):
        Slashinfra(api_key="si_key_test.secret", max_retries=-1)


def case_user_supplied_http_client_is_not_closed() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=svm_payload())

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    Slashinfra(api_key="si_key_test.secret", base_url="https://api.test", http_client=http_client).close()
    assert not http_client.is_closed
    http_client.close()


def test_client(monkeypatch) -> None:
    run_modes(monkeypatch, case_headers_carry_the_api_version_and_user_agent)
    run_modes(monkeypatch, case_environment_supplies_key_project_and_base_url)
    run_modes(monkeypatch, case_project_is_sent_on_project_scoped_routes)
    run_modes(monkeypatch, case_request_escape_hatch)
    step(case_timeout_and_retries_are_validated.__name__, case_timeout_and_retries_are_validated)
    step(case_user_supplied_http_client_is_not_closed.__name__, case_user_supplied_http_client_is_not_closed)
