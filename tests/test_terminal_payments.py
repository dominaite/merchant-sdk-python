"""Register payments (terminal payments): what the client sends and how it reads the answers.

``terminal-payments-contract.json`` is the ``terminalPayments`` block of the live
integration contract. The constants are pinned to it.
"""

import email
import io
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from dominaite import (
    PAYMENT_STATUSES,
    REGISTER_PAYMENT_FINAL_STATUSES,
    REGISTER_PAYMENT_STATUSES,
    TERMINAL_PAYMENT_ERROR_CODES,
    TERMINAL_PAYMENT_STATUSES,
    TERMINAL_PAYMENTS_PATH,
    ApiError,
    AuthenticationError,
    DominaiteClient,
    ErrorCode,
    RegisterPaymentStatus,
    TerminalPaymentError,
    TransportError,
    is_paid,
    is_terminal,
    sign_request,
)

CONTRACT = json.loads(
    (Path(__file__).resolve().parent / "terminal-payments-contract.json").read_text("utf-8")
)

KEY_ID = "dmk_0123456789abcdef0123456789abcdef"
SECRET = "dms_0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
BASE_URL = "https://dev.example.test/payments"
PAYMENT_ID = "3f2b8c1e-9a4d-4e6f-8b7a-1c2d3e4f5a6b"
SALE_KEY = "terminal-receipt-1042-10100-EUR"
PATH = "/merchant-api/terminal-payments"

PENDING = {
    "id": PAYMENT_ID,
    "status": "pending",
    "tid": "T0001234",
    "amount": 10100,
    "currency": "EUR",
    "reference": "receipt-1042",
    "terminalReference": "TP0123456789ABCDEF",
    "createdAt": "2026-12-01T10:00:00Z",
    "expiresAt": "2026-12-01T10:01:30Z",
}
CREATE = dict(
    tid="T0001234",
    amount=10100,
    currency="EUR",
    reference="receipt-1042",
    idempotency_key=SALE_KEY,
)


class _Recorder:
    """Stands in for the client's opener. Each call takes the next outcome, the last repeats.

    An outcome is (status, payload) or an exception. ``timeouts`` holds the socket timeout
    of each call.
    """

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.timeouts = []
        #: Runs before each answer. A test moves its fake clock here.
        self.before = None

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        if self.before is not None:
            self.before()
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        status, payload = outcome
        raw = json.dumps(payload).encode("utf-8")
        if status >= 400:
            raise urllib.error.HTTPError(
                request.full_url, status, "error", email.message_from_string(""), io.BytesIO(raw)
            )
        return _Response(status, raw)

    @property
    def last(self):
        return self.requests[-1]


class _Response:
    def __init__(self, status, raw):
        self.status = status
        self.headers = email.message_from_string("")
        self._body = io.BytesIO(raw)

    def read(self, amount=None):
        return self._body.read() if amount is None else self._body.read(amount)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def sleeps():
    return []


@pytest.fixture
def client(sleeps):
    # The default retry policy stays on; only the waits are recorded, not slept.
    return DominaiteClient(
        KEY_ID, SECRET, base_url=BASE_URL, sleep=sleeps.append, on_warning=lambda message: None
    )


@pytest.fixture
def urlopen(monkeypatch):
    def install(*outcomes):
        recorder = _Recorder(*outcomes)
        monkeypatch.setattr(
            urllib.request.OpenerDirector,
            "open",
            lambda _self, request, timeout=None: recorder(request, timeout=timeout),
        )
        return recorder

    return install


def ok(data, status=200):
    return (status, {"success": True, "data": data})


def refused(status, code, message="refused"):
    return (status, {"success": False, "error": {"code": code, "message": message}})


def headers_of(request):
    return {name.lower(): value for name, value in request.headers.items()}


class FakeClock:
    """A monotonic clock that only moves when a test says so."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr("dominaite.client.time.monotonic", fake)
    return fake


# --- create ------------------------------------------------------------------


def test_create_posts_the_sale_to_the_terminal_payments_path_signed_with_its_key(client, urlopen):
    recorder = urlopen(ok(PENDING, 201))

    payment = client.create_terminal_payment(**CREATE)

    assert payment["id"] == PAYMENT_ID
    assert payment["status"] == "pending"
    assert len(recorder.requests) == 1
    request = recorder.last
    headers = headers_of(request)
    assert TERMINAL_PAYMENTS_PATH == PATH == CONTRACT["createPath"]
    assert request.full_url == BASE_URL + PATH
    assert request.get_method() == "POST"
    body = request.data.decode("utf-8")
    assert body == '{"tid":"T0001234","amount":10100,"currency":"EUR","reference":"receipt-1042"}'
    assert headers["idempotency-key"] == SALE_KEY
    assert headers["x-signature"] == sign_request(
        SECRET, headers["x-timestamp"], "POST", PATH, SALE_KEY, body
    )


def test_a_create_without_a_reference_sends_no_reference_key(client, urlopen):
    recorder = urlopen(ok({k: v for k, v in PENDING.items() if k != "reference"}, 201))

    payment = client.create_terminal_payment(
        tid="T0001234", amount=10100, currency="EUR", idempotency_key=SALE_KEY
    )

    assert recorder.last.data.decode("utf-8") == '{"tid":"T0001234","amount":10100,"currency":"EUR"}'
    assert "reference" not in payment


def test_a_replay_of_the_same_key_answers_the_same_payment_with_the_same_bytes(client, urlopen):
    recorder = urlopen(ok(PENDING, 201), ok(PENDING, 200))

    first = client.create_terminal_payment(**CREATE)
    replay = client.create_terminal_payment(**CREATE)

    assert replay["id"] == first["id"]
    assert recorder.requests[0].data == recorder.requests[1].data
    assert (
        headers_of(recorder.requests[0])["idempotency-key"]
        == headers_of(recorder.requests[1])["idempotency-key"]
    )


def test_a_create_is_sent_again_with_the_same_key_and_body_after_a_network_failure_or_503(
    client, urlopen
):
    recorder = urlopen(
        urllib.error.URLError("connection reset"),
        refused(503, "SERVICE_UNAVAILABLE"),
        ok(PENDING, 201),
    )

    payment = client.create_terminal_payment(**CREATE)

    assert payment["id"] == PAYMENT_ID
    assert len(recorder.requests) == 3
    assert len({(r.data, headers_of(r)["idempotency-key"]) for r in recorder.requests}) == 1


def test_identity_unavailable_is_the_routes_own_answer_and_is_not_retried(client, urlopen):
    recorder = urlopen(refused(503, "IDENTITY_UNAVAILABLE"))

    with pytest.raises(TerminalPaymentError) as caught:
        client.create_terminal_payment(**CREATE)

    assert caught.value.error_code == "IDENTITY_UNAVAILABLE"
    assert caught.value.http_status == 503
    assert caught.value.retryable is False
    assert len(recorder.requests) == 1


def test_service_unavailable_ends_as_a_transport_error_after_the_retries(client, urlopen):
    recorder = urlopen(refused(503, "SERVICE_UNAVAILABLE"))

    with pytest.raises(TransportError) as caught:
        client.create_terminal_payment(**CREATE)

    assert caught.value.error_code == "SERVICE_UNAVAILABLE"
    assert len(recorder.requests) == 3


def test_terminal_busy_surfaces_with_its_code_and_is_sent_once(client, urlopen):
    recorder = urlopen(refused(409, "TERMINAL_BUSY", "busy"))

    with pytest.raises(TerminalPaymentError) as caught:
        client.create_terminal_payment(**CREATE)

    assert caught.value.error_code == "TERMINAL_BUSY"
    assert caught.value.http_status == 409
    assert caught.value.retryable is True
    assert isinstance(caught.value, ApiError)
    assert len(recorder.requests) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"idempotency_key": None},
        {"idempotency_key": ""},
        {"tid": ""},
        {"tid": "   "},
        {"tid": "T" * 51},
        {"amount": 0},
        {"amount": -5},
        {"amount": 10.5},
        {"amount": True},
        {"currency": "eur"},
        {"currency": ""},
        {"reference": "r" * 65},
        {"reference": 7},
    ],
)
def test_create_refuses_a_bad_argument_before_it_sends(client, urlopen, bad):
    recorder = urlopen(ok(PENDING, 201))

    with pytest.raises(ValueError):
        client.create_terminal_payment(**dict(CREATE, **bad))

    assert recorder.requests == []


def test_create_sends_extra_fields_signed(client, urlopen):
    recorder = urlopen(ok(PENDING, 201))

    client.create_terminal_payment(**dict(CREATE, extra={"futureField": 1}))

    body = recorder.last.data.decode("utf-8")
    assert body.endswith(',"futureField":1}')
    headers = headers_of(recorder.last)
    assert headers["x-signature"] == sign_request(
        SECRET, headers["x-timestamp"], "POST", PATH, SALE_KEY, body
    )


# --- read --------------------------------------------------------------------


def test_read_signs_the_lowercase_path_and_puts_wait_seconds_in_the_query_only(client, urlopen):
    recorder = urlopen(ok(dict(PENDING, status="claimed")))

    payment = client.get_terminal_payment(PAYMENT_ID.upper(), wait_seconds=25)
    client.get_terminal_payment(PAYMENT_ID)

    path = PATH + "/" + PAYMENT_ID
    assert CONTRACT["statusPathTemplate"].replace("{id}", PAYMENT_ID) == path
    assert payment["status"] == "claimed"
    first, second = recorder.requests
    assert first.full_url == BASE_URL + path + "?waitSeconds=25"
    assert first.get_method() == "GET"
    headers = headers_of(first)
    assert "idempotency-key" not in headers
    assert first.data is None
    assert headers["x-signature"] == sign_request(SECRET, headers["x-timestamp"], "GET", path, "", "")
    assert second.full_url == BASE_URL + path


def test_wait_seconds_is_a_whole_number_from_0_to_the_contract_maximum_and_the_id_a_uuid(
    client, urlopen
):
    recorder = urlopen(ok(PENDING))
    maximum = CONTRACT["maxWaitSeconds"]

    client.get_terminal_payment(PAYMENT_ID, wait_seconds=0)
    client.get_terminal_payment(PAYMENT_ID, wait_seconds=maximum)
    assert len(recorder.requests) == 2

    for bad in (maximum + 1, -1, 1.5, float("nan"), "5", True):
        with pytest.raises(ValueError):
            client.get_terminal_payment(PAYMENT_ID, wait_seconds=bad)
    for bad_id in ("not-a-uuid", "../ping", ""):
        with pytest.raises(ValueError):
            client.get_terminal_payment(bad_id)
    assert len(recorder.requests) == 2


def test_a_long_poll_is_not_cut_by_a_small_client_timeout_but_a_plain_read_keeps_it(urlopen):
    recorder = urlopen(ok(PENDING))
    short = DominaiteClient(KEY_ID, SECRET, base_url=BASE_URL, timeout=2.0)

    short.get_terminal_payment(PAYMENT_ID, wait_seconds=25)
    short.get_terminal_payment(PAYMENT_ID)
    short.get_terminal_payment(PAYMENT_ID, wait_seconds=0)
    long_default = DominaiteClient(KEY_ID, SECRET, base_url=BASE_URL, timeout=60.0)
    long_default.get_terminal_payment(PAYMENT_ID, wait_seconds=25)

    # waitSeconds + 10 s for that call only; a larger client timeout is kept.
    assert recorder.timeouts == [35.0, 2.0, 10.0, 60.0]


def test_a_missing_terminal_payment_on_a_read_is_a_terminal_payment_error(client, urlopen):
    urlopen(refused(404, "TERMINAL_PAYMENT_NOT_FOUND"))

    with pytest.raises(TerminalPaymentError) as caught:
        client.get_terminal_payment(PAYMENT_ID)

    assert caught.value.error_code == "TERMINAL_PAYMENT_NOT_FOUND"
    assert caught.value.retryable is False


# --- wait --------------------------------------------------------------------


def test_wait_loops_the_long_poll_until_the_status_is_final(client, urlopen):
    transaction = {"id": "txn-1", "status": "succeeded", "linkedAt": "2026-12-01T10:00:09Z"}
    recorder = urlopen(
        ok(PENDING),
        ok(dict(PENDING, status="claimed")),
        ok(dict(PENDING, status="claimed")),
        ok(dict(PENDING, status="approved", transaction=transaction)),
    )

    payment = client.wait_for_terminal_payment(PAYMENT_ID)

    assert payment["status"] == "approved"
    assert payment["transaction"] == transaction
    assert payment["transaction"]["status"] == "succeeded"
    assert len(recorder.requests) == 4
    for request in recorder.requests:
        assert request.full_url == (
            BASE_URL + PATH + "/" + PAYMENT_ID + "?waitSeconds=" + str(CONTRACT["maxWaitSeconds"])
        )


def test_wait_returns_on_every_final_status_unknown_included_and_never_raises(client, urlopen):
    for status in CONTRACT["finalStatuses"]:
        recorder = urlopen(ok(dict(PENDING, status="claimed")), ok(dict(PENDING, status=status, result={})))

        payment = client.wait_for_terminal_payment(PAYMENT_ID)

        assert payment["status"] == status
        assert len(recorder.requests) == 2, status


def test_wait_stops_at_its_limit_and_returns_the_last_payment_it_read(client, urlopen, clock):
    recorder = urlopen(ok(dict(PENDING, status="claimed")))
    # Each read takes 30 s of the fake clock and the answer is never final.
    recorder.before = lambda: setattr(clock, "now", clock.now + 30.0)

    payment = client.wait_for_terminal_payment(PAYMENT_ID, give_up_after_seconds=100)

    assert payment["status"] == "claimed"
    # Reads start at 0, 30, 60 and 90 s. The fourth ends past the limit, so it is the last.
    assert len(recorder.requests) == 4
    # A poll never holds longer than the time that is left.
    assert [r.full_url.rsplit("=", 1)[1] for r in recorder.requests] == ["25", "25", "25", "10"]


def test_a_limit_of_zero_reads_once(client, urlopen):
    recorder = urlopen(ok(dict(PENDING, status="claimed")))

    payment = client.wait_for_terminal_payment(PAYMENT_ID, give_up_after_seconds=0)

    assert payment["status"] == "claimed"
    assert len(recorder.requests) == 1
    assert recorder.last.full_url.endswith("?waitSeconds=0")


@pytest.mark.parametrize("bad", [-1, float("inf"), float("nan"), "5", True, None])
def test_wait_refuses_a_bad_limit_before_it_sends(client, urlopen, bad):
    recorder = urlopen(ok(PENDING))

    with pytest.raises(ValueError):
        client.wait_for_terminal_payment(PAYMENT_ID, give_up_after_seconds=bad)

    assert recorder.requests == []


def test_a_read_that_comes_back_at_once_without_a_final_status_is_followed_by_a_pause(
    client, urlopen, sleeps, clock
):
    urlopen(ok(PENDING), ok(PENDING), ok(dict(PENDING, status="approved")))

    client.wait_for_terminal_payment(PAYMENT_ID)

    # The clock never moved, so both reads were instant: one pause of 1 s after each.
    assert sleeps == [1.0, 1.0]


def test_a_read_that_took_its_time_is_not_followed_by_a_pause(client, urlopen, sleeps, clock):
    recorder = urlopen(ok(PENDING), ok(dict(PENDING, status="approved")))
    recorder.before = lambda: setattr(clock, "now", clock.now + 25.0)

    client.wait_for_terminal_payment(PAYMENT_ID)

    assert len(recorder.requests) == 2
    assert sleeps == []


def test_a_failing_read_in_the_middle_propagates_its_error(client, urlopen):
    urlopen(ok(dict(PENDING, status="claimed")), refused(404, "TERMINAL_PAYMENT_NOT_FOUND"))

    with pytest.raises(TerminalPaymentError) as caught:
        client.wait_for_terminal_payment(PAYMENT_ID)

    assert caught.value.error_code == "TERMINAL_PAYMENT_NOT_FOUND"


# --- statuses, parsing -------------------------------------------------------


def test_a_status_this_sdk_does_not_know_comes_back_as_sent_and_keeps_the_wait_going(client, urlopen):
    future = dict(
        PENDING, status="on_hold", futureField={"nested": True}, result={"resultCode": "00", "futureMember": 1}
    )
    recorder = urlopen(ok(future, 201), ok(future), ok(future), ok(dict(future, status="approved")))

    created = client.create_terminal_payment(**CREATE)
    assert created["status"] == "on_hold"
    assert created["futureField"] == {"nested": True}
    assert created["result"]["futureMember"] == 1

    assert client.get_terminal_payment(PAYMENT_ID)["status"] == "on_hold"

    # on_hold is not final, so the wait read again and ended on the approved one.
    waited = client.wait_for_terminal_payment(PAYMENT_ID)
    assert waited["status"] == "approved"
    assert len(recorder.requests) == 4


def test_a_cancelled_payment_exposes_its_cancel_reason_on_a_read_and_on_a_replay(client, urlopen):
    cancelled = dict(PENDING, status="cancelled", cancelReason="TERMINAL_PAYMENT_DEVICE_OFFLINE")
    urlopen(ok(cancelled, 200), ok(cancelled, 200))

    replay = client.create_terminal_payment(**CREATE)
    read = client.get_terminal_payment(PAYMENT_ID)

    assert replay["cancelReason"] == "TERMINAL_PAYMENT_DEVICE_OFFLINE"
    assert read["cancelReason"] == "TERMINAL_PAYMENT_DEVICE_OFFLINE"


def test_a_payment_without_a_cancel_reason_gives_none_and_an_unknown_one_is_kept(client, urlopen):
    urlopen(ok(PENDING), ok(dict(PENDING, status="cancelled", cancelReason="SOMETHING_NEW")))

    assert client.get_terminal_payment(PAYMENT_ID).get("cancelReason") is None
    assert client.get_terminal_payment(PAYMENT_ID)["cancelReason"] == "SOMETHING_NEW"


def test_absent_optional_fields_stay_absent_and_an_empty_result_stays_empty(client, urlopen):
    bare = {k: v for k, v in PENDING.items() if k != "reference"}
    urlopen(ok(dict(bare, status="unknown", result={})))

    payment = client.get_terminal_payment(PAYMENT_ID)

    for key in ("reference", "claimedAt", "completedAt", "transaction"):
        assert key not in payment
    assert payment["result"] == {}


@pytest.mark.parametrize(
    "data",
    [
        {k: v for k, v in PENDING.items() if k != "status"},
        {k: v for k, v in PENDING.items() if k != "id"},
        dict(PENDING, status=7),
        dict(PENDING, id=7),
    ],
    ids=["no status", "no id", "status not a string", "id not a string"],
)
def test_an_answer_without_a_string_id_and_status_is_an_api_error(client, urlopen, data):
    urlopen(ok(data))

    with pytest.raises(ApiError) as caught:
        client.get_terminal_payment(PAYMENT_ID)
    assert caught.value.error_code == "UNEXPECTED_RESPONSE"
    with pytest.raises(ApiError):
        client.wait_for_terminal_payment(PAYMENT_ID)


def test_a_result_carries_the_request_id(client, urlopen):
    from dominaite import request_id_of

    urlopen((200, {"success": True, "data": PENDING, "metadata": {"requestId": "req-1"}}))

    assert request_id_of(client.get_terminal_payment(PAYMENT_ID)) == "req-1"


# --- errors ------------------------------------------------------------------


def test_each_outcome_of_the_contract_arrives_as_the_error_the_sdk_documents(client, urlopen):
    for outcome in CONTRACT["outcomes"]:
        code, status = outcome["code"], outcome["httpStatus"]
        recorder = urlopen(refused(status, code))

        with pytest.raises((ApiError, AuthenticationError, TransportError)) as caught:
            client.create_terminal_payment(**CREATE)

        error = caught.value
        assert error.error_code == code, code
        if status == 403:
            assert isinstance(error, AuthenticationError), code
            assert error.http_status == 403
            assert len(recorder.requests) == 1
        elif code == "SERVICE_UNAVAILABLE":
            assert isinstance(error, TransportError)
            assert len(recorder.requests) == 3, "retried with the same key"
        else:
            assert isinstance(error, TerminalPaymentError), code
            assert error.http_status == status, code
            assert error.retryable is (code == "TERMINAL_BUSY"), code
            assert error.retry_with_new_key is bool(outcome.get("retryWithNewKey")), code
            assert len(recorder.requests) == 1, "not sent again"


def test_403_terminal_payments_not_enabled_says_what_to_switch_on(client, urlopen):
    urlopen(refused(403, "TERMINAL_PAYMENTS_NOT_ENABLED"))

    with pytest.raises(AuthenticationError) as caught:
        client.create_terminal_payment(**CREATE)

    assert caught.value.http_status == 403
    assert "location" in str(caught.value)
    assert "Owner or Admin" in str(caught.value)


def test_a_plain_404_with_no_code_stays_the_generic_api_error(client, urlopen):
    urlopen((404, {"success": False}))

    with pytest.raises(ApiError) as caught:
        client.create_terminal_payment(**CREATE)

    assert not isinstance(caught.value, TerminalPaymentError)
    assert caught.value.http_status == 404


# --- constants ---------------------------------------------------------------


def test_the_status_final_status_and_error_code_lists_are_the_contract_lists_in_order():
    assert list(REGISTER_PAYMENT_STATUSES) == [entry["value"] for entry in CONTRACT["statuses"]]
    assert list(REGISTER_PAYMENT_FINAL_STATUSES) == CONTRACT["finalStatuses"]
    assert list(TERMINAL_PAYMENT_ERROR_CODES) == [entry["code"] for entry in CONTRACT["outcomes"]]
    assert [member.value for member in RegisterPaymentStatus] == list(REGISTER_PAYMENT_STATUSES)
    assert set(REGISTER_PAYMENT_FINAL_STATUSES) <= set(REGISTER_PAYMENT_STATUSES)
    for code in TERMINAL_PAYMENT_ERROR_CODES:
        assert getattr(ErrorCode, code) == code


def test_the_register_lists_are_separate_from_the_online_lists_which_stay_as_they_were():
    assert sorted(PAYMENT_STATUSES) == [
        "abandoned", "cancelled", "disputed", "failed", "partially_refunded", "pending",
        "processing", "refunded", "requires_capture", "succeeded",
    ]
    assert sorted(TERMINAL_PAYMENT_STATUSES) == [
        "abandoned", "cancelled", "failed", "partially_refunded", "refunded", "succeeded",
    ]
    assert [status for status in PAYMENT_STATUSES if is_paid(status)] == ["succeeded"]
    # cancelled is in both lists with another meaning, so a register payment never uses
    # is_terminal().
    assert "cancelled" in REGISTER_PAYMENT_FINAL_STATUSES and is_terminal("cancelled")
    for status in ("claimed", "approved", "declined", "unknown", "expired"):
        assert status not in PAYMENT_STATUSES, status
