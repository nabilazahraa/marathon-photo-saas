"""P5-002 verified payment webhooks on restricted LOGINs, real RLS and the free test-mode
adapter (no money moves).

Covers: only a verified callback marks an order paid and grants entitlements; spoofed
success, forged or foreign locators and bad signatures grant nothing; duplicate and
concurrent callbacks have one effect; amount, currency, merchant and order checks; replay
window; failed and cancelled payments; duplicate captures flagged for refund;
reconciliation findings; test-mode selection and refusal in production; no webhook
content in logs or errors.
"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import sql
from test_orders import PACKAGE, _as_app, order, participant, session_for, single
from test_orders import orders_case as _orders_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.payfast import PayFastAdapter, PayFastSimulator
from marathon_api.payment_reconciliation import reconcile
from marathon_api.payment_webhook_routes import issue_webhook_endpoint
from marathon_api.payments import (
    FreeTestModeAdapter,
    MerchantLocators,
    ProviderPayment,
    configured_payment_adapter,
    install_payment_adapter,
)
from marathon_api.settings import Settings


@pytest.fixture
def pay_case(request):
    w = request.getfixturevalue("_orders_case")
    w["merchant"], w["merchant_ref"] = sql(
        """SELECT m.id, m.provider_merchant_reference FROM marathon.event_payment_settings s
           JOIN marathon.merchant_accounts m ON m.id = s.merchant_account_id
           WHERE s.organization_id=%s AND s.event_id=%s""",
        (w["org"], w["event"]),
    )[0]
    w["locator"] = issue_webhook_endpoint(w["context"], w["org"], w["merchant"], "test")
    return w


def checked_out(w, items=None, token=None):
    token = token or session_for(w, w["runner"])
    view = order(w, token, items or [single(w)]).json()["order"]
    assert participant(w, "POST", f"orders/{view['id']}/checkout", token).status_code == 200
    attempt = sql(
        "SELECT id, provider_payment_reference, amount_minor FROM marathon.payment_attempts "
        "WHERE order_id=%s",
        (view["id"],),
    )[0]
    return view, attempt, token


def signed(w, attempt, kind="payment.succeeded", **overrides):
    values = {
        "merchant_account_id": w["merchant"],
        "provider_merchant_reference": w["merchant_ref"],
        "provider_payment_reference": attempt[1],
        "kind": kind,
        "amount_minor": attempt[2],
        "currency": "USD",
        "payment_attempt_id": attempt[0],
    }
    values.update(overrides)
    return w["payments"].event(**values)


def post(w, body, headers, *, locator=None, provider="test"):
    return w["client"].post(
        f"/v1/webhooks/payments/{provider}/{locator or w['locator']}",
        content=body,
        headers={**headers, "content-type": "application/json"},
    )


def deliver(w, attempt, kind="payment.succeeded", **overrides):
    return post(w, *signed(w, attempt, kind, **overrides))


def status(table, column, value):
    return sql(f"SELECT status FROM marathon.{table} WHERE {column}=%s", (value,))[0][0]


def entitlements(w):
    return sql(
        """SELECT access_kind, photo_id, grant_reason FROM marathon.download_entitlements
           WHERE organization_id=%s AND revoked_at IS NULL ORDER BY access_kind""",
        (w["org"],),
    )


def count(table, org):
    return sql(f"SELECT count(*) FROM marathon.{table} WHERE organization_id=%s", (org,))[0][0]


def test_verified_success_marks_paid_and_grants_once(pay_case):
    w = pay_case
    view, attempt, token = checked_out(w)
    body, headers = signed(w, attempt)
    first = post(w, body, headers)
    assert first.status_code == 200 and first.json() == {"status": "processed"}
    assert status("orders", "id", view["id"]) == "paid"
    assert status("payment_attempts", "id", attempt[0]) == "succeeded"
    assert entitlements(w) == [("photo", w["photo"], "purchase")]
    assert participant(w, "GET", f"orders/{view['id']}", token).json()["state"] == "paid"
    # The same provider event again: one effect.
    assert post(w, body, headers).json() == {"status": "duplicate"}
    # A new provider event for the same payment: recorded, no new effect.
    assert deliver(w, attempt).json() == {"status": "processed"}
    assert entitlements(w) == [("photo", w["photo"], "purchase")]
    assert count("payment_webhook_events", w["org"]) == 2
    assert (
        len(
            sql(
                "SELECT 1 FROM marathon.audit_events "
                "WHERE organization_id=%s AND action='order.paid'",
                (w["org"],),
            )
        )
        == 1
    )


def test_package_purchase_grants_event_access(pay_case):
    w = pay_case
    view, attempt, _ = checked_out(w, [PACKAGE])
    assert deliver(w, attempt).json() == {"status": "processed"}
    assert entitlements(w) == [("event_all", None, "purchase")]


def test_spoofed_success_forged_or_foreign_locators_grant_nothing(pay_case):
    w = pay_case
    view, attempt, token = checked_out(w)
    # A browser return is just a page load: the order stays awaiting payment.
    assert participant(w, "GET", f"orders/{view['id']}", token).json()["state"] == (
        "awaiting_payment"
    )
    body, headers = signed(w, attempt)
    tampered = body.replace(b'"amount_minor":500', b'"amount_minor":5')
    assert tampered != body
    assert post(w, tampered, headers).status_code == 400
    assert post(w, body, {}).status_code == 400
    assert post(w, body, {"marathon-test-signature": "t=1,v1=00"}).status_code == 400
    head, kid, locator, secret, signature = w["locator"].split(".")
    for bad in (
        "nonsense",
        ".".join([head, kid, locator, secret, signature[:-2] + "AA"]),
        token,  # a participant session cookie is never a webhook locator
        MerchantLocators(w["context"].config).issue(w["org"], w["merchant"], uuid4())[0],
    ):
        assert post(w, body, headers, locator=bad).status_code == 404
    assert post(w, body, headers, provider="stripe").status_code == 404
    # Signed for another merchant's key.
    other_body, other_headers = signed(w, attempt, merchant_account_id=uuid4())
    assert post(w, other_body, other_headers).status_code == 400
    # A replaced endpoint's old URL stops working.
    old = w["locator"]
    w["locator"] = issue_webhook_endpoint(w["context"], w["org"], w["merchant"], "test")
    assert post(w, body, headers, locator=old).status_code == 404
    assert status("orders", "id", view["id"]) == "pending"
    assert entitlements(w) == []
    assert count("payment_webhook_events", w["org"]) == 0


def test_events_outside_the_replay_window_are_rejected(pay_case):
    w = pay_case
    view, attempt, _ = checked_out(w)
    now = int(time.time())
    assert deliver(w, attempt, timestamp=now - 301).status_code == 400
    assert deliver(w, attempt, timestamp=now + 301).status_code == 400
    assert status("orders", "id", view["id"]) == "pending"


def test_amount_currency_merchant_and_order_must_match(pay_case):
    w = pay_case
    view, attempt, _ = checked_out(w)
    assert deliver(w, attempt, amount_minor=499).json() == {"status": "rejected"}
    assert deliver(w, attempt, currency="EUR").json() == {"status": "rejected"}
    assert deliver(w, attempt, payment_attempt_id=uuid4()).json() == {"status": "rejected"}
    assert deliver(w, attempt, provider_merchant_reference="acct_other").status_code == 400
    assert (
        deliver(
            w, attempt, provider_payment_reference="tp_unknown", payment_attempt_id=None
        ).status_code
        == 400
    )
    assert status("orders", "id", view["id"]) == "pending"
    assert entitlements(w) == []
    assert (
        sql(
            "SELECT processing_status, signature_verified FROM marathon.payment_webhook_events "
            "WHERE organization_id=%s",
            (w["org"],),
        )
        == [("rejected", True)] * 3
    )
    # The mismatched captures hold money: recorded once for refund (one provider payment).
    assert sql(
        "SELECT reason, amount_minor, currency FROM marathon.payment_captures_to_refund "
        "WHERE order_id=%s",
        (view["id"],),
    ) == [("amount_mismatch", 499, "USD")]


def test_failed_and_cancelled_payments_grant_nothing_and_late_capture_is_flagged(pay_case):
    w = pay_case
    view, attempt, token = checked_out(w)
    assert deliver(w, attempt, "payment.failed").json() == {"status": "processed"}
    assert status("orders", "id", view["id"]) == "failed"
    assert status("payment_attempts", "id", attempt[0]) == "failed"
    # A capture reported after the failure cannot pay the order: flagged for refund.
    assert deliver(w, attempt).json() == {"status": "processed"}
    assert status("orders", "id", view["id"]) == "failed"
    assert sql(
        "SELECT reason, provider_payment_reference FROM marathon.payment_captures_to_refund "
        "WHERE order_id=%s",
        (view["id"],),
    ) == [("order_not_payable", attempt[1])]

    second, attempt2, _ = checked_out(w, [PACKAGE], token)
    assert deliver(w, attempt2, "payment.cancelled").json() == {"status": "processed"}
    assert status("orders", "id", second["id"]) == "cancelled"
    assert status("payment_attempts", "id", attempt2[0]) == "cancelled"
    assert entitlements(w) == []
    assert participant(w, "GET", f"orders/{second['id']}", token).json()["state"] == "cancelled"


def test_duplicate_capture_is_detected_and_marked_for_refund(pay_case):
    w = pay_case
    view, attempt, _ = checked_out(w)
    assert deliver(w, attempt).json() == {"status": "processed"}
    # The provider captured a second payment for the same attempt.
    assert deliver(w, attempt, provider_payment_reference="tp_second").json() == {
        "status": "processed"
    }
    assert sql(
        "SELECT reason, provider_payment_reference, amount_minor FROM "
        "marathon.payment_captures_to_refund WHERE order_id=%s",
        (view["id"],),
    ) == [("duplicate_capture", "tp_second", 500)]
    assert status("orders", "id", view["id"]) == "paid"
    assert entitlements(w) == [("photo", w["photo"], "purchase")]


def test_concurrent_callbacks_have_one_effect(pay_case):
    w = pay_case
    view, attempt, _ = checked_out(w, [PACKAGE])
    body, headers = signed(w, attempt)
    other_body, other_headers = signed(w, attempt)
    deliveries = [(body, headers), (body, headers), (other_body, other_headers)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda d: post(w, *d), deliveries))
    assert all(r.status_code == 200 for r in results)
    assert sorted(r.json()["status"] for r in results) == ["duplicate", "processed", "processed"]
    assert status("orders", "id", view["id"]) == "paid"
    assert entitlements(w) == [("event_all", None, "purchase")]
    assert count("payment_webhook_events", w["org"]) == 2


def test_foreign_tenant_locator_cannot_touch_this_tenants_payment(pay_case):
    w = pay_case
    view, attempt, _ = checked_out(w)
    foreign_merchant = sql(
        "SELECT merchant_account_id FROM marathon.event_payment_settings WHERE event_id=%s",
        (w["foreign_event"],),
    )[0][0]
    foreign_locator = issue_webhook_endpoint(w["context"], w["foreign"], foreign_merchant, "test")
    body, headers = signed(w, attempt, merchant_account_id=foreign_merchant)
    # Signed correctly for the foreign merchant, but the payment is not theirs.
    assert post(w, body, headers, locator=foreign_locator).status_code == 400
    assert status("orders", "id", view["id"]) == "pending"
    assert count("payment_webhook_events", w["foreign"]) == 0


def test_checkout_without_an_adapter_refuses_and_opens_nothing(pay_case):
    w = pay_case
    w["client"].app.state.payment_adapter = None
    token = session_for(w, w["runner"])
    view = order(w, token, [single(w)]).json()["order"]
    refused = participant(w, "POST", f"orders/{view['id']}/checkout", token)
    assert refused.status_code == 409 and refused.json()["reason"] == "payments_not_ready"
    assert count("order_checkouts", w["org"]) == 0
    assert count("payment_attempts", w["org"]) == 0


def test_database_requires_a_started_checkout_for_a_payment(pay_case):
    w = pay_case
    token = session_for(w, w["runner"])
    view = order(w, token, [single(w)]).json()["order"]
    with pytest.raises(DBAPIError, match="payment requires a started checkout"):
        _as_app(
            w,
            """INSERT INTO marathon.payment_attempts(organization_id,event_id,order_id,
               merchant_account_id,provider,amount_minor,currency)
               VALUES (:o,:e,:id,:m,'test',500,'USD')""",
            {"o": w["org"], "e": w["event"], "id": view["id"], "m": w["merchant"]},
        )
    with pytest.raises(DBAPIError, match="permission denied"):
        _as_app(
            w,
            "UPDATE marathon.merchant_webhook_endpoints SET secret_hash=secret_hash "
            "WHERE organization_id=:o",
            {"o": w["org"]},
        )
    # Revocation is one-way: a replaced endpoint cannot be revived or re-revoked.
    issue_webhook_endpoint(w["context"], w["org"], w["merchant"], "test")
    for value in ("NULL", "clock_timestamp()"):
        with pytest.raises(DBAPIError, match="webhook endpoint can only be revoked once"):
            _as_app(
                w,
                f"UPDATE marathon.merchant_webhook_endpoints SET revoked_at={value} "
                "WHERE organization_id=:o AND revoked_at IS NOT NULL",
                {"o": w["org"]},
            )


def test_reconciliation_records_mismatches(pay_case):
    w = pay_case
    paid_view, paid, token = checked_out(w)
    assert deliver(w, paid).json() == {"status": "processed"}
    assert deliver(w, paid, provider_payment_reference="tp_dup").json() == {"status": "processed"}
    _, pending, _ = checked_out(w, [PACKAGE], token)
    ledger = w["payments"].ledger
    # Provider has a payment we never stored, and disagrees about the pending one's amount.
    ledger[(w["merchant"], "tp_stranger")] = ProviderPayment("tp_stranger", "succeeded", 1, "USD")
    ledger[(w["merchant"], pending[1])] = ProviderPayment(pending[1], "succeeded", 1, "EUR")
    run_id, findings = reconcile(w["context"], w["payments"], w["org"], w["merchant"])
    found = {(f.provider_payment_reference, f.kind) for f in findings}
    assert found == {
        ("tp_stranger", "missing_locally"),
        ("tp_dup", "duplicate_capture"),
        (pending[1], "amount_mismatch"),
        (pending[1], "currency_mismatch"),
        (pending[1], "status_mismatch"),
    }
    stored = sql(
        "SELECT provider_payment_reference, kind FROM marathon.payment_reconciliation_findings "
        "WHERE run_id=%s",
        (run_id,),
    )
    assert set(stored) == found
    # A stored payment the provider does not know.
    del ledger[(w["merchant"], paid[1])]
    _, findings = reconcile(w["context"], w["payments"], w["org"], w["merchant"])
    assert (paid[1], "missing_at_provider") in {
        (f.provider_payment_reference, f.kind) for f in findings
    }
    assert status("orders", "id", paid_view["id"]) == "paid"


def test_test_mode_is_selected_only_by_its_setting_and_never_in_production(pay_case):
    w = pay_case
    config = w["context"].config
    development = config.model_copy(update={"environment": "development"})
    assert configured_payment_adapter(development) is None
    assert configured_payment_adapter(config) is None  # test, setting off
    enabled = development.model_copy(update={"payment_test_mode": True})
    # P5-012: a development stack with the setting runs the PayFast simulation (provider
    # "test", no money); environment=test with the setting keeps the instant free adapter.
    simulation = configured_payment_adapter(enabled)
    assert isinstance(simulation, PayFastAdapter) and simulation.provider == "test"
    assert isinstance(simulation.service, PayFastSimulator)
    assert isinstance(
        configured_payment_adapter(config.model_copy(update={"payment_test_mode": True})),
        FreeTestModeAdapter,
    )
    for refused in (
        config.model_copy(update={"environment": "production"}),
        development,  # development without the setting
    ):
        with pytest.raises(RuntimeError):
            FreeTestModeAdapter(refused)
        with pytest.raises(RuntimeError):
            PayFastSimulator(refused)
    with pytest.raises(RuntimeError):
        install_payment_adapter(w["client"].app, development, w["payments"])
    values = {
        "environment": "production",
        "payment_test_mode": True,
        "app_dsn": config.app_dsn,
        "identity_dsn": config.identity_dsn,
        "locator_keys": config.locator_keys,
        "locator_active_kid": config.locator_active_kid,
        "cognito_issuer": "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Example",
        "cognito_client_id": "client",
        "branding_storage_dir": "",
    }
    with pytest.raises(ValidationError, match="test payment adapter"):
        Settings(_env_file=None, **values)
    Settings(_env_file=None, **{**values, "payment_test_mode": False})


def test_webhook_content_never_reaches_logs_or_errors(pay_case, caplog):
    w = pay_case
    caplog.set_level(logging.DEBUG)
    _, attempt, _ = checked_out(w)
    body, headers = signed(w, attempt, event_reference="evt_secret_marker")
    signature = headers["marathon-test-signature"]
    responses = [
        post(w, body.replace(b"evt_secret_marker", b"evt_secret_markex"), headers),
        post(w, body, headers, locator=w["locator"] + "x"),
        post(w, body, headers),
    ]
    assert [r.status_code for r in responses] == [400, 404, 200]
    secret_parts = [w["locator"], signature, "evt_secret_marker", attempt[1], w["merchant_ref"]]
    # Server-side records only: the test client's own httpx log prints the URL it calls.
    # The API runs with uvicorn --no-access-log, so no server line carries the path.
    server_logs = "\n".join(
        record.getMessage() for record in caplog.records if not record.name.startswith("httpx")
    )
    assert server_logs
    for text in [server_logs, *(r.text for r in responses)]:
        for part in secret_parts:
            assert part not in text
    assert "acct_" not in str(
        sql("SELECT safe_metadata FROM marathon.audit_events WHERE organization_id=%s", (w["org"],))
    )
