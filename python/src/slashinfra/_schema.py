"""Types whose generated shape predates the permissions contract; the generator replaces them after the release."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel
from typing_extensions import TypedDict

Permission = Literal[
    "svms:read",
    "svms:write",
    "svms:exec",
    "svms:delete",
    "messages:send",
    "snapshots:read",
    "snapshots:write",
    "secrets:read",
    "secrets:write",
    "profiles:read",
    "profiles:write",
    "schedules:read",
    "schedules:write",
    "databases:read",
    "databases:write",
    "projects:read",
    "projects:write",
    "access_rules:write",
    "keys:write",
    "ssh_keys:write",
    "connections:write",
    "usage:read",
    "audit:read",
    "infrastructure:write",
]


class AccessRule(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: Annotated[
        dict[str, str],
        Field(
            alias="from",
            description=(
                "A selector matches an SVM when every key/value is among its user labels; "
                "`{}` matches every SVM of the project."
            ),
        ),
    ]
    to: Annotated[
        dict[str, str],
        Field(
            description=(
                "A selector matches an SVM when every key/value is among its user labels; "
                "`{}` matches every SVM of the project."
            )
        ),
    ]
    permissions: Annotated[list[Permission], Field(description="The permissions the rule grants.")]


class AccessRules(BaseModel):
    rules: Annotated[list[AccessRule], Field(description="The rules of the project.")]


class AccessRulesSet(BaseModel):
    rules: Annotated[list[AccessRule], Field(description="The rules that replace the stored list whole, at most 64.")]


AccessRuleFields = TypedDict(
    "AccessRuleFields",
    {"from": dict[str, str], "to": dict[str, str], "permissions": list[Permission]},
)


class AccessRulesSetFields(TypedDict):
    rules: list[AccessRuleFields]


class Key(BaseModel):
    expires_at: str | None
    id: str
    name: str


class KeyWhoami(BaseModel):
    key: Key
    org: str
    permissions: list[Permission]


class PersonWhoami(BaseModel):
    email: str
    org: str
    org_name: str
    role: Literal["viewer", "member", "admin", "owner"]


class SvmWhoami(BaseModel):
    svm: dict[str, object]


class Whoami(RootModel[KeyWhoami | PersonWhoami | SvmWhoami]):
    root: KeyWhoami | PersonWhoami | SvmWhoami
