"""The access grants of one SVM."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, NotRequired, TypedDict, Unpack

from slashinfra import _auth, _core
from slashinfra._errors import SlashinfraError
from slashinfra._svm_types import Grant


class GrantFields(TypedDict):
    args: NotRequired[list[str]]
    methods: list[str]
    paths: list[str]


if TYPE_CHECKING:
    from ._handle import AsyncSvm

MAX_GRANT_TTL_S = 900


class AsyncSvmGrants:
    """The access grants of one SVM, for AsyncSvm.

    A grant is an exchanged access token narrowed by `authorization_details`
    to the methods, paths and arguments it admits; it lives for its `ttl`, or for up to one hour without one.

    Example:
        >>> grant = await vm.grants.create(methods=["GET"], paths=["/home/user/**"])
        >>> grant.url.startswith("https://")
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def create(
        self,
        *,
        ttl: float | None = None,
        **fields: Unpack[GrantFields],
    ) -> Grant:
        """Mint a scoped grant for the SVM; without `ttl` it lives for up to one hour.

        Args:
            ttl: The life of the grant in seconds, at most 900; a longer one raises
                `SlashinfraError` with code `invalid_ttl` before any request.
            **fields: The grant scope: `methods`, `paths` and the optional `args`.

        Returns:
            The grant URL, its exchanged token and its expiry.

        Example:
            >>> grant = await vm.grants.create(methods=["GET"], paths=["/home/user/out/**"])
            >>> grant.expires_at > 0
            True
        """
        ttl_s = _ttl_seconds(ttl)
        origin = self._svm.url
        token = await self._svm._client._auth.exchange(origin, _details(origin, fields), ttl_s)
        return _grant_of(origin, token)

    async def revoke(self, grant: Grant) -> None:
        """Revoke a grant's token at the authorization server (RFC 7009).

        Revoking a grant leaves every other grant of the SVM working; its token
        answers 401 at its next request.

        Args:
            grant: One grant returned by `create` or `terminal`.

        Example:
            >>> grant = await vm.grants.create(methods=["GET"], paths=["/home/user/**"])
            >>> await vm.grants.revoke(grant)
        """
        await self._svm._client._auth.revoke(grant.token)

    async def terminal(self, *, ttl: float | None = None) -> Grant:
        """Mint a grant for attach (`GET /bin/terminal`) only, for an embedded end-user terminal.

        The gate pins a grant's `arg` values, not the `name` query of `/bin/terminal`, so
        this grant admits attach to any terminal of this SVM; it still cannot run `exec`
        or read files.

        Args:
            ttl: The life of the grant in seconds, at most 900.

        Returns:
            The grant URL, its exchanged token and its expiry.

        Example:
            >>> (await vm.grants.terminal(ttl=900)).url.startswith("https://")
            True
        """
        return await self.create(methods=["GET"], paths=["/bin/terminal"], ttl=ttl)


def _ttl_seconds(ttl: float | None) -> int | None:
    if ttl is None:
        return None
    if not math.isfinite(ttl) or ttl <= 0:
        raise ValueError("ttl must be a positive number of seconds.")  # noqa: TRY003 - public error copy
    seconds = _core.whole_seconds(ttl)
    if seconds > MAX_GRANT_TTL_S:
        raise SlashinfraError(0, "invalid_ttl", "A grant lives at most 15 minutes.")
    return seconds


def _details(origin: str, fields: Mapping[str, object]) -> list[dict[str, object]]:
    detail: dict[str, object] = {
        "type": "si_svm",
        "locations": [origin],
        "actions": fields["methods"],
        "paths": fields["paths"],
    }
    args = fields.get("args")
    if args is not None:
        detail["args"] = args
    return [detail]


def _grant_of(origin: str, token: _auth.Token) -> Grant:
    return Grant(
        url=f"{origin}/?si_access={token.access_token}",
        token=token.access_token,
        expires_at=token.expires_at_ms,
    )
