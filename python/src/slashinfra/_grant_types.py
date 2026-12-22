"""The public request model of `vm.grants.create`."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, Field


class GrantCreate(BaseModel):
    """The scope of an SVM API grant."""

    args: Annotated[
        list[str] | None,
        Field(
            description=(
                "The exact `arg` values that a request must carry, in order; a request with other "
                "arguments is refused, and omitting it leaves the arguments open."
            ),
            examples=[["--release"]],
            max_length=64,
        ),
    ] = None
    methods: Annotated[
        list[str],
        Field(
            description="The methods of the scope; a request with another method is refused before it reaches the SVM.",
            examples=[["GET", "HEAD"]],
            max_length=16,
        ),
    ]
    paths: Annotated[
        list[str],
        Field(description="The path globs of the scope.", examples=[["/home/user/out/**"]], max_length=32),
    ]
    ttl_s: Annotated[
        float | None,
        Field(description="The life of the grant in seconds; at most 900.", examples=[900]),
    ] = None


def _parse_grant(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError(  # noqa: TRY003 - the message is the public error contract
            "from_grant needs a grant URL, https://<id>.<domain>/?si_access=<jwt>"
        )
    values = parse_qs(parts.query).get("si_access")
    if not values or not values[0]:
        raise ValueError(  # noqa: TRY003 - the message is the public error contract
            "The grant URL has no si_access token."
        )
    token = values[0]
    if token.startswith("si_"):
        raise ValueError(  # noqa: TRY003 - the message is the public error contract
            "The grant handle takes a grant, not an si_ API key; pass the url of a Grant."
        )
    return f"{parts.scheme}://{parts.netloc}", token
