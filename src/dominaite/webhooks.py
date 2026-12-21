"""Verification for the webhooks Dominaite delivers to your endpoint.

Verify BEFORE you parse. The body is attacker-controlled until the signature checks
out, so nothing in it - not the event type, not the amount - means anything until
:func:`verify_webhook` has returned.
"""

import hashlib
import hmac
import json
import re
import time
from enum import Enum
from typing import Any, Dict, Optional, Tuple, TypedDict, Union

from .exceptions import WebhookVerificationError
from .models import StoredPaymentMethod

#: Header Dominaite signs each delivery with. An endpoint can be configured to send a
#: different header name; the value format is the same either way.
WEBHOOK_SIGNATURE_HEADER = "X-Webhook-Signature"

#: How far the delivery timestamp may sit from your clock before it is rejected.
DEFAULT_WEBHOOK_TOLERANCE_SECONDS = 300


class WebhookEventType(str, Enum):
    """The event ``type`` values the platform delivers, as named constants.

    Subclasses ``str``, so ``event["type"] == WebhookEventType.PAYMENT_SUCCEEDED`` works.
    Use the values in ``events`` of :meth:`DominaiteClient.create_webhook_endpoint`. A
    type that is not listed here is valid: ignore an event you do not handle.
    """

    PAYMENT_SUCCEEDED = "payment.succeeded"
    PAYMENT_FAILED = "payment.failed"
    PAYMENT_REQUIRES_CAPTURE = "payment.requires_capture"
    PAYMENT_CANCELLED = "payment.cancelled"
    PAYMENT_ABANDONED = "payment.abandoned"
    PAYMENT_REFUNDED = "payment.refunded"
    PAYMENT_DISPUTED = "payment.disputed"
    AGREEMENT_ACTIVATED = "agreement.activated"
    AGREEMENT_PAST_DUE = "agreement.past_due"
    AGREEMENT_CANCELLED = "agreement.cancelled"
    CHARGE_SUCCEEDED = "charge.succeeded"
    CHARGE_FAILED = "charge.failed"
    CHARGE_RETRYING = "charge.retrying"
    VERIFICATION_SUCCEEDED = "verification.succeeded"
    VERIFICATION_FAILED = "verification.failed"


#: The ``payment.*`` events, in the order of the integration contract's event catalog.
#: Their ``data`` is a :class:`PaymentEventData`.
PAYMENT_WEBHOOK_EVENTS: Tuple[str, ...] = tuple(
    member.value for member in WebhookEventType if member.value.startswith("payment.")
)

#: The ``agreement.*`` and ``charge.*`` events. Their ``data`` is an
#: :class:`AgreementEventData` or a :class:`ChargeEventData`.
RECURRING_WEBHOOK_EVENTS: Tuple[str, ...] = tuple(
    member.value
    for member in WebhookEventType
    if member.value.startswith(("agreement.", "charge."))
)

#: The ``verification.*`` events of a verify-only session. Their ``data`` is a
#: :class:`PaymentEventData` with ``verifyOnly`` True.
VERIFICATION_WEBHOOK_EVENTS: Tuple[str, ...] = tuple(
    member.value for member in WebhookEventType if member.value.startswith("verification.")
)


class _WebhookEventRequired(TypedDict):
    id: str
    type: str
    createdAt: str
    data: Dict[str, Any]


class WebhookEvent(_WebhookEventRequired, total=False):
    """The envelope of every delivery, as :func:`verify_webhook` decodes it.

    ``id`` is the dedupe key (delivery is at-least-once). ``createdAt`` is when the
    reported change happened, not when it was sent, and can repeat across events.
    ``apiVersion`` is the dated version of the payload shape (``"2026-09-25"`` today). It
    only changes for a breaking change; fields are added under the same version, so ignore
    keys you do not recognise. A retry resends the bytes of the first attempt, so an event
    rendered before the gateway sent ``apiVersion`` arrives without it.

    :func:`verify_webhook` is annotated as returning a plain dict so existing code keeps
    type-checking; ``cast`` to this type (and ``data`` to one of the ``*EventData`` types
    below, by ``type``) when you want the keys checked.
    """

    apiVersion: str


class _PaymentEventTerminalPaymentRequired(TypedDict):
    id: str
    terminalReference: str


class PaymentEventTerminalPayment(_PaymentEventTerminalPaymentRequired, total=False):
    """The ``terminalPayment`` object of a ``payment.*`` event.

    ``id`` is the same id as on :meth:`DominaiteClient.get_terminal_payment`.
    ``terminalReference`` is ``TP`` and 16 characters, the invoice number the terminal used
    for the sale. ``reference`` is the reference your register sent. It is None or absent
    when it sent none.
    """

    reference: Optional[str]


class _PaymentEventDataRequired(TypedDict):
    transactionId: str
    status: str
    previousStatus: Optional[str]
    kind: Optional[str]
    amount: int
    grossAmount: int
    surchargeAmount: Optional[int]
    currency: str
    originalTransactionId: Optional[str]
    idempotencyKey: Optional[str]


class PaymentEventData(_PaymentEventDataRequired, total=False):
    """``data`` of a ``payment.*`` or ``verification.*`` event.

    ``amount`` is what you get paid and ``grossAmount`` what moved on the card, both in
    minor units; on ``payment.refunded`` ``transactionId`` is the refund's own id,
    ``amount`` that refund's amount and ``originalTransactionId`` the refunded payment.
    Webhooks send null fields as explicit ``null``; the optional keys below can be
    missing on events rendered before the gateway sent them.

    ``storedPaymentMethod`` is the card a ``save_card`` payment kept on file, the same
    :class:`StoredPaymentMethod` as on :meth:`DominaiteClient.get_status`. It is only set
    on ``payment.succeeded`` and ``payment.requires_capture``, and even there it can be
    None although a card was saved (it can be stored after the approval was announced).
    The status read is the source of truth for the card.

    ``pspReference`` is the payment processor's reference for the transaction. It is None
    until the processor has reported one, and a sale settled by reconciliation without a
    processor webhook can keep it None. ``payment.refunded`` and ``payment.cancelled``
    carry the original sale's reference. ``charge.*`` events do not have it.

    ``verifyOnly`` is True on the ``verification.*`` events of a verify-only session, which
    carry this same data, and False on every ``payment.*`` event. ``declineClass`` says why
    a ``payment.failed`` or a ``verification.failed`` was declined (:data:`DECLINE_CLASSES`).
    It can be None, for example when nobody declined the payment.

    ``terminalPayment`` is on a ``payment.succeeded`` or ``payment.failed`` of a sale that
    you started with :meth:`DominaiteClient.create_terminal_payment`: which register
    payment it was. It is absent on every other event, so check that it is there before you
    read it.
    """

    paymentMethod: Optional[str]
    walletType: Optional[str]
    orderReference: Optional[str]
    orderId: Optional[str]
    pspReference: Optional[str]
    description: Optional[str]
    paymentMethodBrand: Optional[str]
    paymentMethodLast4: Optional[str]
    storedPaymentMethod: Optional[StoredPaymentMethod]
    verifyOnly: bool
    declineClass: Optional[str]
    terminalPayment: PaymentEventTerminalPayment


class _AgreementEventDataRequired(TypedDict):
    id: str
    planId: str
    customerReference: str
    storedPaymentMethodId: Optional[str]
    status: str
    previousStatus: Optional[str]
    amount: int
    currency: str
    intervalUnit: str
    intervalCount: int
    periodCount: Optional[int]
    trialDays: int
    nextChargeAt: Optional[str]
    activatedAt: Optional[str]
    cancelledAt: Optional[str]
    version: int


class AgreementEventData(_AgreementEventDataRequired, total=False):
    """``data`` of an ``agreement.*`` event (activated, past_due, cancelled).

    ``sequence`` orders the events of one agreement (``id``); see "Ordering" in the
    README. Absent on events rendered before the gateway sent it.
    """

    sequence: int


class ChargeEventPaymentMethod(TypedDict):
    brand: Optional[str]
    last4: Optional[str]


class _ChargeEventDataRequired(TypedDict):
    chargeId: str
    transactionId: str
    storedPaymentMethodId: Optional[str]
    agreementId: Optional[str]
    customerReference: Optional[str]
    outcome: str
    periodNumber: Optional[int]
    attemptNumber: int
    amount: int
    currency: str
    paymentMethod: ChargeEventPaymentMethod
    orderReference: Optional[str]
    description: Optional[str]
    declineClass: Optional[str]
    declineCode: Optional[str]
    nextAttemptAt: Optional[str]
    nextChargeAt: Optional[str]


class ChargeEventData(_ChargeEventDataRequired, total=False):
    """``data`` of a ``charge.*`` event (succeeded, failed, retrying).

    ``sequence`` orders the events of one object: the agreement period
    (``agreementId`` plus ``periodNumber``) for a charge the platform placed for an
    agreement, the ``chargeId`` for a one-off charge. See "Ordering" in the README.
    Absent on events rendered before the gateway sent it.
    """

    sequence: int


_TIMESTAMP_RE = re.compile(r"^[0-9]+$")
_V1_RE = re.compile(r"^[0-9a-f]{64}$")
_WHITESPACE_RE = re.compile(r"\s")


def sign_webhook(secret: str, timestamp: str, payload: str) -> str:
    """Build the ``v1`` value for one delivery.

    Lowercase hex HMAC-SHA256 over ``"{timestamp}.{raw_body}"``, keyed with the UTF-8
    bytes of the endpoint secret. The timestamp is inside the signature, so a captured
    delivery cannot be re-dated to slip past the tolerance window.

    Exposed so you can pin it in your own test against the published vector, and so you
    can forge a delivery in your own test suite without hand-rolling the HMAC.
    """
    signed = timestamp + "." + payload
    return hmac.new(
        secret.encode("utf-8"), signed.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def verify_webhook(
    payload: Union[str, bytes],
    signature_header: str,
    secret: str,
    tolerance_seconds: int = DEFAULT_WEBHOOK_TOLERANCE_SECONDS,
    now: Optional[int] = None,
) -> Dict[str, Any]:
    """Verify one delivery and return its decoded event.

    :param payload: The RAW request body, exactly as received. Bytes are safest; a
        ``str`` is encoded back as UTF-8. Never a re-serialized dict - a framework that
        reorders keys or drops a space changes the bytes and the signature will not
        match.
    :param signature_header: The ``X-Webhook-Signature`` value, ``t=...,v1=...``.
    :param secret: The endpoint secret (``whsec_...``). It is shown once: in the dashboard,
        or in the answer of :meth:`DominaiteClient.create_webhook_endpoint`.
    :param tolerance_seconds: How far the delivery timestamp may sit from ``now``.
    :param now: Unix seconds to check the timestamp against. Defaults to the system
        clock; pass it to keep your own tests deterministic.
    :returns: The decoded event: ``{"id", "type", "apiVersion", "createdAt", "data"}``
        (see :class:`WebhookEvent`; ``apiVersion`` can be absent on older events).
        Dedupe on ``id`` - delivery is at-least-once. Order ``agreement.*`` and
        ``charge.*`` events by ``data["sequence"]``, never by ``createdAt``.

    :raises WebhookVerificationError: The delivery is not authentic, or not fresh.
        Branch on ``error_code``; respond 400 and do no work.
    :raises ValueError: You called this wrong (empty secret, negative tolerance).

    Usage::

        try:
            event = verify_webhook(request.get_data(), header, os.environ["WHSEC"])
        except WebhookVerificationError:
            return "", 400
    """
    if not secret:
        raise ValueError("secret is required")
    # No whsec_ prefix check: an endpoint may be created with a secret you supplied,
    # which does not have to carry the prefix our generated ones do.
    if isinstance(tolerance_seconds, bool) or not isinstance(
        tolerance_seconds, (int, float)
    ):
        raise ValueError("tolerance_seconds must be a number of seconds")
    if tolerance_seconds < 0:
        raise ValueError("tolerance_seconds must not be negative")

    if isinstance(payload, (bytes, bytearray)):
        try:
            body = payload.decode("utf-8")
        except UnicodeDecodeError as error:
            # Anyone can POST arbitrary bytes at a public webhook URL. We sign UTF-8, so
            # bytes that are not UTF-8 cannot carry our MAC - answer that, rather than
            # letting a decode error become an unauthenticated 500.
            raise WebhookVerificationError(
                "INVALID_SIGNATURE",
                "Webhook body is not valid UTF-8, so it cannot carry a Dominaite "
                "signature.",
            ) from error
    else:
        body = payload
    timestamp, provided = _parse_signature_header(signature_header)

    expected = sign_webhook(secret, timestamp, body)
    if not hmac.compare_digest(expected, provided):
        # Wrong secret and tampered body are the same answer on purpose: telling them
        # apart would tell an attacker which half to keep guessing at.
        raise WebhookVerificationError(
            "INVALID_SIGNATURE",
            "Webhook signature does not match - wrong endpoint secret, or the body "
            "was modified in transit.",
        )

    current = int(time.time()) if now is None else int(now)
    if _drift_seconds(current, timestamp) > tolerance_seconds:
        # The MAC was good, so this is a replay or your clock. Fix NTP before you widen
        # the tolerance.
        raise WebhookVerificationError(
            "TIMESTAMP_OUT_OF_RANGE",
            "Webhook timestamp is outside the {0}s tolerance - check your server "
            "clock (NTP).".format(tolerance_seconds),
        )

    try:
        event = json.loads(body)
    except ValueError as error:
        raise WebhookVerificationError(
            "INVALID_PAYLOAD", "Webhook body is signed but is not valid JSON."
        ) from error
    if not isinstance(event, dict):
        raise WebhookVerificationError(
            "INVALID_PAYLOAD", "Webhook body is signed but is not a JSON object."
        )

    return event


def _drift_seconds(current: int, timestamp: str) -> float:
    """Distance between the delivery timestamp and now, in seconds.

    The grammar puts no length cap on ``t``, and CPython refuses to convert an integer
    literal past its digit limit. A timestamp that long is not a clock skew anyone can
    fix, so report it as infinitely far away rather than letting ValueError escape.
    """
    try:
        return abs(current - int(timestamp))
    except ValueError:
        return float("inf")


def _parse_signature_header(signature_header: str) -> Tuple[str, str]:
    """Pull ``t`` and ``v1`` out of the header, or say why it cannot be read.

    The grammar is the cross-SDK one: a comma-separated list of ``key=value`` elements
    with no whitespace anywhere, exactly one ``t`` (ASCII digits) and exactly one ``v1``
    (64 lowercase hex), unknown keys ignored. Everything outside it is rejected with the
    same error as a bad signature, so a malformed header tells an attacker nothing a
    wrong MAC would not.

    Returns them as strings: ``t`` is re-signed as text, so parsing it to an int and
    back could silently change the bytes we hash.
    """
    malformed = WebhookVerificationError(
        "MALFORMED_SIGNATURE",
        "Webhook signature header is not in the expected t=...,v1=... format.",
    )
    if not isinstance(signature_header, str) or not signature_header:
        raise malformed
    # The platform never emits whitespace. Accepting it here would only widen what a
    # proxy or an attacker can smuggle past the parser.
    if _WHITESPACE_RE.search(signature_header):
        raise malformed

    timestamp = None
    provided = None
    for part in signature_header.split(","):
        name, separator, value = part.partition("=")
        if not separator:
            raise malformed
        if name == "t":
            # A repeated key is ambiguous, and ambiguity in a security check is a bug
            # waiting to be exploited. Refuse instead of picking one.
            if timestamp is not None:
                raise malformed
            timestamp = value
        elif name == "v1":
            if provided is not None:
                raise malformed
            provided = value
        # Unknown keys are ignored so a future scheme version can be added alongside v1.

    if timestamp is None or provided is None:
        raise malformed
    if not _TIMESTAMP_RE.match(timestamp) or not _V1_RE.match(provided):
        raise malformed

    return timestamp, provided
