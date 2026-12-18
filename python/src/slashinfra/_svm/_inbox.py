"""The email inbox of one SVM, its Telegram bot and webhook, and the messages other SVMs send into it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Unpack
from urllib.parse import quote

import httpx

from slashinfra import _core, _models
from slashinfra._mailbox import AsyncMailbox, Mailbox

if TYPE_CHECKING:
    from slashinfra import _fields

    from ._handle import AsyncSvm, Svm


class SvmInboxTelegramUsers:
    """The Telegram users whose messages reach the inbox of one SVM.

    Example:
        >>> vm.inbox.telegram.users.set(allowed_users=["123456789"]).allowed_users
        ['123456789']
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def set(self, **fields: Unpack[_fields.TelegramUsersSet]) -> _models.TelegramStatus:
        """Set the Telegram users that may write to the inbox.

        Args:
            **fields: The `allowed_users` of numeric Telegram user ids.

        Returns:
            The Telegram status of the SVM.

        Example:
            >>> vm.inbox.telegram.users.set(allowed_users=["123456789"]).connected
            False
        """
        spec = _telegram_users_set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_telegram_status(self._svm._client._send(spec))


class SvmInboxTelegram:
    """The Telegram bot of one SVM.

    Example:
        >>> vm.inbox.telegram.set(bot_token="123456:ABC").bot_username
        'build_1_bot'
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm
        self.users = SvmInboxTelegramUsers(svm)

    def set(self, **fields: Unpack[_fields.TelegramConnect]) -> _models.TelegramConnected:
        """Connect a Telegram bot to the inbox.

        Args:
            **fields: The `bot_token` of the bot.

        Returns:
            The bot username and a pairing code.

        Example:
            >>> vm.inbox.telegram.set(bot_token="123456:ABC").pair_code is not None
            True
        """
        spec = _telegram_set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_telegram_connected(self._svm._client._send(spec))

    def delete(self) -> None:
        """Disconnect the Telegram bot of the inbox.

        Example:
            >>> vm.inbox.telegram.delete()
        """
        spec = _telegram_delete_spec(self._svm._client._config, self._svm.id)
        _core.api_checked(self._svm._client._send(spec))

    def pair(self) -> _models.TelegramPairCode:
        """Mint a pairing code for the Telegram bot.

        Returns:
            The code and its expiry.

        Example:
            >>> vm.inbox.telegram.pair().pair_code is not None
            True
        """
        spec = _telegram_pair_spec(self._svm._client._config, self._svm.id)
        return _parse_pair_code(self._svm._client._send(spec))


class SvmInboxWebhook:
    """The signed webhook of the inbox of one SVM.

    Example:
        >>> vm.inbox.webhook.rotate().webhook_url is not None
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm

    def rotate(self) -> _models.InboxIssued:
        """Rotate the webhook secret of the inbox.

        Returns:
            The inbox with its new secret.

        Example:
            >>> vm.inbox.webhook.rotate().webhook_secret is not None
            True
        """
        spec = _webhook_rotate_spec(self._svm._client._config, self._svm.id)
        return _parse_inbox_issued(self._svm._client._send(spec))


class SvmInbox:
    """The email inbox of one SVM and its Telegram bot and webhook.

    Example:
        >>> vm.inbox.get().address.endswith("@slashinfra.dev")
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm
        self.telegram = SvmInboxTelegram(svm)
        self.webhook = SvmInboxWebhook(svm)

    def get(self) -> _models.Inbox:
        """Return the inbox settings of the SVM.

        Returns:
            The inbox, without its webhook secret.

        Example:
            >>> vm.inbox.get().enabled
            False
        """
        spec = _inbox_get_spec(self._svm._client._config, self._svm.id)
        return _parse_inbox(self._svm._client._send(spec))

    def set(self, **fields: Unpack[_fields.InboxSet]) -> _models.InboxIssued:
        """Change the inbox settings of the SVM.

        Args:
            **fields: The settings to change, such as `enabled` or `allowed_senders`.

        Returns:
            The inbox with its webhook secret.

        Example:
            >>> vm.inbox.set(enabled=True).enabled
            True
        """
        spec = _inbox_set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_inbox_issued(self._svm._client._send(spec))


class SvmMessages:
    """The messages that other SVMs send into the inbox of one SVM.

    Example:
        >>> sent = vm.messages.send(subject="deploy", text="v1 is live")
        >>> sent.id is not None
        True
    """

    def __init__(self, svm: Svm) -> None:
        self._svm = svm
        self._mailbox = Mailbox(svm._client._config, svm._client._send, svm.id, project=True)

    def list(self, *, all: bool | None = None, limit: int | None = None) -> _models.MessageList:
        """Return one page of the messages of the SVM.

        Args:
            all: Also list acknowledged messages; only new ones by default.
            limit: The messages of this page, 1 to 200.

        Returns:
            The message summaries.

        Example:
            >>> vm.messages.list(limit=10).messages[0].channel
            'email'
        """
        return self._mailbox.list(all=all, limit=limit)

    def get(self, id: str) -> _models.Message:
        """Return one message of the SVM with its body.

        Args:
            id: The message id.

        Returns:
            The full message.

        Example:
            >>> vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA").subject
            'Nightly backup'
        """
        return self._mailbox.get(id)

    def ack(self, id: str) -> None:
        """Acknowledge one message of the SVM.

        Args:
            id: The message id.

        Example:
            >>> vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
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
            >>> vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0)[:4]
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
            >>> vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA")[:20]
            b'From: sender@example.com'
        """
        return self._mailbox.raw(id)

    def reply(self, id: str, **fields: Unpack[_fields.MessageReply]) -> None:
        """Reply to one Telegram message of the SVM.

        Args:
            id: The message id.
            **fields: The reply fields, such as `text`.

        Example:
            >>> vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
        """
        self._mailbox.reply(id, fields)

    def send(self, **fields: Unpack[_fields.MessageSend]) -> _models.MessageSent:
        """Send a message to the inbox of the SVM.

        Args:
            **fields: The message fields, such as `subject` and `text`.

        Returns:
            The id of the sent message.

        Example:
            >>> vm.messages.send(text="hello").id is not None
            True
        """
        spec = _message_send_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_message_sent(self._svm._client._send(spec))


class AsyncSvmInboxTelegramUsers:
    """The Telegram users of one SVM, for AsyncSvm.

    Example:
        >>> (await vm.inbox.telegram.users.set(allowed_users=["123456789"])).allowed_users
        ['123456789']
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def set(self, **fields: Unpack[_fields.TelegramUsersSet]) -> _models.TelegramStatus:
        """Set the Telegram users that may write to the inbox.

        Args:
            **fields: The `allowed_users` of numeric Telegram user ids.

        Returns:
            The Telegram status of the SVM.

        Example:
            >>> (await vm.inbox.telegram.users.set(allowed_users=["123456789"])).connected
            False
        """
        spec = _telegram_users_set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_telegram_status(await self._svm._client._send(spec))


class AsyncSvmInboxTelegram:
    """The Telegram bot of one SVM, for AsyncSvm.

    Example:
        >>> (await vm.inbox.telegram.set(bot_token="123456:ABC")).bot_username
        'build_1_bot'
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm
        self.users = AsyncSvmInboxTelegramUsers(svm)

    async def set(self, **fields: Unpack[_fields.TelegramConnect]) -> _models.TelegramConnected:
        """Connect a Telegram bot to the inbox.

        Args:
            **fields: The `bot_token` of the bot.

        Returns:
            The bot username and a pairing code.

        Example:
            >>> (await vm.inbox.telegram.set(bot_token="123456:ABC")).pair_code is not None
            True
        """
        spec = _telegram_set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_telegram_connected(await self._svm._client._send(spec))

    async def delete(self) -> None:
        """Disconnect the Telegram bot of the inbox.

        Example:
            >>> await vm.inbox.telegram.delete()
        """
        spec = _telegram_delete_spec(self._svm._client._config, self._svm.id)
        _core.api_checked(await self._svm._client._send(spec))

    async def pair(self) -> _models.TelegramPairCode:
        """Mint a pairing code for the Telegram bot.

        Returns:
            The code and its expiry.

        Example:
            >>> (await vm.inbox.telegram.pair()).pair_code is not None
            True
        """
        spec = _telegram_pair_spec(self._svm._client._config, self._svm.id)
        return _parse_pair_code(await self._svm._client._send(spec))


class AsyncSvmInboxWebhook:
    """The signed webhook of one SVM, for AsyncSvm.

    Example:
        >>> (await vm.inbox.webhook.rotate()).webhook_url is not None
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm

    async def rotate(self) -> _models.InboxIssued:
        """Rotate the webhook secret of the inbox.

        Returns:
            The inbox with its new secret.

        Example:
            >>> (await vm.inbox.webhook.rotate()).webhook_secret is not None
            True
        """
        spec = _webhook_rotate_spec(self._svm._client._config, self._svm.id)
        return _parse_inbox_issued(await self._svm._client._send(spec))


class AsyncSvmInbox:
    """The email inbox of one SVM, for AsyncSvm.

    Example:
        >>> (await vm.inbox.get()).address.endswith("@slashinfra.dev")
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm
        self.telegram = AsyncSvmInboxTelegram(svm)
        self.webhook = AsyncSvmInboxWebhook(svm)

    async def get(self) -> _models.Inbox:
        """Return the inbox settings of the SVM.

        Returns:
            The inbox, without its webhook secret.

        Example:
            >>> (await vm.inbox.get()).enabled
            False
        """
        spec = _inbox_get_spec(self._svm._client._config, self._svm.id)
        return _parse_inbox(await self._svm._client._send(spec))

    async def set(self, **fields: Unpack[_fields.InboxSet]) -> _models.InboxIssued:
        """Change the inbox settings of the SVM.

        Args:
            **fields: The settings to change, such as `enabled` or `allowed_senders`.

        Returns:
            The inbox with its webhook secret.

        Example:
            >>> (await vm.inbox.set(enabled=True)).enabled
            True
        """
        spec = _inbox_set_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_inbox_issued(await self._svm._client._send(spec))


class AsyncSvmMessages:
    """The messages other SVMs send to one SVM, for AsyncSvm.

    Example:
        >>> sent = await vm.messages.send(subject="deploy", text="v1 is live")
        >>> sent.id is not None
        True
    """

    def __init__(self, svm: AsyncSvm) -> None:
        self._svm = svm
        self._mailbox = AsyncMailbox(svm._client._config, svm._client._send, svm.id, project=True)

    async def list(self, *, all: bool | None = None, limit: int | None = None) -> _models.MessageList:
        """Return one page of the messages of the SVM.

        Args:
            all: Also list acknowledged messages; only new ones by default.
            limit: The messages of this page, 1 to 200.

        Returns:
            The message summaries.

        Example:
            >>> (await vm.messages.list(limit=10)).messages[0].channel
            'email'
        """
        return await self._mailbox.list(all=all, limit=limit)

    async def get(self, id: str) -> _models.Message:
        """Return one message of the SVM with its body.

        Args:
            id: The message id.

        Returns:
            The full message.

        Example:
            >>> (await vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA")).subject
            'Nightly backup'
        """
        return await self._mailbox.get(id)

    async def ack(self, id: str) -> None:
        """Acknowledge one message of the SVM.

        Args:
            id: The message id.

        Example:
            >>> await vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA")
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
            >>> (await vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0))[:4]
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
            >>> (await vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA"))[:20]
            b'From: sender@example.com'
        """
        return await self._mailbox.raw(id)

    async def reply(self, id: str, **fields: Unpack[_fields.MessageReply]) -> None:
        """Reply to one Telegram message of the SVM.

        Args:
            id: The message id.
            **fields: The reply fields, such as `text`.

        Example:
            >>> await vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", text="on it")
        """
        await self._mailbox.reply(id, fields)

    async def send(self, **fields: Unpack[_fields.MessageSend]) -> _models.MessageSent:
        """Send a message to the inbox of the SVM.

        Args:
            **fields: The message fields, such as `subject` and `text`.

        Returns:
            The id of the sent message.

        Example:
            >>> (await vm.messages.send(text="hello")).id is not None
            True
        """
        spec = _message_send_spec(self._svm._client._config, self._svm.id, fields)
        return _parse_message_sent(await self._svm._client._send(spec))


def _inbox_path(svm_id: str, suffix: str = "") -> str:
    return f"/svms/{quote(svm_id, safe='')}/inbox{suffix}"


def _telegram_users_set_spec(config: _core.Config, svm_id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.TelegramUsersSet.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "PUT", _inbox_path(svm_id, "/telegram/users"), query=query, body=body)


def _telegram_set_spec(config: _core.Config, svm_id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.TelegramConnect.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "PUT", _inbox_path(svm_id, "/telegram"), query=query, body=body)


def _telegram_delete_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "DELETE", _inbox_path(svm_id, "/telegram"), query=query)


def _telegram_pair_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", _inbox_path(svm_id, "/telegram/pair"), query=query)


def _webhook_rotate_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", _inbox_path(svm_id, "/webhook/rotate"), query=query)


def _inbox_get_spec(config: _core.Config, svm_id: str) -> _core.RequestSpec:
    query = _core.project_query(config, None)
    return _core.api_spec(config, "GET", _inbox_path(svm_id), query=query)


def _inbox_set_spec(config: _core.Config, svm_id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.InboxSet.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "PUT", _inbox_path(svm_id), query=query, body=body)


def _message_send_spec(config: _core.Config, svm_id: str, fields: Mapping[str, object]) -> _core.RequestSpec:
    body = _models.MessageSend.model_validate(dict(fields))
    query = _core.project_query(config, None)
    return _core.api_spec(config, "POST", f"/svms/{quote(svm_id, safe='')}/messages", query=query, body=body)


def _parse_telegram_status(response: httpx.Response) -> _models.TelegramStatus:
    return _core.api_model(response, _models.TelegramStatus)


def _parse_telegram_connected(response: httpx.Response) -> _models.TelegramConnected:
    return _core.api_model(response, _models.TelegramConnected)


def _parse_pair_code(response: httpx.Response) -> _models.TelegramPairCode:
    return _core.api_model(response, _models.TelegramPairCode)


def _parse_inbox_issued(response: httpx.Response) -> _models.InboxIssued:
    return _core.api_model(response, _models.InboxIssued)


def _parse_inbox(response: httpx.Response) -> _models.Inbox:
    return _core.api_model(response, _models.Inbox)


def _parse_message_sent(response: httpx.Response) -> _models.MessageSent:
    return _core.api_model(response, _models.MessageSent)
