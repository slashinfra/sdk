"""The calling SVM itself, addressed by its own key."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models

if TYPE_CHECKING:
    from slashinfra import _fields
    from slashinfra._client import AsyncSlashinfra, Slashinfra


class SelfMessages:
    """The inbox messages of the calling SVM, addressed by its own key.

    Example:
        >>> [message.subject for message in si.self.messages.list().messages]
        ['Nightly backup']
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client

    def list(self, *, all: bool | None = None, limit: int | None = None) -> _models.MessageList:
        """Return one page of the messages of the calling SVM.

        Args:
            all: Also list acknowledged messages; only new ones by default.
            limit: The messages of this page, 1 to 200.

        Returns:
            The message summaries.

        Example:
            >>> si.self.messages.list(limit=10).messages[0].channel
            'email'
        """
        return _parse_message_list(self._client._send(_list_spec(self._client._config, all=all, limit=limit)))

    def get(self, id: str) -> _models.Message:
        """Return one message of the calling SVM with its body.

        Args:
            id: The message id.

        Returns:
            The full message.

        Example:
            >>> si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA").subject
            'Nightly backup'
        """
        return _parse_message(self._client._send(_get_spec(self._client._config, id)))

    def ack(self, id: str) -> None:
        """Acknowledge one message of the calling SVM.

        Args:
            id: The message id.

        Example:
            >>> si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        _core.api_checked(self._client._send(_ack_spec(self._client._config, id)))

    def attachment(self, id: str, index: int) -> bytes:
        """Return the bytes of one attachment of a message.

        Args:
            id: The message id.
            index: The attachment index, as listed on the message.

        Returns:
            The bytes of the attachment.

        Example:
            >>> si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0)[:4]
            b'\\x89PNG'
        """
        return _parse_bytes(self._client._send(_attachment_spec(self._client._config, id, index)))

    def raw(self, id: str) -> bytes:
        """Return the stored raw object of a message.

        Args:
            id: The message id.

        Returns:
            The raw bytes: `message/rfc822` for email, JSON for Telegram and SVM messages.

        Example:
            >>> si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA")[:20]
            b'From: sender@example.com'
        """
        return _parse_bytes(self._client._send(_raw_spec(self._client._config, id)))

    def reply(self, id: str, **fields: Unpack[_fields.MessageReply]) -> None:
        """Reply to one Telegram message of the calling SVM.

        Args:
            id: The message id.
            **fields: The reply fields, such as `text`.

        Example:
            >>> si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
        """
        _core.api_checked(self._client._send(_reply_spec(self._client._config, id, fields)))


class AsyncSelfMessages:
    """The inbox messages of the calling SVM, for AsyncSlashinfra.

    Example:
        >>> [message.subject for message in (await si.self.messages.list()).messages]
        ['Nightly backup']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client

    async def list(self, *, all: bool | None = None, limit: int | None = None) -> _models.MessageList:
        """Return one page of the messages of the calling SVM.

        Args:
            all: Also list acknowledged messages; only new ones by default.
            limit: The messages of this page, 1 to 200.

        Returns:
            The message summaries.

        Example:
            >>> (await si.self.messages.list(limit=10)).messages[0].channel
            'email'
        """
        return _parse_message_list(await self._client._send(_list_spec(self._client._config, all=all, limit=limit)))

    async def get(self, id: str) -> _models.Message:
        """Return one message of the calling SVM with its body.

        Args:
            id: The message id.

        Returns:
            The full message.

        Example:
            >>> (await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA")).subject
            'Nightly backup'
        """
        return _parse_message(await self._client._send(_get_spec(self._client._config, id)))

    async def ack(self, id: str) -> None:
        """Acknowledge one message of the calling SVM.

        Args:
            id: The message id.

        Example:
            >>> await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        _core.api_checked(await self._client._send(_ack_spec(self._client._config, id)))

    async def attachment(self, id: str, index: int) -> bytes:
        """Return the bytes of one attachment of a message.

        Args:
            id: The message id.
            index: The attachment index, as listed on the message.

        Returns:
            The bytes of the attachment.

        Example:
            >>> (await si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0))[:4]
            b'\\x89PNG'
        """
        return _parse_bytes(await self._client._send(_attachment_spec(self._client._config, id, index)))

    async def raw(self, id: str) -> bytes:
        """Return the stored raw object of a message.

        Args:
            id: The message id.

        Returns:
            The raw bytes: `message/rfc822` for email, JSON for Telegram and SVM messages.

        Example:
            >>> (await si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA"))[:20]
            b'From: sender@example.com'
        """
        return _parse_bytes(await self._client._send(_raw_spec(self._client._config, id)))

    async def reply(self, id: str, **fields: Unpack[_fields.MessageReply]) -> None:
        """Reply to one Telegram message of the calling SVM.

        Args:
            id: The message id.
            **fields: The reply fields, such as `text`.

        Example:
            >>> await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
        """
        _core.api_checked(await self._client._send(_reply_spec(self._client._config, id, fields)))


class SelfResource:
    """The calling SVM itself, addressed by its own key.

    Example:
        >>> si.self.messages.list().messages
        []
    """

    def __init__(self, client: Slashinfra) -> None:
        self.messages = SelfMessages(client)


class AsyncSelfResource:
    """The calling SVM itself, for AsyncSlashinfra.

    Example:
        >>> (await si.self.messages.list()).messages
        []
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self.messages = AsyncSelfMessages(client)


def _messages_path(id: str | None = None) -> str:
    path = "/svms/self/messages"
    return path if id is None else f"{path}/{_core.quote_path(id)}"


def _list_spec(config: _core.Config, *, all: bool | None, limit: int | None) -> _core.RequestSpec:
    query: list[tuple[str, str]] = []
    if all is not None:
        query.append(("all", "true" if all else "false"))
    if limit is not None:
        query.append(("limit", str(limit)))
    return _core.api_spec(config, "GET", _messages_path(), query=query)


def _get_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", _messages_path(id))


def _ack_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "POST", f"{_messages_path(id)}/ack")


def _attachment_spec(config: _core.Config, id: str, index: int) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", f"{_messages_path(id)}/attachments/{index}")


def _raw_spec(config: _core.Config, id: str) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", f"{_messages_path(id)}/raw")


def _reply_spec(config: _core.Config, id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.MessageReply.model_validate(dict(fields))
    return _core.api_spec(config, "POST", f"{_messages_path(id)}/reply", body=body)


def _parse_message_list(response: httpx.Response) -> _models.MessageList:
    return _core.api_model(response, _models.MessageList)


def _parse_message(response: httpx.Response) -> _models.Message:
    return _core.api_model(response, _models.Message)


def _parse_bytes(response: httpx.Response) -> bytes:
    return _core.api_checked(response).content
