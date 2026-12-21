"""Known-answer tests for webhook verification.

The vector is the cross-SDK one from the webhooks wire contract: every Dominaite SDK
pins these same bytes, so a Python-only drift shows up here first. If these fail, the
SDK is rejecting genuine deliveries (or accepting forged ones) - fix the verification,
never the expected value.

BODY is byte-exact and must never be reformatted or re-serialized: the signature is over
the raw bytes, so a single added space is a different (failing) MAC. That is also the
merchant-facing lesson these tests encode.

The secret below is the dummy from the public contract. It authenticates nothing.
"""

import hmac
import json
from pathlib import Path
from typing import Optional, get_type_hints

import pytest

from dominaite import (
    PAYMENT_WEBHOOK_EVENTS,
    RECURRING_WEBHOOK_EVENTS,
    VERIFICATION_WEBHOOK_EVENTS,
    AgreementEventData,
    ChargeEventData,
    PaymentEventData,
    PaymentEventTerminalPayment,
    StoredPaymentMethod,
    StoredPaymentMethodRetiredReason,
    StoredPaymentMethodStatus,
    WebhookEvent,
    WebhookEventType,
    WebhookVerificationError,
    sign_webhook,
    verify_webhook,
)
from dominaite import webhooks

SECRET = "whsec_abababababababababababababababababababababababababababababababab"
TIMESTAMP = "1755700000"
BODY = '{"id":"7f9c24e5-1d1f-4c0a-9b6c-2f3a4d5e6f70","type":"payment.succeeded","createdAt":"2026-08-20T14:00:00Z","data":{"transactionId":"0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0","status":"succeeded","previousStatus":"pending","kind":"sale","amount":8440,"grossAmount":8701,"surchargeAmount":261,"currency":"EUR","originalTransactionId":null,"idempotencyKey":"order-123"}}'
EXPECTED_V1 = "5305bcf1302fdaba8f8c19a20c899e916fb4d2a7d8d547c62529ff87c4697b72"
EXPECTED_HEADER = "t=" + TIMESTAMP + ",v1=" + EXPECTED_V1

NOW = int(TIMESTAMP)


def test_signature_matches_published_vector():
    assert sign_webhook(SECRET, TIMESTAMP, BODY) == EXPECTED_V1


# (1) The canonical vector verifies.
def test_canonical_vector_verifies_and_returns_the_event():
    event = verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW)

    assert event["id"] == "7f9c24e5-1d1f-4c0a-9b6c-2f3a4d5e6f70"
    assert event["type"] == "payment.succeeded"
    assert event["data"]["amount"] == 8440
    assert event["data"]["originalTransactionId"] is None


def test_raw_bytes_verify_the_same_as_a_string():
    """Most frameworks hand you the raw body as bytes - both must work."""
    event = verify_webhook(BODY.encode("utf-8"), EXPECTED_HEADER, SECRET, now=NOW)

    assert event["id"] == "7f9c24e5-1d1f-4c0a-9b6c-2f3a4d5e6f70"


# (2) A single-byte body tamper fails.
@pytest.mark.parametrize(
    "tampered",
    [
        BODY.replace('"amount":8440', '"amount":8441'),
        BODY.replace('"currency":"EUR"', '"currency":"USD"'),
        BODY + " ",
        " " + BODY,
        # What you get by re-serializing the parsed dict instead of keeping the raw body.
        BODY.replace('{"id":', '{ "id": '),
    ],
    ids=["amount", "currency", "trailing-space", "leading-space", "reserialized"],
)
def test_tampered_body_fails(tampered):
    assert tampered != BODY

    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(tampered, EXPECTED_HEADER, SECRET, now=NOW)

    assert raised.value.error_code == "INVALID_SIGNATURE"


# (3) A wrong secret fails.
def test_wrong_secret_fails():
    other = "whsec_cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd"
    header = "t=" + TIMESTAMP + ",v1=" + sign_webhook(other, TIMESTAMP, BODY)

    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(BODY, header, SECRET, now=NOW)

    assert raised.value.error_code == "INVALID_SIGNATURE"


# (4) A timestamp outside tolerance fails even with a valid MAC.
@pytest.mark.parametrize("drift", [301, -301, 86400, -86400], ids=str)
def test_timestamp_outside_tolerance_fails_despite_a_valid_mac(drift):
    assert sign_webhook(SECRET, TIMESTAMP, BODY) == EXPECTED_V1  # the MAC is genuine

    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW + drift)

    assert raised.value.error_code == "TIMESTAMP_OUT_OF_RANGE"


@pytest.mark.parametrize("drift", [0, 300, -300], ids=str)
def test_timestamp_inside_tolerance_is_accepted(drift):
    """300s is the documented default and is inclusive at the boundary."""
    assert verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW + drift)["type"]


def test_tolerance_is_configurable():
    with pytest.raises(WebhookVerificationError):
        verify_webhook(BODY, EXPECTED_HEADER, SECRET, tolerance_seconds=10, now=NOW + 11)

    assert verify_webhook(
        BODY, EXPECTED_HEADER, SECRET, tolerance_seconds=3600, now=NOW + 3599
    )["id"]


# (5) Malformed headers fail with the SDK's own error type, not an incidental one.
@pytest.mark.parametrize(
    "header",
    [
        "",
        "v1=" + EXPECTED_V1,
        "t=" + TIMESTAMP,
        EXPECTED_V1,
        "t=,v1=" + EXPECTED_V1,
        "t=" + TIMESTAMP + ",v1=",
        "t=not-a-number,v1=" + EXPECTED_V1,
        "t=" + TIMESTAMP + ",v1=nothex" + EXPECTED_V1[6:],
        "t=" + TIMESTAMP + ",v1=" + EXPECTED_V1[:63],
        "t=" + TIMESTAMP + ",v1=" + EXPECTED_V1.upper(),
        "t=" + TIMESTAMP + ",t=" + TIMESTAMP + ",v1=" + EXPECTED_V1,
        "t=" + TIMESTAMP + ",v1=" + EXPECTED_V1 + ",v1=" + EXPECTED_V1,
        "garbage",
        "{}",
        "t 1755700000 v1 " + EXPECTED_V1,
    ],
    ids=[
        "empty",
        "missing-t",
        "missing-v1",
        "bare-signature",
        "blank-t",
        "blank-v1",
        "non-numeric-t",
        "non-hex-v1",
        "short-v1",
        "uppercase-v1",
        "duplicate-t",
        "duplicate-v1",
        "garbage",
        "json",
        "spaces-not-commas",
    ],
)
def test_malformed_header_fails(header):
    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(BODY, header, SECRET, now=NOW)

    assert raised.value.error_code == "MALFORMED_SIGNATURE"


# The ten shared header-grammar vectors from the wire contract. Every SDK pins these
# same strings, so a Python-only reading of the grammar shows up here.
@pytest.mark.parametrize(
    "header",
    [
        "t=1755700000",
        "v1=" + EXPECTED_V1,
        "t=1755700000,v1=" + EXPECTED_V1.upper(),
        "t=1755700000,v1=" + EXPECTED_V1 + ",v1=" + EXPECTED_V1,
        "t=1755700000,t=1755700000,v1=" + EXPECTED_V1,
        "t=,v1=garbage,v1=" + EXPECTED_V1,
        "t=1755700000, v1=" + EXPECTED_V1,
        "t=+1755700000,v1=" + EXPECTED_V1,
        "garbage",
    ],
    ids=[
        "1-missing-v1",
        "2-missing-t",
        "3-uppercase-hex",
        "4-repeated-v1",
        "5-repeated-t",
        "6-empty-t-plus-repeat",
        "7-whitespace-after-comma",
        "8-non-digit-in-t",
        "9-element-without-equals",
    ],
)
def test_contract_grammar_vector_rejects(header):
    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(BODY, header, SECRET, now=NOW)

    assert raised.value.error_code == "MALFORMED_SIGNATURE"


def test_contract_grammar_vector_10_ignores_an_unknown_key():
    """A future scheme version (v2 rollover) must not break v1 consumers."""
    header = "t=1755700000,v1=" + EXPECTED_V1 + ",v9=deadbeef"

    assert verify_webhook(BODY, header, SECRET, now=NOW)["id"]


def test_the_raw_t_substring_is_what_gets_signed():
    """Leading zeros must survive into the MAC input, not be reformatted away."""
    padded = "0001755700000"
    header = "t=" + padded + ",v1=" + sign_webhook(SECRET, padded, BODY)

    assert verify_webhook(BODY, header, SECRET, now=NOW)["id"]


def test_an_absurdly_long_timestamp_is_out_of_range_not_a_crash():
    """The grammar caps no digits, and CPython refuses huge int literals."""
    huge = "9" * 5000
    header = "t=" + huge + ",v1=" + sign_webhook(SECRET, huge, BODY)

    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(BODY, header, SECRET, now=NOW)

    assert raised.value.error_code == "TIMESTAMP_OUT_OF_RANGE"


def test_non_utf8_body_fails_verification_instead_of_crashing():
    """A public webhook URL must not 500 on bytes an attacker chose."""
    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(b"\xff\xfe\x00not utf-8", EXPECTED_HEADER, SECRET, now=NOW)

    assert raised.value.error_code == "INVALID_SIGNATURE"


def test_signed_body_that_is_not_a_json_object_fails():
    body = "not json at all"
    header = "t=" + TIMESTAMP + ",v1=" + sign_webhook(SECRET, TIMESTAMP, body)

    with pytest.raises(WebhookVerificationError) as raised:
        verify_webhook(body, header, SECRET, now=NOW)

    assert raised.value.error_code == "INVALID_PAYLOAD"


@pytest.mark.parametrize(
    "kwargs",
    [{"secret": ""}, {"tolerance_seconds": -1}, {"tolerance_seconds": "300"}],
    ids=["empty-secret", "negative-tolerance", "tolerance-not-a-number"],
)
def test_calling_it_wrong_raises_value_error(kwargs):
    call = {"secret": SECRET, "now": NOW}
    call.update(kwargs)

    with pytest.raises(ValueError):
        verify_webhook(BODY, EXPECTED_HEADER, **call)


def test_a_custom_secret_without_the_whsec_prefix_still_verifies():
    """Endpoints can be created with a merchant-supplied secret."""
    secret = "my-own-endpoint-secret"
    header = "t=" + TIMESTAMP + ",v1=" + sign_webhook(secret, TIMESTAMP, BODY)

    assert verify_webhook(BODY, header, secret, now=NOW)["id"]


def test_verification_errors_are_catchable_as_dominaite_errors():
    from dominaite import DominaiteError

    with pytest.raises(DominaiteError):
        verify_webhook(BODY, "garbage", SECRET, now=NOW)


# --- the comparison itself stays constant-time -------------------------------


def test_verification_compares_the_mac_with_hmac_compare_digest(monkeypatch):
    """Pins the comparison primitive, not just the yes/no answer.

    `expected == provided` passes every other test in this file: it accepts the genuine
    signature and rejects forged ones. What it also does is return as soon as it hits
    the first differing byte, and the time that takes leaks how much of the MAC the
    caller guessed right - enough, over many deliveries, to walk a forgery byte by byte.

    So this asserts on the call, not the result. Swap compare_digest for == and this is
    the test that goes red.
    """
    calls = []
    real = hmac.compare_digest

    def spy(left, right):
        calls.append((left, right))
        return real(left, right)

    monkeypatch.setattr(webhooks.hmac, "compare_digest", spy)

    event = verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW)

    assert event["type"] == "payment.succeeded"
    assert calls, "the MAC comparison must go through hmac.compare_digest"
    assert (EXPECTED_V1, EXPECTED_V1) in calls


def test_a_forged_signature_is_also_rejected_through_compare_digest(monkeypatch):
    """The rejecting path is the one an attacker times, so pin it too."""
    calls = []
    real = hmac.compare_digest
    monkeypatch.setattr(
        webhooks.hmac,
        "compare_digest",
        lambda left, right: (calls.append((left, right)), real(left, right))[1],
    )
    forged = "t=" + TIMESTAMP + ",v1=" + ("0" * 64)

    with pytest.raises(WebhookVerificationError) as caught:
        verify_webhook(BODY, forged, SECRET, now=NOW)

    assert caught.value.error_code == "INVALID_SIGNATURE"
    assert calls == [(EXPECTED_V1, "0" * 64)]


# --- apiVersion on the envelope, sequence on agreement.* and charge.* ----------
# Bodies are compact, in the gateway's key order, the way deliveries arrive. The
# canonical vector above is an event from before apiVersion existed and stays that way:
# a retry resends the bytes of its first attempt, so old shapes keep arriving.

AGREEMENT_BODY = (
    '{"id":"3c1d6f0a-8e2b-4b7c-9a1e-5d4f3b2a1c0e","type":"agreement.past_due",'
    '"apiVersion":"2026-09-25","createdAt":"2026-10-01T06:00:00Z","data":{'
    '"id":"agr_7Hq2","planId":"plan_monthly","customerReference":"cust-88",'
    '"storedPaymentMethodId":"pm_91","status":"past_due","previousStatus":"active",'
    '"amount":2500,"currency":"EUR","intervalUnit":"month","intervalCount":1,'
    '"periodCount":null,"trialDays":0,"nextChargeAt":"2026-10-02T06:00:00Z",'
    '"activatedAt":"2026-09-01T06:00:00Z","cancelledAt":null,"version":1,"sequence":3}}'
)

CHARGE_BODY = (
    '{"id":"9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d","type":"charge.retrying",'
    '"apiVersion":"2026-09-25","createdAt":"2026-10-01T06:00:00Z","data":{'
    '"chargeId":"chg_41","transactionId":"0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",'
    '"storedPaymentMethodId":"pm_91","agreementId":"agr_7Hq2",'
    '"customerReference":"cust-88","outcome":"retrying","periodNumber":2,'
    '"attemptNumber":1,"amount":2500,"currency":"EUR",'
    '"paymentMethod":{"brand":"visa","last4":"4242"},"orderReference":"sub-2026-10",'
    '"description":null,"declineClass":"soft_funds","declineCode":"51",'
    '"nextAttemptAt":"2026-10-02T06:00:00Z","nextChargeAt":null,"sequence":2}}'
)

# The same agreement event as rendered before the sequence counter and apiVersion.
OLD_AGREEMENT_BODY = (
    '{"id":"3c1d6f0a-8e2b-4b7c-9a1e-5d4f3b2a1c0e","type":"agreement.activated",'
    '"createdAt":"2026-09-01T06:00:00Z","data":{'
    '"id":"agr_7Hq2","planId":"plan_monthly","customerReference":"cust-88",'
    '"storedPaymentMethodId":"pm_91","status":"active","previousStatus":"pending",'
    '"amount":2500,"currency":"EUR","intervalUnit":"month","intervalCount":1,'
    '"periodCount":null,"trialDays":0,"nextChargeAt":"2026-10-01T06:00:00Z",'
    '"activatedAt":"2026-09-01T06:00:00Z","cancelledAt":null,"version":1}}'
)


def _signed(body):
    return "t=" + TIMESTAMP + ",v1=" + sign_webhook(SECRET, TIMESTAMP, body)


def test_the_envelope_carries_api_version():
    event = verify_webhook(AGREEMENT_BODY, _signed(AGREEMENT_BODY), SECRET, now=NOW)

    assert event["apiVersion"] == "2026-09-25"
    assert set(event) == {"id", "type", "apiVersion", "createdAt", "data"}


def test_an_agreement_event_carries_sequence_and_created_at():
    event = verify_webhook(AGREEMENT_BODY, _signed(AGREEMENT_BODY), SECRET, now=NOW)

    assert event["type"] == "agreement.past_due"
    assert event["createdAt"] == "2026-10-01T06:00:00Z"
    assert event["data"]["id"] == "agr_7Hq2"
    assert event["data"]["sequence"] == 3


def test_a_charge_event_carries_sequence_and_created_at():
    event = verify_webhook(CHARGE_BODY, _signed(CHARGE_BODY), SECRET, now=NOW)

    assert event["type"] == "charge.retrying"
    assert event["createdAt"] == "2026-10-01T06:00:00Z"
    assert event["data"]["agreementId"] == "agr_7Hq2"
    assert event["data"]["periodNumber"] == 2
    assert event["data"]["sequence"] == 2


def test_an_event_from_before_api_version_and_sequence_still_verifies():
    event = verify_webhook(
        OLD_AGREEMENT_BODY, _signed(OLD_AGREEMENT_BODY), SECRET, now=NOW
    )

    assert event["type"] == "agreement.activated"
    assert "apiVersion" not in event
    assert "sequence" not in event["data"]
    # And the canonical payment vector, which predates both, still verifies unchanged.
    assert "apiVersion" not in verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW)


@pytest.mark.parametrize(
    "event_type, body",
    [
        (WebhookEvent, AGREEMENT_BODY),
        (AgreementEventData, AGREEMENT_BODY),
        (ChargeEventData, CHARGE_BODY),
        (PaymentEventData, None),
    ],
    ids=["envelope", "agreement-data", "charge-data", "payment-data"],
)
def test_the_exported_types_describe_the_wire_shape(event_type, body):
    """The TypedDicts name exactly the keys a delivery carries, no more, no fewer."""
    decoded = json.loads(body if body is not None else _payment_body())
    shape = decoded if event_type is WebhookEvent else decoded["data"]

    keys = event_type.__required_keys__ | event_type.__optional_keys__
    if event_type is PaymentEventData:
        # Only the payment.* events of a sale started with create_terminal_payment carry it.
        keys = keys - {"terminalPayment"}
    assert keys == set(shape)


@pytest.mark.parametrize(
    "event_type, key",
    [
        (WebhookEvent, "apiVersion"),
        (AgreementEventData, "sequence"),
        (ChargeEventData, "sequence"),
        (PaymentEventData, "storedPaymentMethod"),
        (PaymentEventData, "pspReference"),
        (PaymentEventData, "verifyOnly"),
        (PaymentEventData, "declineClass"),
    ],
)
def test_the_new_fields_are_optional_so_old_payloads_still_fit(event_type, key):
    assert key in event_type.__optional_keys__
    assert key not in event_type.__required_keys__


# --- storedPaymentMethod on payment.* ----------------------------------------
# Webhooks are serialized with the nulls written out, unlike the API responses, so a
# payment event without a card carries "storedPaymentMethod":null. Absent must read the
# same: an event rendered before the field existed has no key at all.

ACTIVE_CARD = (
    '{"id":"pm_0123456789abcdef0123456789abcdef","brand":"visa","last4":"4242",'
    '"expiryMonth":12,"expiryYear":2030,"status":"active","retiredReason":null}'
)
RETIRED_CARD = (
    '{"id":"pm_0123456789abcdef0123456789abcdef","brand":"visa","last4":"4242",'
    '"expiryMonth":12,"expiryYear":2030,"status":"retired","retiredReason":"hard_decline"}'
)


def _payment_body(
    card="null", event_type="payment.succeeded", psp='"psp_123"', verify_only="false",
    decline="null", status="succeeded",
):
    """A current payment.* delivery, compact and in the gateway's key order."""
    return (
        '{"id":"5b6c7d8e-9f0a-4b1c-8d2e-3f4a5b6c7d8e","type":"' + event_type + '",'
        '"apiVersion":"2026-09-25","createdAt":"2026-09-26T10:00:00Z","data":{'
        '"transactionId":"0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0","status":"' + status + '",'
        '"previousStatus":"pending","kind":"sale","amount":8440,"grossAmount":8440,'
        '"surchargeAmount":null,"currency":"EUR","paymentMethod":"card","walletType":null,'
        '"originalTransactionId":null,"idempotencyKey":"checkout-1042-8440-EUR",'
        '"orderReference":"order-1042","orderId":"ord_1","pspReference":' + psp + ',"description":null,'
        '"paymentMethodBrand":"visa","paymentMethodLast4":"4242",'
        '"storedPaymentMethod":' + card + ',"verifyOnly":' + verify_only + ','
        '"declineClass":' + decline + '}}'
    )


def _verified(body):
    return verify_webhook(body, _signed(body), SECRET, now=NOW)


def test_a_payment_event_carries_the_saved_card():
    event = _verified(_payment_body(ACTIVE_CARD))

    card = event["data"]["storedPaymentMethod"]
    assert card == json.loads(ACTIVE_CARD)
    assert card["status"] == StoredPaymentMethodStatus.ACTIVE
    assert card["retiredReason"] is None


def test_a_payment_event_without_a_card_reads_none_whether_null_or_absent():
    explicit = _verified(_payment_body("null"))
    assert "storedPaymentMethod" in explicit["data"]
    assert explicit["data"]["storedPaymentMethod"] is None

    # The canonical vector predates the field: no key at all, and .get reads it as None.
    absent = verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW)
    assert "storedPaymentMethod" not in absent["data"]
    assert absent["data"].get("storedPaymentMethod") is None


def test_a_payment_event_carries_a_retired_card_with_its_reason():
    event = _verified(_payment_body(RETIRED_CARD, "payment.requires_capture"))

    card = event["data"]["storedPaymentMethod"]
    assert card["status"] == StoredPaymentMethodStatus.RETIRED
    assert card["retiredReason"] == StoredPaymentMethodRetiredReason.HARD_DECLINE


def test_the_webhook_card_is_the_status_read_card_type():
    """One type for the card on file, whether it came from get_status or a webhook."""
    hints = get_type_hints(PaymentEventData)
    assert hints["storedPaymentMethod"] == Optional[StoredPaymentMethod]
    assert set(StoredPaymentMethod.__required_keys__) == set(json.loads(ACTIVE_CARD))


def test_a_payment_event_of_a_terminal_sale_carries_terminal_payment_and_parses_without_it():
    terminal_payment = (
        '{"id":"3f2b8c1e-9a4d-4e6f-8b7a-1c2d3e4f5a6b","terminalReference":"TP0123456789ABCDEF",'
        '"reference":"receipt-1042"}'
    )
    body = _payment_body().replace(
        '"verifyOnly":', '"terminalPayment":' + terminal_payment + ',"verifyOnly":'
    )

    data = _verified(body)["data"]

    assert data["terminalPayment"] == json.loads(terminal_payment)
    assert "terminalPayment" not in _verified(_payment_body())["data"]
    # An optional key of the typed payload, so an event without it still fits the type.
    assert "terminalPayment" in PaymentEventData.__optional_keys__
    assert get_type_hints(PaymentEventData)["terminalPayment"] is PaymentEventTerminalPayment
    assert set(PaymentEventTerminalPayment.__required_keys__) == {"id", "terminalReference"}
    assert set(PaymentEventTerminalPayment.__optional_keys__) == {"reference"}


def test_the_canonical_payment_vector_still_fits_the_required_keys():
    data = json.loads(BODY)["data"]
    assert PaymentEventData.__required_keys__ == set(data)


def test_a_failed_payment_event_is_not_verify_only_and_carries_its_decline_class():
    body = _payment_body(event_type="payment.failed", status="failed", decline='"soft_funds"')
    data = _verified(body)["data"]
    assert data["verifyOnly"] is False
    assert data["declineClass"] == "soft_funds"


@pytest.mark.parametrize(
    "decline, expected", [('"soft_funds"', "soft_funds"), ("null", None)],
    ids=["declined", "abandoned"],
)
def test_a_verification_event_carries_the_payment_data_with_verify_only_true(decline, expected):
    body = _payment_body(
        event_type="verification.failed", status="failed", verify_only="true", decline=decline,
    )
    event = _verified(body)

    assert event["type"] == "verification.failed"
    assert event["data"]["verifyOnly"] is True
    assert event["data"]["declineClass"] == expected
    # terminalPayment is on the payment.* events of a register sale only.
    assert set(event["data"]) == (
        PaymentEventData.__required_keys__ | PaymentEventData.__optional_keys__
    ) - {"terminalPayment"}


def test_a_payment_event_carries_the_psp_reference():
    event = _verified(_payment_body())
    assert event["data"]["pspReference"] == "psp_123"


def test_a_payment_event_without_a_psp_reference_reads_none_whether_null_or_absent():
    explicit = _verified(_payment_body(psp="null"))
    assert "pspReference" in explicit["data"]
    assert explicit["data"]["pspReference"] is None

    # The canonical vector predates the field: no key at all, and .get reads it as None.
    absent = verify_webhook(BODY, EXPECTED_HEADER, SECRET, now=NOW)
    assert "pspReference" not in absent["data"]
    assert absent["data"].get("pspReference") is None


# --- event types ---------------------------------------------------------------

WIRE = json.loads(
    (Path(__file__).resolve().parent / "merchant-api-wire-contract.json").read_text("utf-8")
)


def test_payment_event_types_are_the_contract_event_catalog_in_order():
    assert list(PAYMENT_WEBHOOK_EVENTS) == WIRE["webhookEventCatalog"]


def test_recurring_event_types_are_the_contract_recurring_events_in_order():
    assert list(RECURRING_WEBHOOK_EVENTS) == WIRE["recurringWebhookEvents"]


def test_every_event_type_the_platform_delivers_is_named_once():
    grouped = PAYMENT_WEBHOOK_EVENTS + RECURRING_WEBHOOK_EVENTS + VERIFICATION_WEBHOOK_EVENTS
    assert sorted(grouped) == sorted(member.value for member in WebhookEventType)
    assert len(grouped) == 15
    assert RECURRING_WEBHOOK_EVENTS == (
        "agreement.activated",
        "agreement.past_due",
        "agreement.cancelled",
        "charge.succeeded",
        "charge.failed",
        "charge.retrying",
    )
    assert WebhookEventType.CHARGE_RETRYING == "charge.retrying"


def test_a_charge_event_may_carry_a_null_stored_payment_method_id():
    """Webhooks send every field, null when empty."""
    assert get_type_hints(ChargeEventData)["storedPaymentMethodId"] == Optional[str]
