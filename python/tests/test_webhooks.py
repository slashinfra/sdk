import hashlib
import hmac
import time

import pytest
from conftest import step

from slashinfra import WebhookSignatureError, verify_webhook

SECRET = "whsec_test"  # noqa: S105 - a test secret
BODY = b'{"event":"message.received","message":{"id":"m_1"}}'
FIX = "Verify with the secret returned when the webhook was set or last rotated, and the raw request body."
PREVENT = "Store the webhook secret when you set the webhook; rotate it with vm.inbox.webhook.rotate() if it leaks."


def _signature(timestamp: int, body: bytes = BODY, secret: str = SECRET) -> str:
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def _assert_mismatch(summary: str) -> None:
    assert summary == "The webhook signature does not match."


def case_valid_signature_of_bytes_and_text() -> None:
    timestamp = int(time.time())
    verify_webhook(BODY, _signature(timestamp), SECRET)
    verify_webhook(BODY.decode(), _signature(timestamp), SECRET)


def case_wrong_secret_raises_a_client_signature_error() -> None:
    with pytest.raises(WebhookSignatureError) as raised:
        verify_webhook(BODY, _signature(int(time.time()), secret="whsec_other"), SECRET)  # noqa: S106 - a test secret

    error = raised.value
    _assert_mismatch(error.summary)
    assert (error.status, error.code) == (0, "invalid_signature")
    assert (error.fix, error.prevent, error.docs) == (
        FIX,
        PREVENT,
        "https://slashinfra.com/docs/platform/email",
    )


def case_tampered_body_does_not_match() -> None:
    timestamp = int(time.time())
    with pytest.raises(WebhookSignatureError) as raised:
        verify_webhook(BODY + b" ", _signature(timestamp), SECRET)

    _assert_mismatch(raised.value.summary)


def case_a_stale_timestamp_is_refused() -> None:
    with pytest.raises(WebhookSignatureError) as raised:
        verify_webhook(BODY, _signature(int(time.time()) - 400), SECRET)

    assert raised.value.summary == "The webhook signature is older than the tolerance."


def case_a_future_timestamp_beyond_the_tolerance_is_refused() -> None:
    with pytest.raises(WebhookSignatureError) as raised:
        verify_webhook(BODY, _signature(int(time.time()) + 400), SECRET)

    assert raised.value.summary == "The webhook signature is older than the tolerance."


def case_the_tolerance_is_adjustable() -> None:
    body_signature = _signature(int(time.time()) - 30)
    verify_webhook(BODY, body_signature, SECRET, tolerance=60.0)
    with pytest.raises(WebhookSignatureError):
        verify_webhook(BODY, body_signature, SECRET, tolerance=10.0)


def case_any_v1_value_may_match() -> None:
    timestamp = int(time.time())
    valid = _signature(timestamp).split("v1=")[1]
    header = f"t={timestamp},v1={'0' * 64},v1={valid}"
    verify_webhook(BODY, header, SECRET)


def case_a_malformed_header_does_not_match(header: str) -> None:
    with pytest.raises(WebhookSignatureError) as raised:
        verify_webhook(BODY, header, SECRET)

    _assert_mismatch(raised.value.summary)


def case_a_non_ascii_candidate_does_not_raise() -> None:
    timestamp = int(time.time())
    with pytest.raises(WebhookSignatureError) as raised:
        verify_webhook(BODY, f"t={timestamp},v1=é", SECRET)

    _assert_mismatch(raised.value.summary)


def case_unknown_header_fields_are_ignored() -> None:
    timestamp = int(time.time())
    verify_webhook(BODY, f"t={timestamp},v0=old,v1={_signature(timestamp).split('v1=')[1]}", SECRET)


def test_webhooks() -> None:
    step(case_valid_signature_of_bytes_and_text.__name__, case_valid_signature_of_bytes_and_text)
    step("test_wrong_secret_raises_a_client_signature_error", case_wrong_secret_raises_a_client_signature_error)
    step(case_tampered_body_does_not_match.__name__, case_tampered_body_does_not_match)
    step(case_a_stale_timestamp_is_refused.__name__, case_a_stale_timestamp_is_refused)
    step(
        "test_a_future_timestamp_beyond_the_tolerance_is_refused",
        case_a_future_timestamp_beyond_the_tolerance_is_refused,
    )
    step(case_the_tolerance_is_adjustable.__name__, case_the_tolerance_is_adjustable)
    step(case_any_v1_value_may_match.__name__, case_any_v1_value_may_match)
    for header in ["", "v1=abc", f"t={int(time.time())}", "t=not-a-number,v1=abc", f"t={int(time.time())},v1=", "junk"]:
        step(
            "test_a_malformed_header_does_not_match",
            lambda header=header: case_a_malformed_header_does_not_match(header),
        )
    step(case_a_non_ascii_candidate_does_not_raise.__name__, case_a_non_ascii_candidate_does_not_raise)
    step(case_unknown_header_fields_are_ignored.__name__, case_unknown_header_fields_are_ignored)
