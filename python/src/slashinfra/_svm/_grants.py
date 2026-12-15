"""The access grants of one SVM."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, NotRequired, TypedDict, Unpack

from slashinfra import _auth, _core
from slashinfra._errors import SlashinfraError

from ._types import Grant


class GrantFields(TypedDict):
    args: NotRequired[list[str]]
    methods: list[str]
    paths: list[str]


if TYPE_CHECKING:
    from ._handle import AsyncSvm, Svm

MAX_GRANT_TTL_S = 900


class SvmGrants:
    """The access grants of one SVM.

    A grant is an exchanged access token narrowed by `authorization_details`
    to the methods, paths and arguments it admits; it lives at most 15 minutes.

    Example:
        >>> grant = vm.grants.create(methods=["GET"], paths=["/home/user/**"])
        >>> grant.url.startswith("https://")
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def create(
        self,
        *,
        ttl: float | None = None,
        **fields: Unpack[GrantFields],
    ) -> Grant:
        """Mint a scoped grant for the SVM, for at most 15 minutes.

        Args:
            ttl: The life of the grant in seconds, at most 900; a longer one raises
                `SlashinfraError` with code `invalid_ttl` before any request.
            **fields: The grant scope: `methods`, `paths` and the optional `args`.

        Returns:
            The grant URL, its exchanged token and its expiry.

        Example:
            >>> vm.grants.create(methods=["GET"], paths=["/home/user/out/**"], ttl=900).expires_at > 0
            True
        """
        _validate_ttl(ttl)
        origin = self._svm.url
        token = self._svm._client._auth.exchange(origin, _details(origin, fields))
        return _grant_of(origin, token)

    def revoke(self, grant: Grant) -> None:
        """Revoke a grant's token at the authorization server (RFC 7009).

        Revoking a grant leaves every other grant of the SVM working; its token
        answers 401 at its next request.

        Args:
            grant: One grant returned by `create` or `terminal`.

        Example:
            >>> grant = vm.grants.create(methods=["GET"], paths=["/home/user/**"])
            >>> vm.grants.revoke(grant)
        """
        self._svm._client._auth.revoke(grant.token)

    def terminal(self, *, ttl: float | None = None) -> Grant:
        """Mint a grant for attach (`GET /bin/terminal`) only, for an embedded end-user terminal.

        The gate pins a grant's `arg` values, not the `name` query of `/bin/terminal`, so
        this grant admits attach to any terminal of this SVM; it still cannot run `exec`
        or read files.

        Args:
            ttl: The life of the grant in seconds, at most 900.

        Returns:
            The grant URL, its exchanged token and its expiry.

        Example:
            >>> vm.grants.terminal(ttl=900).url.startswith("https://")
            True
        """
        return self.create(methods=["GET"], paths=["/bin/terminal"], ttl=ttl)


class AsyncSvmGrants:
    """The access grants of one SVM, for AsyncSvm.

    A grant is an exchanged access token narrowed by `authorization_details`
    to the methods, paths and arguments it admits; it lives at most 15 minutes.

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
        """Mint a scoped grant for the SVM, for at most 15 minutes.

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
        _validate_ttl(ttl)
        origin = self._svm.url
        token = await self._svm._client._auth.exchange(origin, _details(origin, fields))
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


def _validate_ttl(ttl: float | None) -> None:
    if ttl is None:
        return
    if not math.isfinite(ttl) or ttl <= 0:
        raise ValueError("ttl must be a positive number of seconds.")  # noqa: TRY003 - public error copy
    if _core.whole_seconds(ttl) > MAX_GRANT_TTL_S:
        raise SlashinfraError(0, "invalid_ttl", "A grant lives at most 15 minutes.")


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
