"""Verify the signature of an inbox webhook delivery."""

from __future__ import annotations

import hashlib
import hmac
import time

from ._errors import SlashinfraError


class WebhookSignatureError(SlashinfraError):
    """A webhook delivery whose signature does not match or is older than the tolerance.

    Example:
        >>> try:
        ...     verify_webhook(body, signature, secret)
        ... except WebhookSignatureError as error:
        ...     print(error.code)
        invalid_signature
    """


def verify_webhook(
    body: bytes | str,
    signature: str,
    secret: str,
    *,
    tolerance: float = 300.0,
) -> None:
    """Verify the `X-Slashinfra-Signature` of an inbox webhook delivery.

    The signature is the hex HMAC-SHA256 of `<unix seconds>.<raw body>`, keyed
    with the webhook secret; each `v1` value of the header may match. A
    timestamp further than `tolerance` from now is refused, so a captured
    delivery cannot be replayed.

    Args:
        body: The raw request body, exactly as it arrived.
        signature: The `X-Slashinfra-Signature` header of the delivery.
        secret: The webhook secret from `vm.inbox.set` or `vm.inbox.webhook.rotate`.
        tolerance: The oldest accepted age of the signature, in seconds.

    Raises:
        WebhookSignatureError: The signature does not match, or the timestamp
            is outside the tolerance.

    Example:
        >>> verify_webhook(request.body, request.headers["X-Slashinfra-Signature"], secret)
    """
    parsed = _parse_signature(signature)
    if parsed is None:
        raise _signature_error("The webhook signature does not match.")  # noqa: TRY003 - public error copy
    timestamp, candidates = parsed
    if abs(time.time() - timestamp) > tolerance:
        raise _signature_error("The webhook signature is older than the tolerance.")  # noqa: TRY003 - public error copy
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + _body_bytes(body), hashlib.sha256).hexdigest()
    if not any(_matches(expected, candidate) for candidate in candidates):
        raise _signature_error("The webhook signature does not match.")  # noqa: TRY003 - public error copy


def _parse_signature(signature: str) -> tuple[int, list[str]] | None:
    timestamp: int | None = None
    candidates: list[str] = []
    for part in signature.split(","):
        key, separator, value = part.strip().partition("=")
        if not separator:
            continue
        if key == "t":
            try:
                timestamp = int(value)
            except ValueError:
                return None
        elif key == "v1" and value:
            candidates.append(value)
    if timestamp is None or not candidates:
        return None
    return timestamp, candidates


def _matches(expected: str, candidate: str) -> bool:
    return len(candidate) == len(expected) and candidate.isascii() and hmac.compare_digest(expected, candidate)


def _body_bytes(body: bytes | str) -> bytes:
    return body.encode() if isinstance(body, str) else body


def _signature_error(summary: str) -> WebhookSignatureError:
    return WebhookSignatureError(0, "invalid_signature", summary)
