"""The create and update fields of the project-fixed views."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, NotRequired

from typing_extensions import TypedDict

if TYPE_CHECKING:
    from slashinfra import _fields

ToolsetName = Literal["node", "python", "go", "rust", "java", "docker", "browser", "desktop", "editors", "agents"]


class SvmCreateFields(TypedDict, closed=True):
    compute_mode: NotRequired[Literal["shared", "dedicated"]]
    concurrency: NotRequired[float]
    connections: NotRequired[list[_fields.ConnectionAttachment]]
    egress: NotRequired[_fields.Egress4]
    env: NotRequired[dict[str, str]]
    exec: NotRequired[_fields.SvmCreateExec]
    fork_of: NotRequired[str]
    inbox: NotRequired[_fields.Inbox5]
    labels: NotRequired[dict[str, str]]
    memory_mib: NotRequired[Literal[2048, 4096, 8192, 16384]]
    name: NotRequired[str]
    profile_id: NotRequired[str]
    readiness: NotRequired[_fields.Readiness | None]
    region: NotRequired[str]
    secret_injections: NotRequired[list[_fields.SecretInjection5]]
    sleep: NotRequired[_fields.SleepSet]
    snapshot: NotRequired[str]
    ssh_keys: NotRequired[list[str] | Literal["all"]]
    toolsets: NotRequired[list[ToolsetName] | Literal["full"] | Literal["minimal"]]


class ProfileCreateFields(TypedDict):
    concurrency: NotRequired[float]
    connections: NotRequired[list[_fields.ConnectionAttachment]]
    default: NotRequired[bool]
    egress: NotRequired[_fields.Egress1]
    env: NotRequired[dict[str, str]]
    from_svm: NotRequired[str]
    inbox: NotRequired[_fields.Inbox2]
    labels: NotRequired[dict[str, str]]
    name: str
    readiness: NotRequired[_fields.Readiness | None]
    secret_injections: NotRequired[list[_fields.SecretInjection2]]
    sleep: NotRequired[_fields.SleepSet]
    toolsets: NotRequired[list[ToolsetName] | None]


class ProfileUpdateFields(TypedDict):
    concurrency: NotRequired[float]
    connections: NotRequired[list[_fields.ConnectionAttachment]]
    egress: NotRequired[_fields.Egress1]
    env: NotRequired[dict[str, str]]
    inbox: NotRequired[_fields.Inbox2]
    labels: NotRequired[dict[str, str]]
    name: NotRequired[str]
    readiness: NotRequired[_fields.Readiness | None]
    secret_injections: NotRequired[list[_fields.SecretInjection2]]
    sleep: NotRequired[_fields.SleepSet]
    toolsets: NotRequired[list[ToolsetName] | None]


class SecretCreateFields(TypedDict):
    description: NotRequired[str | None]
    name: str
    value: str


class ProjectConnectionCreateFields(TypedDict):
    auth: NotRequired[Literal["basic", "ecr", "gcp"]]
    authorize_url: NotRequired[str]
    client_id: NotRequired[str]
    client_secret: NotRequired[str]
    env: NotRequired[dict[str, str]]
    header: NotRequired[str]
    host: NotRequired[str]
    hosts: NotRequired[list[str]]
    install: NotRequired[bool]
    issuer: NotRequired[str]
    key: NotRequired[str]
    name: NotRequired[str]
    prefix: NotRequired[str]
    provider: str
    role_arn: NotRequired[str]
    scopes: NotRequired[list[str]]
    send_as: NotRequired[_fields.ConnectionApiKeySendAs]
    service: NotRequired[str]
    tag: NotRequired[str]
    token: NotRequired[str]
    token_url: NotRequired[str]
    url: NotRequired[str]
    username: NotRequired[str]


class ConnectionCreateFields(ProjectConnectionCreateFields):
    project: NotRequired[str]
