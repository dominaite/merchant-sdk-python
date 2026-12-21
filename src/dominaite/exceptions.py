"""Exceptions raised by the Dominaite merchant API client.

The split matters when you write your error handling: a CheckoutRefused means the
gateway understood you and said no, a TransportError means you do not know whether
the request landed. Only the second one is safe to retry.

A RateLimitError is a third case: the request definitely did not land, and it is safe
to send again once you have waited out ``retry_after_seconds``. The SDK never retries
it for you.
"""

from enum import Enum
from typing import Any, Dict, Optional, Tuple


class ErrorCode(str, Enum):
    """Every machine-readable ``error_code`` this SDK documents, as named constants.

    Subclasses ``str``, so ``error.error_code == ErrorCode.STOREFRONT_NOT_WHITELISTED``
    works against the plain string on any exception. The tuples below say which codes
    arrive on which exception; this is just the names. Treat a code that is not listed
    as a failure too rather than crashing on it.
    """

    # Authentication (AuthenticationError, HTTP 401).
    INVALID_API_KEY = "INVALID_API_KEY"
    INVALID_SIGNATURE = "INVALID_SIGNATURE"
    TIMESTAMP_OUT_OF_RANGE = "TIMESTAMP_OUT_OF_RANGE"
    IP_NOT_ALLOWED = "IP_NOT_ALLOWED"

    # Permission (AuthenticationError, HTTP 403). The key authenticated, but it may not do this.
    INSUFFICIENT_SCOPE = "INSUFFICIENT_SCOPE"
    VERIFY_ONLY_NOT_ENABLED = "VERIFY_ONLY_NOT_ENABLED"

    # Rate limiting (RateLimitError, HTTP 429). The two CHARGE_ codes come from the charge route.
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    CHARGE_VELOCITY_EXCEEDED = "CHARGE_VELOCITY_EXCEEDED"
    CHARGE_DECLINE_RATE_EXCEEDED = "CHARGE_DECLINE_RATE_EXCEEDED"

    # Input validation on create (ApiError, HTTP 400).
    IDEMPOTENCY_KEY_REQUIRED = "IDEMPOTENCY_KEY_REQUIRED"

    # Session refusals (CheckoutRefusedError, HTTP 200 with success false). Some of these
    # also come back from a charge, as ChargeError.
    PAYMENT_PROCESSING_UNAVAILABLE = "PAYMENT_PROCESSING_UNAVAILABLE"
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    ALREADY_PROCESSED = "ALREADY_PROCESSED"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    PRIOR_ATTEMPT_FAILED = "PRIOR_ATTEMPT_FAILED"

    # Storefront refusals on create (StorefrontError).
    STOREFRONT_NOT_WHITELISTED = "STOREFRONT_NOT_WHITELISTED"
    STOREFRONT_INACTIVE = "STOREFRONT_INACTIVE"
    STOREFRONT_MISMATCH = "STOREFRONT_MISMATCH"

    # Stored payment method charges and revokes (ChargeError, RevokeError).
    PAYMENT_METHOD_NOT_ACTIVE = "PAYMENT_METHOD_NOT_ACTIVE"
    CHARGE_OUTCOME_UNKNOWN = "CHARGE_OUTCOME_UNKNOWN"
    CHARGE_FAILED = "CHARGE_FAILED"
    PAYMENT_METHOD_CHARGES_DISABLED = "PAYMENT_METHOD_CHARGES_DISABLED"
    UPSTREAM_CONTRACT_ERROR = "UPSTREAM_CONTRACT_ERROR"
    MERCHANT_API_UNAVAILABLE = "MERCHANT_API_UNAVAILABLE"

    # Refunds (RefundError). REFUND_AMOUNT_EXCEEDED and PAYMENT_NOT_REFUNDABLE are also
    # failureCode values on a failed refund; REFUND_FAILED is only ever a failureCode.
    PAYMENT_NOT_FOUND = "PAYMENT_NOT_FOUND"
    REFUND_NOT_FOUND = "REFUND_NOT_FOUND"
    PAYMENT_NOT_REFUNDABLE = "PAYMENT_NOT_REFUNDABLE"
    REFUND_AMOUNT_EXCEEDED = "REFUND_AMOUNT_EXCEEDED"
    REFUND_FAILED = "REFUND_FAILED"

    # Terminal payments (TerminalPaymentError, with the exceptions named in
    # TERMINAL_PAYMENT_ERROR_CODES). IDEMPOTENCY_KEY_REQUIRED, IDEMPOTENCY_KEY_REUSED,
    # INSUFFICIENT_SCOPE and INVALID_CURRENCY are named elsewhere in this enum.
    TERMINAL_NOT_FOUND = "TERMINAL_NOT_FOUND"
    TERMINAL_NOT_IN_POS_MODE = "TERMINAL_NOT_IN_POS_MODE"
    TERMINAL_BUSY = "TERMINAL_BUSY"
    TERMINAL_PAYMENT_CURRENCY_MISMATCH = "TERMINAL_PAYMENT_CURRENCY_MISMATCH"
    TERMINAL_PAYMENTS_NOT_ENABLED = "TERMINAL_PAYMENTS_NOT_ENABLED"
    TERMINAL_PAYMENT_NO_DEVICE = "TERMINAL_PAYMENT_NO_DEVICE"
    TERMINAL_PAYMENT_MULTIPLE_DEVICES = "TERMINAL_PAYMENT_MULTIPLE_DEVICES"
    TERMINAL_PAYMENT_DEVICE_OFFLINE = "TERMINAL_PAYMENT_DEVICE_OFFLINE"
    IDENTITY_UNAVAILABLE = "IDENTITY_UNAVAILABLE"
    TERMINAL_PAYMENT_NOT_FOUND = "TERMINAL_PAYMENT_NOT_FOUND"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"

    # Subscription refusals on create (CheckoutRefusedError, HTTP 200 with success false).
    AGREEMENT_NOT_FOUND = "AGREEMENT_NOT_FOUND"
    AGREEMENT_NOT_PENDING = "AGREEMENT_NOT_PENDING"
    AGREEMENT_AMOUNT_MISMATCH = "AGREEMENT_AMOUNT_MISMATCH"
    AGREEMENT_CONSENT_REQUIRED = "AGREEMENT_CONSENT_REQUIRED"
    AGREEMENT_SESSION_OPEN = "AGREEMENT_SESSION_OPEN"
    AGREEMENT_ALREADY_PAID = "AGREEMENT_ALREADY_PAID"
    AGREEMENT_VARIABLE_AMOUNT_UNSUPPORTED = "AGREEMENT_VARIABLE_AMOUNT_UNSUPPORTED"
    SUBSCRIPTIONS_NOT_ENABLED = "SUBSCRIPTIONS_NOT_ENABLED"

    # More charge codes (ChargeError). CHARGE_DECLINED (402) is a charge result, not an error.
    CHARGE_DECLINED = "CHARGE_DECLINED"
    PAYMENT_METHOD_NOT_FOUND = "PAYMENT_METHOD_NOT_FOUND"
    CHARGE_IN_PROGRESS = "CHARGE_IN_PROGRESS"
    CHARGE_CURRENCY_MISMATCH = "CHARGE_CURRENCY_MISMATCH"
    AGREEMENT_METHOD_MISMATCH = "AGREEMENT_METHOD_MISMATCH"
    AGREEMENT_CONSENT_MISSING = "AGREEMENT_CONSENT_MISSING"
    AGREEMENT_CURRENCY_MISMATCH = "AGREEMENT_CURRENCY_MISMATCH"
    CHARGE_AMOUNT_ABOVE_AGREEMENT = "CHARGE_AMOUNT_ABOVE_AGREEMENT"
    AGREEMENT_PERIOD_ALREADY_CHARGED = "AGREEMENT_PERIOD_ALREADY_CHARGED"
    AGREEMENT_ENDED = "AGREEMENT_ENDED"
    AGREEMENT_NOT_STARTED = "AGREEMENT_NOT_STARTED"
    CHARGE_AMOUNT_ABOVE_CAP = "CHARGE_AMOUNT_ABOVE_CAP"

    # Plans and agreements (ApiError).
    PLAN_NOT_FOUND = "PLAN_NOT_FOUND"
    PLAN_NOT_ACTIVE = "PLAN_NOT_ACTIVE"
    PAYMENT_METHOD_CURRENCY_MISMATCH = "PAYMENT_METHOD_CURRENCY_MISMATCH"
    PAYMENT_METHOD_CURRENCY_UNKNOWN = "PAYMENT_METHOD_CURRENCY_UNKNOWN"
    MAX_AMOUNT_BELOW_PLAN_AMOUNT = "MAX_AMOUNT_BELOW_PLAN_AMOUNT"

    # Webhook endpoints (ApiError).
    WEBHOOK_NOT_FOUND = "WEBHOOK_NOT_FOUND"
    WEBHOOK_LIMIT_REACHED = "WEBHOOK_LIMIT_REACHED"
    WEBHOOK_ALREADY_REGISTERED = "WEBHOOK_ALREADY_REGISTERED"
    WEBHOOK_URL_REJECTED = "WEBHOOK_URL_REJECTED"

    # Versioning (ApiError, HTTP 400). The Dominaite-Version header named an unknown version.
    UNSUPPORTED_API_VERSION = "UNSUPPORTED_API_VERSION"

    # Generic codes on any route. VALIDATION_ERROR (400) lists the refused fields in
    # ``result["error"]["validationErrors"]``; INTERNAL_ERROR comes with a 500.
    VALIDATION_ERROR = "VALIDATION_ERROR"
    BAD_REQUEST = "BAD_REQUEST"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    # Field codes: the ``code`` of one entry in ``result["error"]["validationErrors"]``.
    REQUIRED = "REQUIRED"
    MIN_VALUE = "MIN_VALUE"
    MAX_LENGTH = "MAX_LENGTH"
    INVALID_FORMAT = "INVALID_FORMAT"
    INVALID_SELECTION = "INVALID_SELECTION"
    DATE_IN_FUTURE = "DATE_IN_FUTURE"
    INVALID_EMAIL = "INVALID_EMAIL"
    INVALID_CURRENCY = "INVALID_CURRENCY"


#: Every ``errorCode`` the API can refuse a checkout session with - a business refusal,
#: sent as HTTP 200 with ``success: false``, raised as :class:`CheckoutRefusedError`. A
#: session with ``agreement_id`` can also be refused with one of
#: :data:`SUBSCRIPTION_REFUSAL_ERROR_CODES`. Listed so you can assert your own handling
#: covers all of them; treat an unlisted code as a refusal too rather than crashing.
#: ``STOREFRONT_MISMATCH`` can also arrive in this shape, on a replay; it is raised as
#: :class:`StorefrontError`, so it is not here.
SESSION_REFUSAL_ERROR_CODES: Tuple[str, ...] = (
    "PAYMENT_PROCESSING_UNAVAILABLE",
    "DUPLICATE_REQUEST",
    "ALREADY_PROCESSED",
    "IDEMPOTENCY_KEY_REUSED",
    "PRIOR_ATTEMPT_FAILED",
)

#: The refusals of a subscription session (``create_checkout_session`` with
#: ``agreement_id``). Like :data:`SESSION_REFUSAL_ERROR_CODES` they are HTTP 200 with
#: ``success: false`` and raise :class:`CheckoutRefusedError`; nothing is created.
#: ``SUBSCRIPTIONS_NOT_ENABLED`` means subscriptions are not on for your account.
SUBSCRIPTION_REFUSAL_ERROR_CODES: Tuple[str, ...] = (
    "AGREEMENT_NOT_FOUND",
    "AGREEMENT_NOT_PENDING",
    "AGREEMENT_AMOUNT_MISMATCH",
    "AGREEMENT_CONSENT_REQUIRED",
    "AGREEMENT_SESSION_OPEN",
    "AGREEMENT_ALREADY_PAID",
    "AGREEMENT_VARIABLE_AMOUNT_UNSUPPORTED",
    "SUBSCRIPTIONS_NOT_ENABLED",
)

#: Input validation codes on the create endpoint. These are HTTP 400, NOT the
#: ``success: false`` refusal shape, and arrive as :class:`ApiError` with the code on
#: ``error_code``. They mean the request was malformed - fix the call, do not retry.
VALIDATION_ERROR_CODES: Tuple[str, ...] = ("IDEMPOTENCY_KEY_REQUIRED",)

#: The codes for a key that authenticated but may not call the route, HTTP 403, in contract
#: order. They arrive as :class:`AuthenticationError` with ``http_status`` 403. Not retryable:
#: ``INSUFFICIENT_SCOPE`` means the key does not hold the route's scope (``payments``,
#: ``transactions:read`` or ``webhooks:manage``), and a key's scopes are fixed when it is issued.
AUTHORIZATION_ERROR_CODES: Tuple[str, ...] = ("INSUFFICIENT_SCOPE",)

#: The codes of the contract's versioning group, HTTP 400. They arrive as :class:`ApiError`
#: with the code on ``error_code``. ``UNSUPPORTED_API_VERSION`` means the ``Dominaite-Version``
#: header named a version the API does not know. Nothing ran. ``result["error"]["params"]``
#: carries ``requested`` and ``supported``. Not retryable. This SDK does not send the header.
VERSIONING_ERROR_CODES: Tuple[str, ...] = ("UNSUPPORTED_API_VERSION",)

#: The storefront codes a create call can be refused with, raised as
#: :class:`StorefrontError`. ``STOREFRONT_NOT_WHITELISTED`` and ``STOREFRONT_INACTIVE``
#: are HTTP 409, ``STOREFRONT_MISMATCH`` is HTTP 400; none is retryable. In contract
#: order. Not in :data:`SESSION_REFUSAL_ERROR_CODES`: these are not the 200
#: ``success: false`` shape.
STOREFRONT_ERROR_CODES: Tuple[str, ...] = (
    "STOREFRONT_MISMATCH",
    "STOREFRONT_INACTIVE",
    "STOREFRONT_NOT_WHITELISTED",
)

#: The codes :meth:`DominaiteClient.charge_payment_method` raises as
#: :class:`ChargeError`. ``CHARGE_DECLINED`` (HTTP 402) is deliberately not here: a
#: decline is a charge result with ``status`` ``failed``, not an exception. The two
#: charge limits (HTTP 429) are a :class:`RateLimitError`. The ``AGREEMENT_*`` codes and
#: the two amount caps come only with ``agreement_id``.
CHARGE_ERROR_CODES: Tuple[str, ...] = (
    "PAYMENT_METHOD_NOT_ACTIVE",
    "DUPLICATE_REQUEST",
    "IDEMPOTENCY_KEY_REUSED",
    "CHARGE_OUTCOME_UNKNOWN",
    "CHARGE_FAILED",
    "PAYMENT_METHOD_CHARGES_DISABLED",
    "PAYMENT_PROCESSING_UNAVAILABLE",
    "PAYMENT_METHOD_NOT_FOUND",
    "CHARGE_IN_PROGRESS",
    "CHARGE_CURRENCY_MISMATCH",
    "AGREEMENT_NOT_FOUND",
    "AGREEMENT_METHOD_MISMATCH",
    "AGREEMENT_CONSENT_MISSING",
    "AGREEMENT_CURRENCY_MISMATCH",
    "AGREEMENT_AMOUNT_MISMATCH",
    "CHARGE_AMOUNT_ABOVE_AGREEMENT",
    "AGREEMENT_PERIOD_ALREADY_CHARGED",
    "AGREEMENT_ENDED",
    "AGREEMENT_NOT_STARTED",
    "CHARGE_AMOUNT_ABOVE_CAP",
)

#: The codes :meth:`DominaiteClient.revoke_payment_method` raises as
#: :class:`RevokeError`, in the gateway's own order.
REVOKE_ERROR_CODES: Tuple[str, ...] = ("UPSTREAM_CONTRACT_ERROR", "MERCHANT_API_UNAVAILABLE")

#: The codes the plan and agreement methods raise as :class:`ApiError`. Nothing was
#: created or changed on any of them. ``MERCHANT_API_UNAVAILABLE`` (503) is a
#: :class:`TransportError` that keeps the code.
RECURRING_ERROR_CODES: Tuple[str, ...] = (
    "PLAN_NOT_FOUND",
    "PLAN_NOT_ACTIVE",
    "AGREEMENT_NOT_FOUND",
    "AGREEMENT_ENDED",
    "PAYMENT_METHOD_NOT_FOUND",
    "PAYMENT_METHOD_NOT_ACTIVE",
    "PAYMENT_METHOD_CURRENCY_MISMATCH",
    "PAYMENT_METHOD_CURRENCY_UNKNOWN",
    "MAX_AMOUNT_BELOW_PLAN_AMOUNT",
    "AGREEMENT_CONSENT_REQUIRED",
    "IDEMPOTENCY_KEY_REUSED",
    "MERCHANT_API_UNAVAILABLE",
)

#: The codes the webhook endpoint methods raise as :class:`ApiError`. Nothing new was
#: registered on any of them. ``MERCHANT_API_UNAVAILABLE`` (503) is a
#: :class:`TransportError` that keeps the code.
WEBHOOK_ERROR_CODES: Tuple[str, ...] = (
    "WEBHOOK_NOT_FOUND",
    "WEBHOOK_LIMIT_REACHED",
    "WEBHOOK_ALREADY_REGISTERED",
    "WEBHOOK_URL_REJECTED",
    "IDEMPOTENCY_KEY_REUSED",
    "DUPLICATE_REQUEST",
    "MERCHANT_API_UNAVAILABLE",
)

#: The ``code`` values of one entry in ``result["error"]["validationErrors"]`` on a 400
#: ``VALIDATION_ERROR``. Each names why one field was refused.
FIELD_VALIDATION_CODES: Tuple[str, ...] = (
    "REQUIRED",
    "MIN_VALUE",
    "MAX_LENGTH",
    "INVALID_FORMAT",
    "INVALID_SELECTION",
    "DATE_IN_FUTURE",
    "INVALID_EMAIL",
    "INVALID_CURRENCY",
)

#: The codes :meth:`DominaiteClient.create_refund` and :meth:`DominaiteClient.get_refund`
#: raise as :class:`RefundError`, in contract order. ``REFUND_FAILED`` is not here: a
#: refund that fails is a result with ``status`` ``failed``, not an exception.
REFUND_ERROR_CODES: Tuple[str, ...] = (
    "PAYMENT_NOT_FOUND",
    "REFUND_NOT_FOUND",
    "PAYMENT_NOT_REFUNDABLE",
    "REFUND_AMOUNT_EXCEEDED",
    "IDEMPOTENCY_KEY_REUSED",
    "DUPLICATE_REQUEST",
    "IDEMPOTENCY_KEY_REQUIRED",
)

#: Every code the terminal payment routes answer with, in contract order. Not every one
#: raises :class:`TerminalPaymentError`: ``INSUFFICIENT_SCOPE`` and
#: ``TERMINAL_PAYMENTS_NOT_ENABLED`` are HTTP 403, so they raise
#: :class:`AuthenticationError` like on every route, and ``SERVICE_UNAVAILABLE`` is a 503
#: that the client retries, so it ends as a :class:`TransportError`.
TERMINAL_PAYMENT_ERROR_CODES: Tuple[str, ...] = (
    "TERMINAL_NOT_FOUND",
    "TERMINAL_NOT_IN_POS_MODE",
    "TERMINAL_BUSY",
    "TERMINAL_PAYMENT_CURRENCY_MISMATCH",
    "TERMINAL_PAYMENTS_NOT_ENABLED",
    "TERMINAL_PAYMENT_NO_DEVICE",
    "TERMINAL_PAYMENT_MULTIPLE_DEVICES",
    "TERMINAL_PAYMENT_DEVICE_OFFLINE",
    "IDENTITY_UNAVAILABLE",
    "TERMINAL_PAYMENT_NOT_FOUND",
    "INVALID_CURRENCY",
    "IDEMPOTENCY_KEY_REQUIRED",
    "IDEMPOTENCY_KEY_REUSED",
    "INSUFFICIENT_SCOPE",
    "SERVICE_UNAVAILABLE",
)

#: The terminal payment codes where the same request can succeed later.
_RETRYABLE_TERMINAL_PAYMENT_ERROR_CODES = frozenset({"TERMINAL_BUSY"})

#: The terminal payment codes where the cause can be gone within seconds, so a NEW
#: idempotency key can succeed (``retryWithNewKey`` in the contract).
_RETRY_WITH_NEW_KEY_TERMINAL_PAYMENT_ERROR_CODES = frozenset(
    {"TERMINAL_PAYMENT_DEVICE_OFFLINE", "IDENTITY_UNAVAILABLE"}
)

#: The ``failureCode`` values a failed refund can carry, in contract order. Treat a value
#: that is not listed as ``REFUND_FAILED``.
REFUND_FAILURE_CODES: Tuple[str, ...] = (
    "REFUND_AMOUNT_EXCEEDED",
    "PAYMENT_NOT_REFUNDABLE",
    "REFUND_FAILED",
)

#: The refund codes worth retrying WITH THE SAME idempotency key, and for how many
#: seconds before giving up. Every other refund code is final for that request.
REFUND_RETRY_WINDOWS_SECONDS: Dict[str, int] = {
    "REFUND_NOT_FOUND": 60,
    "DUPLICATE_REQUEST": 120,
}


class DominaiteError(Exception):
    """Base class for every error this SDK raises.

    Catch this if you only care that the payment call failed. Catch the subclasses
    when you want to branch on why.

    ``request_id`` is the id the API gave this call, for support: the
    ``Dominaite-Request-Id`` response header, else ``metadata.requestId`` in the body. It
    is None when no answer arrived (a network failure) or the answer carried no id.
    """

    #: The API's id for this call, or None. Give it to support with the time of the call.
    request_id: Optional[str] = None


class ApiError(DominaiteError):
    """The API answered, but with an unexpected or rejecting response.

    ``error_code`` carries the machine-readable code when the API sent one - notably
    the input validation codes in :data:`VALIDATION_ERROR_CODES`, which arrive as
    HTTP 400 rather than as a business refusal. It is None when the response carried
    no code (an unexpected shape, or a bare 404); branch on it only after checking it
    is set.

    ``result`` is the whole JSON body the API sent ({} when there was none). Read the
    details the gateway attaches there: ``result["error"]["validationErrors"]`` lists the
    fields a 400 refused, and some codes carry ``params`` (for example the existing
    endpoint's ``webhookId`` on ``WEBHOOK_ALREADY_REGISTERED``).
    """

    def __init__(
        self,
        http_status: int,
        message: str,
        error_code: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code
        #: The full JSON body the API sent, for fields not modelled above.
        self.result = result if result is not None else {}
        self.request_id = request_id


class RateLimitError(ApiError):
    """The API answered HTTP 429: you are sending faster than your key is allowed to.

    Current platform limits: **60 requests per minute per API key**, and **120 requests
    per minute per IP address**. Both are sliding windows, and the IP limit is shared
    across every key sending from that address, so a busy host can hit it while each
    individual key is well inside its own budget.

    The SDK does NOT retry this for you, and neither does
    :meth:`DominaiteClient.create_checkout_session_with_retry`. Retrying a 429
    immediately is what turns a short spike into a sustained lockout, and only your code
    knows what else is queued behind this call. Back off, then retry.

    ``error_code`` is ``RATE_LIMIT_EXCEEDED`` for the per-key and per-IP limits. A charge
    can also answer 429 with its own code, and nothing was charged:

    - ``CHARGE_VELOCITY_EXCEEDED``: the card already has the most charges allowed in 24
      hours, or the charge would pass your hourly limit for the currency.
    - ``CHARGE_DECLINE_RATE_EXCEEDED``: this API key collected too many declined charges in
      a short time, so its charge route is locked for a while. Other routes keep working.

    ``retry_after_seconds`` is the whole number of seconds the API asked you to wait,
    taken from the ``Retry-After`` header. Honour it - it is the shortest wait that will
    work. It is None when the API sent no such header (the block after many failed
    authentication attempts from one IP address sends none), or sent it in the HTTP-date
    form (which we do not translate, since a date is only meaningful against the server's
    clock). Fall back to your own backoff in that case::

        try:
            session = client.create_checkout_session(...)
        except RateLimitError as limit:
            time.sleep(limit.retry_after_seconds or 60)

    Subclasses :class:`ApiError`, so existing ``except ApiError`` handlers keep catching
    429s; catch this first when you want to branch on it.
    """

    def __init__(
        self,
        message: str,
        retry_after_seconds: Optional[int] = None,
        error_code: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(429, message, error_code=error_code, result=result, request_id=request_id)
        #: Seconds the API asked you to wait, or None when it did not say.
        self.retry_after_seconds = retry_after_seconds


class StorefrontError(ApiError):
    """The gateway would not open a session for this storefront (website). Nothing was
    created; retrying the same call will get the same answer until the setup changes.

    Branch on ``error_code``:

    - ``STOREFRONT_NOT_WHITELISTED`` (409): the storefront's domain is not yet approved
      by the payment provider. Nothing to fix in your code: ask Dominaite support to
      finish the domain whitelisting, then try again.
    - ``STOREFRONT_INACTIVE`` (409): the storefront was deactivated or deleted. Use an
      API key for an active storefront, or ask support to reactivate it.
    - ``STOREFRONT_MISMATCH`` (400): the API key is bound to a different storefront
      than the request names.

    An idempotency key first used on another storefront is refused with
    ``STOREFRONT_MISMATCH`` too, in the HTTP 200 refusal shape. It is a
    :class:`StorefrontError` as well, with ``http_status`` 200.

    Subclasses :class:`ApiError`, so existing ``except ApiError`` handlers keep
    catching it, with ``http_status`` and ``error_code`` set.
    """


class AuthenticationError(DominaiteError):
    """The API rejected your credentials or signature (HTTP 401), or refused the request
    for this key (HTTP 403). ``http_status`` tells the two apart.

    Not retryable. A 401 is a credential problem - fix the key id, secret, or server
    clock. Machine-readable code on ``error_code``:

    - ``INVALID_API_KEY``: wrong or revoked key id.
    - ``INVALID_SIGNATURE``: your signing is wrong; re-run the test vector.
    - ``TIMESTAMP_OUT_OF_RANGE``: server clock is off; fix NTP, do not retry-loop.
    - ``IP_NOT_ALLOWED``: this key is locked to addresses that don't include yours.

    A 403 is NOT a credential problem: the key and the signature are good, but the key may
    not do this. Do not rotate the key or touch the clock for it:

    - ``INSUFFICIENT_SCOPE``: the key does not hold the scope this route needs. A
      ``payments`` key makes payments and refunds online payments; a reporting key holds
      ``transactions:read``, ``webhooks:manage`` or both; a terminal key holds
      ``terminal-payments`` alone and also calls ping, the contract and the refund
      routes. Use a key with the right scope.
    - ``VERIFY_ONLY_NOT_ENABLED``: ``verify_only`` sessions are not enabled for your
      account. Nothing was created. We switch it on for your account: ask support.
    - ``TERMINAL_PAYMENTS_NOT_ENABLED``: terminal payments are not switched on for the
      terminal's location. Nothing was created. An Owner or Admin of your account switches
      them on in the location's settings.

    ``result`` is the whole JSON body the API sent.
    """

    def __init__(
        self,
        error_code: str,
        message: str,
        http_status: int = 401,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        #: 401 for a credential failure, 403 for a key that may not do this.
        self.http_status = http_status
        #: The full JSON body the API sent, for fields not modelled above.
        self.result = result if result is not None else {}
        self.request_id = request_id


class CheckoutRefusedError(DominaiteError):
    """The gateway understood the request but refused to open a checkout session.

    Branch on ``error_code``:

    - ``PAYMENT_PROCESSING_UNAVAILABLE``: card payments are off right now; retry later.
    - ``DUPLICATE_REQUEST``: a session for this idempotency key is already open.
    - ``ALREADY_PROCESSED``: this idempotency key's payment already completed.
    - ``PRIOR_ATTEMPT_FAILED``: a prior attempt with this key failed terminally; use a fresh key.
    - ``IDEMPOTENCY_KEY_REUSED``: same key sent with a DIFFERENT body; use a fresh key.

    On a replay refusal the API also tells you WHICH payment your key collided with,
    on ``transaction_id``. That is the recovery path: read it with
    :meth:`DominaiteClient.get_status` to find out what the earlier attempt did,
    rather than minting a second payment for the same order::

        try:
            session = client.create_checkout_session(...)
        except CheckoutRefusedError as refusal:
            if refusal.transaction_id:
                status = client.get_status(refusal.transaction_id)

    ``transaction_id`` is None when the API did not name one - notably the
    concurrent-race ``DUPLICATE_REQUEST``, which knows a key was taken but not yet
    by which row. Always check before using it.
    """

    def __init__(
        self,
        error_code: str,
        message: str,
        transaction_id: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.transaction_id = transaction_id
        #: The full unwrapped refusal payload, for fields not modelled above.
        self.result = result if result is not None else {}
        self.request_id = request_id


class ChargeError(DominaiteError):
    """The gateway answered a charge with an error code instead of a charge result.

    The HTTP status is on ``http_status``, the machine-readable code on ``error_code``
    and the charge row the gateway attached (when it did) on ``charge``, with
    ``transaction_id`` as a shortcut to its ``transactionId``. Branch on ``error_code``:

    - ``CHARGE_OUTCOME_UNKNOWN`` (502): the provider gave no verdict and the charge MAY
      have happened. ``charge`` is set: poll :meth:`DominaiteClient.get_status` with
      ``transaction_id`` or wait for the webhook. Never retry under a new key.
    - ``CHARGE_FAILED`` (502): nothing was charged. ``charge`` is set when a row exists
      (its ``declineClass`` and ``declineCode`` are None), None when the provider
      refused before one.
    - ``PAYMENT_METHOD_NOT_ACTIVE`` (409): the method is revoked, expired or retired;
      bring the customer back for a hosted session with ``save_card=True``.
    - ``DUPLICATE_REQUEST`` (409): a request with this key is still in flight; retry
      with the SAME key in a moment.
    - ``IDEMPOTENCY_KEY_REUSED`` (422): same key, different body or method; a bug on
      your side.
    - ``PAYMENT_PROCESSING_UNAVAILABLE`` (503): nothing was charged; retry later with the
      SAME key.
    - ``PAYMENT_METHOD_CHARGES_DISABLED`` (503): nothing was charged. If we never switched
      stored-card charges on for your account, a retry does not help: ask Dominaite support.
      If they are on, retry later with the SAME idempotency key. The code is the same in
      both cases.
    - ``PAYMENT_METHOD_NOT_FOUND`` or ``AGREEMENT_NOT_FOUND`` (404): the id is not yours
      or does not exist. Nothing was charged.

    :data:`CHARGE_ERROR_CODES` lists every code, the agreement checks included.

    ``result`` is the whole envelope the gateway sent, for fields not modelled above.
    """

    def __init__(
        self,
        http_status: int,
        error_code: str,
        message: str,
        charge: Optional[Dict[str, Any]] = None,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code
        #: The charge row the gateway attached to its answer, when it did.
        self.charge = charge
        #: ``charge["transactionId"]`` when ``charge`` is set, for polling.
        self.transaction_id = charge.get("transactionId") if charge else None
        #: The full envelope, for fields not modelled above.
        self.result = result if result is not None else {}
        self.request_id = request_id


class RevokeError(DominaiteError):
    """The gateway refused to revoke a stored payment method. Nothing changed.

    Branch on ``error_code``:

    - ``MERCHANT_API_UNAVAILABLE`` (503): the provider is unavailable or throttling;
      retry later.
    - ``UPSTREAM_CONTRACT_ERROR`` (502): the provider refused the deletion for a reason
      a retry will not fix; contact support with the payment method id.

    An id that is not yours is still the generic :class:`ApiError` with
    ``http_status`` 404.
    """

    def __init__(
        self,
        http_status: int,
        error_code: str,
        message: str,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code
        #: The full envelope, for fields not modelled above.
        self.result = result if result is not None else {}
        self.request_id = request_id


class RefundError(ApiError):
    """The gateway answered a refund call with an error code instead of a refund.

    ``http_status`` and ``error_code`` say what happened, ``retryable`` whether the same
    call WITH THE SAME idempotency key can succeed later, and ``retry_stop_after_seconds``
    how long to keep trying (None when not retryable). Branch on ``error_code``:

    - ``PAYMENT_NOT_FOUND`` (404): no payment of the kind your key refunds with this id
      under your account. A payments key sees online payments only. A terminal key sees
      only the sales its own terminal payments started, and only once the terminal payment
      shows ``transaction``. Not retryable.
    - ``REFUND_NOT_FOUND`` (404, :meth:`DominaiteClient.get_refund` only): right after the
      202 the refund may not be picked up yet. Retryable for up to 60 seconds; after that
      the id is unknown.
    - ``PAYMENT_NOT_REFUNDABLE`` (422): not paid, already fully refunded, or everything
      left is already being refunded. Nothing was queued and the key is not burnt.
    - ``REFUND_AMOUNT_EXCEEDED`` (422): more than what is left to refund, counting refunds
      in progress; the message names the amount left. Nothing was queued and the key is
      not burnt.
    - ``IDEMPOTENCY_KEY_REUSED`` (422): the key was first used for a different amount,
      reason or payment. Use a fresh key for a genuinely new refund.
    - ``DUPLICATE_REQUEST`` (409): a request with this key is being processed right now.
      Retry with the SAME key after a second, for up to 120 seconds.
    - ``IDEMPOTENCY_KEY_REQUIRED`` (400): the key is missing or too long.

    A 5xx is a :class:`TransportError` instead: nothing was queued, retry with the same
    key. Subclasses :class:`ApiError`, so ``except ApiError`` still catches it.
    ``result`` is the whole envelope the gateway sent.
    """

    def __init__(
        self,
        http_status: int,
        error_code: str,
        message: str,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(
            http_status, message, error_code=error_code, result=result, request_id=request_id
        )
        #: Seconds to keep retrying with the same key, or None when retrying cannot help.
        self.retry_stop_after_seconds = REFUND_RETRY_WINDOWS_SECONDS.get(error_code)
        #: True when the same call with the same key can still succeed.
        self.retryable = self.retry_stop_after_seconds is not None


class TerminalPaymentError(ApiError):
    """A terminal payment route answered with an error code instead of a payment.

    ``http_status`` and ``error_code`` say what happened, ``retryable`` whether the
    same request can succeed later, and ``retry_with_new_key`` whether a new request with
    a NEW key can succeed soon. Branch on ``error_code``:

    - ``TERMINAL_BUSY`` (409, retryable): another request on this terminal is pending or
      claimed. Nothing was created. Read your own earlier attempt instead of sending
      again, or retry with the SAME key once the other request ended, for at most 390
      seconds. The client never retries it for you.
    - ``TERMINAL_NOT_FOUND`` (404), ``TERMINAL_NOT_IN_POS_MODE`` (409),
      ``TERMINAL_PAYMENT_CURRENCY_MISMATCH`` (422), ``INVALID_CURRENCY`` (400): fix the
      request. Nothing was created.
    - ``TERMINAL_PAYMENT_NO_DEVICE``, ``TERMINAL_PAYMENT_MULTIPLE_DEVICES``,
      ``TERMINAL_PAYMENT_DEVICE_OFFLINE`` (409) and ``IDENTITY_UNAVAILABLE`` (503): the
      request was created and at once cancelled. The same key answers that cancelled
      request. Fix the cause, then use a NEW key. ``TERMINAL_PAYMENT_DEVICE_OFFLINE`` means
      the app showed no sign of life for 2 minutes: if the terminal was only asleep, wake
      it and retry AT ONCE with a NEW key, otherwise check first that it is on with the
      app open. ``IDENTITY_UNAVAILABLE`` is not retried by the client.
    - ``IDEMPOTENCY_KEY_REUSED`` (422): the key was first used for another tid, amount,
      currency or reference. ``IDEMPOTENCY_KEY_REQUIRED`` (400): the key was missing or
      too long.
    - ``TERMINAL_PAYMENT_NOT_FOUND`` (404, read): no request with this id under your
      account.

    The 403 codes ``INSUFFICIENT_SCOPE`` and ``TERMINAL_PAYMENTS_NOT_ENABLED`` raise
    :class:`AuthenticationError`, and a 503 ``SERVICE_UNAVAILABLE`` raises
    :class:`TransportError` (retried with the same key first). Subclasses
    :class:`ApiError`, so ``except ApiError`` still catches it. ``result`` is the whole
    envelope the gateway sent.
    """

    def __init__(
        self,
        http_status: int,
        error_code: str,
        message: str,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(
            http_status, message, error_code=error_code, result=result, request_id=request_id
        )
        #: True when the same request can succeed later (``TERMINAL_BUSY``).
        self.retryable = error_code in _RETRYABLE_TERMINAL_PAYMENT_ERROR_CODES
        #: True when the request was cancelled and the cause may be gone soon, so a new
        #: request with a NEW idempotency key can succeed (``TERMINAL_PAYMENT_DEVICE_OFFLINE``,
        #: ``IDENTITY_UNAVAILABLE``). Never reuse the key.
        self.retry_with_new_key = error_code in _RETRY_WITH_NEW_KEY_TERMINAL_PAYMENT_ERROR_CODES


class WebhookVerificationError(DominaiteError):
    """An incoming webhook is not authentic, or not fresh.

    Raised by :func:`dominaite.verify_webhook`. Never process the body after this -
    respond 400 and drop it. Machine-readable code on ``error_code``:

    - ``MALFORMED_SIGNATURE``: the header is missing, or not ``t=...,v1=...``. Usually
      the wrong header was read, or a proxy rewrote it.
    - ``INVALID_SIGNATURE``: wrong endpoint secret, or the body was modified. Also what
      you get when the body was re-serialized before verifying instead of passed raw,
      or when the raw bytes are not UTF-8 at all (we sign UTF-8, so they cannot be ours).
    - ``TIMESTAMP_OUT_OF_RANGE``: the signature is genuine but too old or too far in the
      future - a replay, or your server clock has drifted. Fix NTP; do not widen the
      tolerance to make it go away.
    - ``INVALID_PAYLOAD``: signed correctly but not a JSON object.
    """

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class TransportError(DominaiteError):
    """Network-level failure or a 5xx.

    The request may or may not have reached the API. Safe to retry WITH THE SAME
    idempotency key; a retried key never creates a second payment.

    On a 5xx the API answered, so ``http_status`` is set and ``error_code`` carries the
    code it sent (``MERCHANT_API_UNAVAILABLE``, ``INTERNAL_ERROR``), None when it sent
    none. ``result`` is the whole JSON body. All three are None or {} on a network
    failure, where no answer arrived.
    """

    def __init__(
        self,
        message: str,
        http_status: Optional[int] = None,
        error_code: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
        *,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        #: The 5xx status, or None when no answer arrived.
        self.http_status = http_status
        #: The code the API sent with the 5xx, or None.
        self.error_code = error_code
        #: The full JSON body the API sent, for fields not modelled above.
        self.result = result if result is not None else {}
        self.request_id = request_id
