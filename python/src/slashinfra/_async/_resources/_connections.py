"""The connections of the organization, such as GitHub."""

from __future__ import annotations

import builtins
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models
from slashinfra._errors import NotFoundError
from slashinfra._wait import AsyncSleep

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._async._client import AsyncSlashinfra
    from slashinfra._async._project._types import ConnectionCreateFields

_POLL_S = 1.0


class AsyncConnections:
    """The connections of a project, for AsyncSlashinfra.

    Example:
        >>> connection = await si.connections.create(provider="github")
        >>> connection.authorize_url.startswith("https://")
        True
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(
        self,
        *,
        project: str | None = None,
        provider: str | None = None,
    ) -> builtins.list[_models.Connection]:
        """Return the connections of a project, newest first.

        Args:
            project: The project id or name; the client's project when omitted.
            provider: Keep only the connections of this provider id.

        Returns:
            The connections, without any token.

        Example:
            >>> [connection.provider for connection in await si.connections.list()]
            ['github']
        """
        return _parse_connection_list(await self._client._send(_list_spec(self._client._config, project, provider)))

    async def providers(self) -> builtins.list[_models.ConnectionProvider]:
        """Return the providers that this deployment offers.

        Returns:
            The providers, without client ids or secrets.

        Example:
            >>> [provider.id for provider in await si.connections.providers()]
            ['github']
        """
        return _parse_connection_providers(
            await self._client._send(_core.api_spec(self._client._config, "GET", "/connection-providers"))
        )

    async def create(
        self,
        **fields: Unpack[ConnectionCreateFields],
    ) -> _models.ConnectionAuthorization | _models.ConnectionTailscaleAuthorization | _models.Connection:
        """Start connecting an account of a provider, or add a pasted connection.

        Args:
            **fields: The create fields, such as `provider` or an `api_key`
                connection's `key` and `hosts`.

        Returns:
            The authorization URL, Tailscale setup, or created connection.

        Example:
            >>> created = await si.connections.create(
            ...     provider="api_key", name="billing", hosts=["api.example.com"], key="sk_test"
            ... )
            >>> created.provider
            'token'
        """
        return _parse_connection_create(await self._client._send(_create_spec(self._client._config, fields)))

    async def get(self, id: str, *, project: str | None = None) -> _models.ConnectionDetail:
        """Return one connection with the rules that attach it to an SVM.

        Args:
            id: The connection id or its name in the project.
            project: The project id or name; the client's project when omitted.

        Returns:
            The connection detail.

        Example:
            >>> (await si.connections.get("conn_6f1c0f0e8a")).provider
            'github'
        """
        return _parse_connection_detail(await self._client._send(_get_spec(self._client._config, id, project)))

    async def update(
        self,
        ref: str,
        *,
        project: str | None = None,
        **fields: Unpack[_fields.ConnectionUpdate],
    ) -> _models.Connection:
        """Change the name of a connection, or replace its OAuth client secret.

        Args:
            ref: The connection id or its name in the project.
            project: The project id or name; the client's project when omitted.
            **fields: The new `name` or `client_secret`.

        Returns:
            The changed connection.

        Example:
            >>> (await si.connections.update("github", name="work-github")).name
            'work-github'
        """
        return _parse_connection(await self._client._send(_update_spec(self._client._config, ref, project, fields)))

    async def attach(
        self,
        ref: str,
        *,
        svms: builtins.list[str] | None = None,
        labels: Mapping[str, str] | None = None,
        cursor: str | None = None,
        project: str | None = None,
    ) -> _models.ConnectionAttachAnswer:
        """Attach one connection to up to 100 SVMs, named or selected by labels.

        Each SVM is changed on its own: check failed.

        Args:
            ref: The connection id or its name in the project.
            svms: 1 to 100 SVM names or ids.
            labels: 1 to 32 labels that every SVM must carry.
            cursor: The `next_cursor` of the previous label page.
            project: The project id or name; the client's project when omitted.

        Returns:
            The SVMs that changed and the failures.

        Example:
            >>> page = await si.connections.attach("sentry", labels={"role": "agent"})
            >>> [svm.name for svm in page.attached]
            ['api']
        """
        return _parse_connection_attach(
            await self._client._send(
                _attachment_spec(self._client._config, ref, "attach", svms, labels, cursor, project)
            )
        )

    async def detach(
        self,
        ref: str,
        *,
        svms: builtins.list[str] | None = None,
        labels: Mapping[str, str] | None = None,
        cursor: str | None = None,
        project: str | None = None,
    ) -> _models.ConnectionDetachAnswer:
        """Detach one connection from up to 100 SVMs, named or selected by labels.

        Each SVM is changed on its own: check failed.

        Args:
            ref: The connection id or its name in the project.
            svms: 1 to 100 SVM names or ids.
            labels: 1 to 32 labels that every SVM must carry.
            cursor: The `next_cursor` of the previous label page.
            project: The project id or name; the client's project when omitted.

        Returns:
            The SVMs that changed and the failures.

        Example:
            >>> page = await si.connections.detach("sentry", svms=["api"])
            >>> [svm.name for svm in page.detached]
            ['api']
        """
        return _parse_connection_detach(
            await self._client._send(
                _attachment_spec(self._client._config, ref, "detach", svms, labels, cursor, project)
            )
        )

    async def finish(  # noqa: PLR0913 - one argument per finish field
        self,
        id: str,
        *,
        code: str | None = None,
        name: str | None = None,
        installation_id: str | None = None,
        preview: bool | None = None,
        client_id: str | None = None,
        tag: str | None = None,
    ) -> _models.Connection | _models.ConnectionFinishPreview:
        """Finish a redirect flow the callback held for the signed-in person.

        Args:
            id: The connection id that the flow started.
            code: The single-use code from the callback fragment.
            name: The connection name, unique in its project.
            installation_id: The GitHub installation to use when there are two or more.
            preview: Answer the held result without creating the connection.
            client_id: The Tailscale OAuth client id that checks the setup.
            tag: The Tailscale tag that the network connection registers.

        Returns:
            The new connection, or the held preview.

        Example:
            >>> (await si.connections.finish("conn_6f1c0f0e8a", code="...")).id
            'conn_6f1c0f0e8a'
        """
        payload = {
            "code": code,
            "name": name,
            "installation_id": installation_id,
            "preview": preview,
            "client_id": client_id,
            "tag": tag,
        }
        fields = {key: value for key, value in payload.items() if value is not None}
        return _parse_connection_finish(await self._client._send(_finish_spec(self._client._config, id, fields)))

    async def delete(self, id: str, *, project: str | None = None) -> None:
        """Delete one connection.

        Args:
            id: The connection id or its name in the project.
            project: The project id or name; the client's project when omitted.

        Example:
            >>> await si.connections.delete("conn_6f1c0f0e8a")
        """
        _core.api_checked(await self._client._send(_delete_spec(self._client._config, id, project)))

    async def reconnect(
        self, ref: str, *, project: str | None = None
    ) -> _models.ConnectionAuthorization | _models.ConnectionTailscaleAuthorization | _models.Connection:
        """Start the provider flow again for the same connection.

        Args:
            ref: The connection id or its name in the project.
            project: The project id or name; the client's project when omitted.

        Returns:
            An authorization answer or the reconnected connection.

        Example:
            >>> (await si.connections.reconnect("github")).authorize_url
            'https://github.com/login/oauth/authorize?...'
        """
        return _parse_connection_reconnected(
            await self._client._send(_reconnect_spec(self._client._config, ref, project))
        )

    async def repositories(
        self,
        ref: str,
        *,
        project: str | None = None,
    ) -> _models.ConnectionRepositoryList:
        """Return every repository that a GitHub connection reaches, the last pushed first.

        Args:
            ref: The connection id or its name in the project.
            project: The project id or name; the client's project when omitted.

        Returns:
            The repository names, and `manage_url`, the page at GitHub that changes them.

        Example:
            >>> (await si.connections.repositories("github")).repositories
        """
        return _parse_connection_repositories(
            await self._client._send(
                _core.api_spec(
                    self._client._config,
                    "GET",
                    f"/connections/{_core.quote_path(ref)}/repositories",
                    query=_core.project_query(self._client._config, project),
                )
            )
        )

    async def uses(
        self,
        ref: str,
        *,
        project: str | None = None,
        cursor: str | None = None,
    ) -> _models.ConnectionUses:
        """Return one page of the SVMs and profiles that use a connection.

        Args:
            ref: The connection id or its name in the project.
            project: The project id or name; the client's project when omitted.
            cursor: The `next_cursor` of the previous page.

        Returns:
            One page of uses.

        Example:
            >>> (await si.connections.uses("github")).next_cursor
        """
        query = _core.project_query(self._client._config, project)
        if cursor is not None:
            query.append(("cursor", cursor))
        return _parse_connection_uses(
            await self._client._send(
                _core.api_spec(
                    self._client._config,
                    "GET",
                    f"/connections/{_core.quote_path(ref)}/uses",
                    query=query,
                )
            )
        )

    async def wait(self, id: str, timeout: float) -> _models.ConnectionDetail:
        """Wait until the redirect flow of a connection finishes.

        Args:
            id: The connection id that the flow started.
            timeout: The longest wait in seconds.

        Returns:
            The finished connection detail.

        Raises:
            TimeoutError: The deadline passed while the connection was not finished.

        Example:
            >>> (await si.connections.wait("conn_6f1c0f0e8a", 120)).account
            'acme'
        """
        if timeout <= 0:
            raise TimeoutError(f"connection {id} did not finish within {timeout:g} s")  # noqa: TRY003 - public error copy
        deadline = time.monotonic() + timeout
        while True:
            try:
                return await self.get(id)
            except NotFoundError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(  # noqa: TRY003 - public error copy
                        f"connection {id} did not finish within {timeout:g} s"
                    ) from None
                await AsyncSleep(min(_POLL_S, remaining))


def _list_spec(config: _core.Config, project: str | None, provider: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    if provider is not None:
        query.append(("provider", provider))
    return _core.api_spec(config, "GET", "/connections", query=query)


def _create_spec(config: _core.Config, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.ConnectionCreate.model_validate(_core.with_project(dict(fields), config))
    return _core.api_spec(config, "POST", "/connections", body=body)


def _get_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "GET", f"/connections/{_core.quote_path(ref)}", query=query)


def _update_spec(
    config: _core.Config, ref: str, project: str | None, fields: Mapping[str, object]
) -> _core.RequestSpec:
    body = _models.ConnectionUpdate.model_validate(dict(fields))
    query = _core.project_query(config, project)
    return _core.api_spec(config, "PATCH", f"/connections/{_core.quote_path(ref)}", query=query, body=body)


def _finish_spec(config: _core.Config, id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.ConnectionFinishBody.model_validate(dict(fields))
    return _core.api_spec(config, "POST", f"/connections/{_core.quote_path(id)}/finish", body=body)


def _delete_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "DELETE", f"/connections/{_core.quote_path(ref)}", query=query)


def _reconnect_spec(config: _core.Config, ref: str, project: str | None) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    return _core.api_spec(config, "POST", f"/connections/{_core.quote_path(ref)}/reconnect", query=query)


def _parse_connection_list(response: httpx.Response) -> builtins.list[_models.Connection]:
    return _core.api_model_list(response, _models.Connection)


def _parse_connection_providers(response: httpx.Response) -> builtins.list[_models.ConnectionProvider]:
    return _core.api_model_list(response, _models.ConnectionProvider)


def _parse_connection(response: httpx.Response) -> _models.Connection:
    return _core.api_model(response, _models.Connection)


def _parse_connection_create(
    response: httpx.Response,
) -> _models.ConnectionAuthorization | _models.ConnectionTailscaleAuthorization | _models.Connection:
    data = _core.response_json(response)
    if isinstance(data, dict) and "authorize_url" in data:
        return _core.validate_model(_models.ConnectionAuthorization, data)
    if isinstance(data, dict) and "setup" in data:
        return _core.validate_model(_models.ConnectionTailscaleAuthorization, data)
    return _core.validate_model(_models.Connection, data)


def _attachment_spec(  # noqa: PLR0913, PLR0917 - one argument per request field
    config: _core.Config,
    ref: str,
    action: str,
    svms: builtins.list[str] | None,
    labels: Mapping[str, str] | None,
    cursor: str | None,
    project: str | None,
) -> _core.RequestSpec:
    query = _core.project_query(config, project)
    body: dict[str, object] = {}
    if svms is not None:
        body["svms"] = list(svms)
    if labels is not None:
        body["labels"] = dict(labels)
    if cursor is not None:
        body["cursor"] = cursor
    return _core.api_spec(
        config,
        "POST",
        f"/connections/{_core.quote_path(ref)}/{action}",
        query=query,
        body=body,
    )


def _parse_connection_attach(response: httpx.Response) -> _models.ConnectionAttachAnswer:
    return _core.api_model(response, _models.ConnectionAttachAnswer)


def _parse_connection_detach(response: httpx.Response) -> _models.ConnectionDetachAnswer:
    return _core.api_model(response, _models.ConnectionDetachAnswer)


def _parse_connection_detail(response: httpx.Response) -> _models.ConnectionDetail:
    return _core.api_model(response, _models.ConnectionDetail)


def _parse_connection_finish(response: httpx.Response) -> _models.Connection | _models.ConnectionFinishPreview:
    return _core.api_model(response, _models.ConnectionFinishAnswer).root


def _parse_connection_reconnected(
    response: httpx.Response,
) -> _models.ConnectionAuthorization | _models.ConnectionTailscaleAuthorization | _models.Connection:
    return _core.api_model(response, _models.ConnectionReconnected).root


def _parse_connection_repositories(response: httpx.Response) -> _models.ConnectionRepositoryList:
    return _core.api_model(response, _models.ConnectionRepositoryList)


def _parse_connection_uses(response: httpx.Response) -> _models.ConnectionUses:
    return _core.api_model(response, _models.ConnectionUses)
