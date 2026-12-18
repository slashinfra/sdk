"""The calling SVM itself, addressed by its own key."""

from __future__ import annotations

from typing import TYPE_CHECKING, Unpack

import httpx

from slashinfra import _core, _models
from slashinfra._mailbox import AsyncMailbox, Mailbox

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
        self._mailbox = Mailbox(client._config, client._send, "self", project=False)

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
        return self._mailbox.list(all=all, limit=limit)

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
        return self._mailbox.get(id)

    def ack(self, id: str) -> None:
        """Acknowledge one message of the calling SVM.

        Args:
            id: The message id.

        Example:
            >>> si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        self._mailbox.ack(id)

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
        return self._mailbox.attachment(id, index)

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
        return self._mailbox.raw(id)

    def reply(self, id: str, **fields: Unpack[_fields.MessageReply]) -> None:
        """Reply to one Telegram message of the calling SVM.

        Args:
            id: The message id.
            **fields: The reply fields, such as `text`.

        Example:
            >>> si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
        """
        self._mailbox.reply(id, fields)


class AsyncSelfMessages:
    """The inbox messages of the calling SVM, for AsyncSlashinfra.

    Example:
        >>> [message.subject for message in (await si.self.messages.list()).messages]
        ['Nightly backup']
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._mailbox = AsyncMailbox(client._config, client._send, "self", project=False)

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
        return await self._mailbox.list(all=all, limit=limit)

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
        return await self._mailbox.get(id)

    async def ack(self, id: str) -> None:
        """Acknowledge one message of the calling SVM.

        Args:
            id: The message id.

        Example:
            >>> await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
        """
        await self._mailbox.ack(id)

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
        return await self._mailbox.attachment(id, index)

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
        return await self._mailbox.raw(id)

    async def reply(self, id: str, **fields: Unpack[_fields.MessageReply]) -> None:
        """Reply to one Telegram message of the calling SVM.

        Args:
            id: The message id.
            **fields: The reply fields, such as `text`.

        Example:
            >>> await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
        """
        await self._mailbox.reply(id, fields)


class SelfResource:
    """The calling SVM itself, addressed by its own key.

    Example:
        >>> si.self.messages.list().messages
        []
    """

    def __init__(self, client: Slashinfra) -> None:
        self._client = client
        self.messages = SelfMessages(client)

    def get(self) -> _models.SvmDetail:
        """Return the calling SVM with its inbox, ports and permissions.

        Returns:
            The SVM with its inbox, ports and permissions.

        Example:
            >>> si.self.get().host
            '6f1c0f0e8a.slashinfra.dev'
        """
        return _parse_svm_detail(self._client._send(_self_get_spec(self._client._config)))


class AsyncSelfResource:
    """The calling SVM itself, for AsyncSlashinfra.

    Example:
        >>> (await si.self.messages.list()).messages
        []
    """

    def __init__(self, client: AsyncSlashinfra) -> None:
        self._client = client
        self.messages = AsyncSelfMessages(client)

    async def get(self) -> _models.SvmDetail:
        """Return the calling SVM with its inbox, ports and permissions.

        Returns:
            The SVM with its inbox, ports and permissions.

        Example:
            >>> (await si.self.get()).host
            '6f1c0f0e8a.slashinfra.dev'
        """
        return _parse_svm_detail(await self._client._send(_self_get_spec(self._client._config)))


def _self_get_spec(config: _core.Config) -> _core.RequestSpec:
    return _core.api_spec(config, "GET", "/svms/self")


def _parse_svm_detail(response: httpx.Response) -> _models.SvmDetail:
    return _core.api_model(response, _models.SvmDetail)
