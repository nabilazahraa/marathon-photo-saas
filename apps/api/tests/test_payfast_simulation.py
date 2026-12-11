"""P5-012 PayFast payment simulation on restricted LOGINs, real RLS and the verified webhook.

Covers: checkout answers PayFast's payment form and the pretend PayFast page opens from it;
a paid, declined or cancelled choice sends the browser back at once and changes the order
only when the notification passes the webhook (normal, late, twice, held and resent, wrong
amount); a payment is decided once and has one notification on its way at a time; an
unfinished payment can be reopened and ends by itself after its window; a package and
single photos cannot be paid for side by side; refunds are confirmed or declined by the
pretend provider; forged, replayed, foreign or oversized input changes nothing; the routes
do not exist without the simulation; tokens and hashes stay out of logs and pages; the
adapter a development stack builds is bound to its application and its single delivery
thread delivers, with a bounded queue.
"""

import hashlib
import logging
import threading
import time
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import pytest
from fastapi import FastAPI
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import runner, sql
from test_entitlements import download, live
from test_entitlements import ent_case as _ent_case  # noqa: F401
from test_orders import PACKAGE, audits, order, participant, session_for, single
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_payouts import auth, collect
from test_payouts import payouts_case as _payouts_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.payfast import (
    PAYMENT_WINDOW_SECONDS,
    PayFastAdapter,
    PayFastSimulator,
    Scheduler,
    SimulatorRefused,
    amount_minor,
    amount_text,
    form_fields,
    validation_hash,
)
from marathon_api.payment_reconciliation import reconcile
from marathon_api.payment_webhook_routes import issue_webhook_endpoint
from marathon_api.payments import FreeTestModeAdapter, install_payment_adapter, payment_adapter

PAGE = "/v1/payment-simulator/Ecommerce/api/Transaction/PostTransaction"
DECISION = "/v1/payment-simulator/decision"
SWITCH = "/v1/admin/payment-simulator/next-refund"


@pytest.fixture
def sim(request):
    w = request.getfixturevalue("_payouts_case")
    w["queue"] = []
    w["sim"] = PayFastSimulator(
        w["context"].config, schedule=lambda delay, run: w["queue"].append((delay, run))
    )
    w["adapter"] = PayFastAdapter(service=w["sim"], provider="test")
    install_payment_adapter(w["client"].app, w["context"].config, w["adapter"])
    collect(w)
    return w


def flush(w):
    """Deliver every scheduled notification, in order; the delays they were scheduled with."""
    waiting, w["queue"][:] = list(w["queue"]), []
    for _, run in waiting:
        run()
    return [delay for delay, _ in waiting]


def start(w, items=None, token=None):
    token = token or session_for(w, w["runner"])
    view = order(w, token, items or [single(w)]).json()["order"]
    checkout = participant(w, "POST", f"orders/{view['id']}/checkout", token)
    assert checkout.status_code == 200
    return view, token, checkout.json()


def open_page(w, checkout, **changed):
    return w["client"].post(checkout["paymentUrl"], data={**checkout["paymentFields"], **changed})


def decide(w, checkout, choice, scenario="normal", token=None):
    return w["client"].post(
        DECISION,
        data={
            "token": token or checkout["paymentFields"]["TOKEN"],
            "choice": choice,
            "scenario": scenario,
        },
        follow_redirects=False,
    )


def state(w, order_id, token):
    return participant(w, "GET", f"orders/{order_id}", token).json()["state"]


def attempt_of(order_id):
    return sql(
        "SELECT id, status, provider_payment_reference FROM marathon.payment_attempts "
        "WHERE order_id=%s ORDER BY created_at",
        (order_id,),
    )


def age(order_id, seconds):
    sql(
        "UPDATE marathon.payment_attempts SET created_at = created_at - make_interval(secs => %s) "
        "WHERE order_id=%s",
        (seconds, order_id),
    )


def captures(w):
    return sql(
        "SELECT reason FROM marathon.payment_captures_to_refund WHERE organization_id=%s "
        "ORDER BY reason",
        (w["org"],),
    )


def test_checkout_answers_the_payfast_form_and_the_payment_page_opens(sim):
    w = sim
    view, token, checkout = start(w)
    fields = checkout["paymentFields"]
    back = f"{w['context'].config.allowed_origin}/participant/orders/{view['id']}/return"
    attempt = attempt_of(view["id"])
    assert checkout["state"] == "awaiting_payment" and checkout["paymentUrl"] == PAGE
    # Our basket is the payment attempt, and it is what the attempt stores.
    assert [(str(a[0]), a[1], a[2]) for a in attempt] == [
        (fields["BASKET_ID"], "pending", fields["BASKET_ID"])
    ]
    assert {key: fields[key] for key in ("MERCHANT_ID", "TXNAMT", "CURRENCY_CODE", "PROCCODE")} == {
        "MERCHANT_ID": f"platform:{w['org']}",
        "TXNAMT": "5.00",
        "CURRENCY_CODE": "USD",
        "PROCCODE": "00",
    }
    assert fields["SUCCESS_URL"] == back and fields["FAILURE_URL"] == back
    # No runner details go to the provider, and the merchant key never leaves the server.
    assert fields["CUSTOMER_EMAIL_ADDRESS"] == "" and fields["CUSTOMER_MOBILE_NO"] == ""
    assert "SECURED_KEY" not in fields
    page = open_page(w, checkout)
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert "Simulation" in page.text and "USD 5.00" in page.text and "<script" not in page.text
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy
    assert f"form-action 'self' {w['context'].config.allowed_origin}" in policy
    assert page.headers["cache-control"] == "no-store"
    # Opening the page decides nothing.
    assert state(w, view["id"], token) == "awaiting_payment" and w["queue"] == []


def test_a_paid_choice_unlocks_only_through_the_verified_notification(sim):
    w = sim
    view, token, checkout = start(w)
    chosen = decide(w, checkout, "paid")
    assert chosen.status_code == 303
    target = urlsplit(chosen.headers["location"])
    query = parse_qs(target.query)
    assert (
        f"{target.scheme}://{target.netloc}{target.path}"
        == checkout["paymentFields"]["SUCCESS_URL"]
    )
    assert query["err_code"] == ["000"] and query["basket_id"] == [
        checkout["paymentFields"]["BASKET_ID"]
    ]
    # The browser is back before the provider's notification: nothing is paid yet.
    assert state(w, view["id"], token) == "awaiting_payment"
    assert download(w, token).status_code == 404
    assert flush(w) == [3.0]
    assert state(w, view["id"], token) == "paid"
    assert download(w, token).status_code == 200
    assert live(w) == [("photo", "purchase")]
    assert sql(
        "SELECT signature_verified, processing_status FROM marathon.payment_webhook_events "
        "WHERE organization_id=%s",
        (w["org"],),
    ) == [(True, "processed")]
    assert [a[0]["providerEvent"] for a in audits(w, "order.paid")] == ["payment.succeeded"]


@pytest.mark.parametrize(
    "choice,code,ended", [("declined", "301", "failed"), ("cancelled", "302", "cancelled")]
)
def test_a_declined_or_cancelled_choice_grants_nothing_and_frees_the_photo(
    sim, choice, code, ended
):
    w = sim
    view, token, checkout = start(w)
    chosen = decide(w, checkout, choice)
    assert chosen.status_code == 303
    assert parse_qs(urlsplit(chosen.headers["location"]).query)["err_code"] == [code]
    flush(w)
    # A cancel is a cancel, and the pretend provider's list agrees with the shop.
    assert state(w, view["id"], token) == ended
    assert [a[1] for a in attempt_of(view["id"])] == [ended]
    assert reconcile(w["context"], w["adapter"], w["org"], w["merchant"])[1] == []
    assert live(w) == [] and download(w, token).status_code == 404
    # The same photo can be bought again straight away.
    again, _, _ = start(w, token=token)
    assert again["id"] != view["id"]


def test_late_and_repeated_notifications_pay_once(sim):
    w = sim
    view, token, checkout = start(w)
    assert decide(w, checkout, "paid", "late").status_code == 303
    assert [delay for delay, _ in w["queue"]] == [30.0]
    flush(w)
    assert state(w, view["id"], token) == "paid"
    other = session_for(w, runner(w, "0003"))
    second, _, second_checkout = start(w, [PACKAGE], other)
    assert decide(w, second_checkout, "paid", "twice").status_code == 303
    # One place in the queue at a time: the repeat is scheduled when the first is sent.
    assert flush(w) == [3.0] and flush(w) == [1.0] and w["queue"] == []
    assert state(w, second["id"], other) == "paid"
    # Two deliveries of one notification: one stored event, one grant.
    assert sql(
        "SELECT count(*) FROM marathon.payment_webhook_events WHERE payment_attempt_id=%s",
        (attempt_of(second["id"])[0][0],),
    ) == [(1,)]
    assert sql(
        "SELECT count(*) FROM marathon.download_entitlements e JOIN marathon.order_items i "
        "ON i.id=e.source_order_item_id WHERE i.order_id=%s",
        (second["id"],),
    ) == [(1,)]


def test_a_held_notification_is_sent_from_the_reopened_page(sim):
    w = sim
    view, token, checkout = start(w)
    assert decide(w, checkout, "paid", "held").status_code == 303
    assert w["queue"] == [] and state(w, view["id"], token) == "awaiting_payment"
    # The provider says paid, the shop does not know: reconciliation reports it.
    _, findings = reconcile(w["context"], w["adapter"], w["org"], w["merchant"])
    assert [(f.kind, f.provider_payment_reference) for f in findings] == [
        ("status_mismatch", checkout["paymentFields"]["BASKET_ID"])
    ]
    # Finish paying: the same payment's form again, and no new attempt.
    again = participant(w, "POST", f"orders/{view['id']}/checkout", token).json()
    assert again["paymentUrl"] == PAGE
    assert again["paymentFields"]["BASKET_ID"] == checkout["paymentFields"]["BASKET_ID"]
    assert len(attempt_of(view["id"])) == 1
    page = open_page(w, again)
    assert page.status_code == 200 and "already finished this payment" in page.text
    # A finished payment offers only to send its confirmation again.
    assert 'value="paid"' not in page.text and 'value="resend"' in page.text
    resent = decide(w, again, "resend")
    assert resent.status_code == 200 and "sent again" in resent.text
    # One notification on its way at a time.
    assert "already on its way" in decide(w, again, "resend").text
    assert flush(w) == [0.0]
    assert state(w, view["id"], token) == "paid"
    assert reconcile(w["context"], w["adapter"], w["org"], w["merchant"])[1] == []
    # A payment nobody decided has nothing to send again.
    other = session_for(w, runner(w, "0003"))
    _, _, fresh = start(w, [PACKAGE], other)
    assert "nothing to send again" in decide(w, fresh, "resend").text and w["queue"] == []


def test_a_notification_with_another_amount_pays_nothing_and_is_kept_for_refund(sim):
    w = sim
    view, token, checkout = start(w)
    assert decide(w, checkout, "paid", "wrong_amount").status_code == 303
    flush(w)
    assert state(w, view["id"], token) == "awaiting_payment" and live(w) == []
    assert captures(w) == [("amount_mismatch",)]
    # The page says what was sent; sending it again sends the same and changes nothing.
    page = open_page(w, checkout)
    assert "with a different amount" in page.text and 'value="paid"' not in page.text
    assert "sent again" in decide(w, checkout, "resend").text
    flush(w)
    assert state(w, view["id"], token) == "awaiting_payment" and live(w) == []
    assert captures(w) == [("amount_mismatch",)]


@pytest.mark.parametrize("first,second", [("declined", "paid"), ("paid", "declined")])
def test_a_payment_is_decided_once(sim, first, second):
    w = sim
    view, token, checkout = start(w)
    assert decide(w, checkout, first).status_code == 303
    again = decide(w, checkout, second)
    assert again.status_code == 200 and "already finished here" in again.text
    assert [delay for delay, _ in w["queue"]] == [3.0]
    flush(w)
    assert state(w, view["id"], token) == ("paid" if first == "paid" else "failed")
    assert captures(w) == []
    # Neither a second choice nor a repeat of the first is accepted afterwards.
    assert "already finished here" in decide(w, checkout, first).text and w["queue"] == []


def test_a_full_delivery_queue_refuses_the_choice_and_keeps_the_payment_open(sim):
    w = sim
    view, token, checkout = start(w)
    payment = w["sim"].read_token(checkout["paymentFields"]["TOKEN"], datetime.now(UTC))

    def queued(delay, run):
        w["queue"].append((delay, run))

    full = Scheduler(limit=0)
    w["sim"].schedule = full
    refused = decide(w, checkout, "paid")
    assert refused.status_code == 503 and "busy" in refused.text
    # Nothing is left behind: not decided, nothing on its way, the provider's list unchanged.
    assert w["sim"].remembered(payment) is None and w["sim"].in_flight == set()
    assert reconcile(w["context"], w["adapter"], w["org"], w["merchant"])[1] == []
    # Once there is room the same payment can be decided.
    w["sim"].schedule = queued
    assert decide(w, checkout, "paid").status_code == 303
    flush(w)
    assert state(w, view["id"], token) == "paid"
    # A refund asked while the queue is full is refused before anything is stored, so it
    # can be asked again; the declined switch waits for that next try.
    switched = w["client"].put(SWITCH, headers=auth("viewer"), json={"outcome": "declined"})
    assert switched.status_code == 200
    w["sim"].schedule = full
    busy = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert busy.status_code == 503
    assert sql("SELECT count(*) FROM marathon.refunds WHERE order_id=%s", (view["id"],)) == [(0,)]
    assert w["client"].get(SWITCH, headers=auth("viewer")).json() == {"outcome": "declined"}
    w["sim"].schedule = queued
    again = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert again.status_code == 201 and flush(w) == [5.0]
    assert sql("SELECT status FROM marathon.refunds WHERE order_id=%s", (view["id"],)) == [
        ("failed",)
    ]


def test_a_scheduler_failure_leaves_the_payment_open(sim):
    w = sim
    view, token, checkout = start(w)
    payment = w["sim"].read_token(checkout["paymentFields"]["TOKEN"], datetime.now(UTC))

    def broken(delay, run):
        raise RuntimeError("no thread")

    w["sim"].schedule = broken
    with pytest.raises(RuntimeError):
        w["sim"].decide(payment, "paid", "normal")
    assert w["sim"].remembered(payment) is None and w["sim"].in_flight == set()
    assert reconcile(w["context"], w["adapter"], w["org"], w["merchant"])[1] == []
    w["sim"].schedule = lambda delay, run: w["queue"].append((delay, run))
    assert decide(w, checkout, "paid").status_code == 303
    flush(w)
    assert state(w, view["id"], token) == "paid"


def test_an_unbound_simulation_says_so_and_frees_the_payment(sim, caplog):
    w = sim
    view, token, checkout = start(w)
    payment = w["sim"].read_token(checkout["paymentFields"]["TOKEN"], datetime.now(UTC))
    w["sim"]._send = None
    caplog.set_level(logging.WARNING, logger="marathon.payments")
    w["sim"].decide(payment, "paid", "normal")
    flush(w)
    assert "no delivery path is bound" in caplog.text
    assert w["sim"].in_flight == set() and state(w, view["id"], token) == "awaiting_payment"


def test_an_unfinished_payment_ends_by_itself_after_its_window(sim):
    w = sim
    view, token, checkout = start(w)
    # Past the provider's window but inside the margin: the page is closed, the order is not.
    age(view["id"], PAYMENT_WINDOW_SECONDS + 30)
    reopened = participant(w, "POST", f"orders/{view['id']}/checkout", token).json()
    assert reopened["state"] == "awaiting_payment"
    assert open_page(w, reopened).status_code == 410
    assert decide(w, reopened, "paid").status_code == 410 and w["queue"] == []
    blocked = order(w, token, [single(w)])
    assert blocked.status_code == 409 and blocked.json()["reason"] == "in_open_order"
    # Past the margin: reading the runner's orders cancels it and frees the photo.
    age(view["id"], 120)
    listed = participant(w, "GET", "orders", token).json()["orders"]
    assert [entry["state"] for entry in listed if entry["id"] == view["id"]] == ["cancelled"]
    assert [a[1] for a in attempt_of(view["id"])] == ["cancelled"]
    expired = audits(w, "order.payment_expired")
    assert len(expired) == 1 and expired[0][0]["paymentAttemptId"] == str(
        attempt_of(view["id"])[0][0]
    )
    assert participant(w, "POST", f"orders/{view['id']}/checkout", token).json() == {
        "orderId": view["id"],
        "state": "cancelled",
        "paymentUrl": None,
        "paymentFields": None,
    }
    again, _, _ = start(w, token=token)
    assert again["id"] != view["id"]
    # A confirmation that arrives after the order ended pays nothing: it is kept for refund.
    payment = w["sim"].read_token(
        checkout["paymentFields"]["TOKEN"], datetime.fromtimestamp(0, UTC)
    )
    w["sim"].decide(payment, "paid", "normal")
    flush(w)
    assert state(w, view["id"], token) == "cancelled" and live(w) == []
    assert captures(w) == [("order_not_payable",)]


def test_expiry_touches_only_this_runners_started_payments(sim):
    w = sim
    view, token, _ = start(w)
    other = session_for(w, runner(w, "0003"))
    theirs, _, _ = start(w, [PACKAGE], other)
    age(view["id"], PAYMENT_WINDOW_SECONDS + 200)
    age(theirs["id"], PAYMENT_WINDOW_SECONDS + 200)
    assert state(w, view["id"], token) == "cancelled"
    # The other runner's payment waits for that runner's own next request.
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (theirs["id"],)) == [("pending",)]
    # The free test adapter has no payment window: nothing expires under it.
    install_payment_adapter(
        w["client"].app, w["context"].config, FreeTestModeAdapter(w["context"].config)
    )
    assert state(w, theirs["id"], other) == "awaiting_payment"


def test_a_package_and_single_photos_cannot_be_paid_for_side_by_side(sim):
    w = sim
    token = session_for(w, w["runner"])
    # Placed before either payment started, so neither replaces the other.
    photo = order(w, token, [single(w)]).json()["order"]
    package = order(w, token, [PACKAGE]).json()["order"]
    assert participant(w, "POST", f"orders/{photo['id']}/checkout", token).status_code == 200
    refused = participant(w, "POST", f"orders/{package['id']}/checkout", token)
    assert refused.status_code == 409 and refused.json()["reason"] == "in_open_order"
    assert attempt_of(package["id"]) == []
    new = order(w, token, [PACKAGE])
    assert new.status_code == 409 and new.json()["reason"] == "in_open_order"


def test_a_package_payment_in_progress_blocks_single_photos(sim):
    w = sim
    token = session_for(w, w["runner"])
    photo = order(w, token, [single(w)]).json()["order"]
    package, _, _ = start(w, [PACKAGE], token)
    # The single-photo order placed earlier cannot start, and no new one can be placed.
    refused = participant(w, "POST", f"orders/{photo['id']}/checkout", token)
    assert refused.status_code == 409 and refused.json()["reason"] == "in_open_order"
    for items in ([single(w)], [PACKAGE]):
        again = order(w, token, items)
        assert again.status_code == 409 and again.json()["reason"] == "in_open_order"
    assert [a[1] for a in attempt_of(package["id"])] == ["pending"] and attempt_of(
        photo["id"]
    ) == []


def test_refunds_are_confirmed_or_declined_by_the_pretend_provider(sim, caplog):
    w = sim
    view, token, checkout = start(w)
    decide(w, checkout, "paid")
    flush(w)
    assert download(w, token).status_code == 200
    # Only a platform admin may set the switch; it names no organization.
    assert w["client"].get(SWITCH, headers=auth("owner")).status_code == 403
    assert (
        w["client"].put(SWITCH, headers=auth("owner"), json={"outcome": "declined"}).status_code
        == 403
    )
    assert w["client"].get(SWITCH).status_code == 401
    assert (
        w["client"].put(SWITCH, headers=auth("viewer"), json={"outcome": "maybe"}).status_code
        == 422
    )
    assert w["client"].get(SWITCH, headers=auth("viewer")).json() == {"outcome": "approved"}
    with caplog.at_level(logging.INFO, logger="marathon.payments"):
        switched = w["client"].put(SWITCH, headers=auth("viewer"), json={"outcome": "declined"})
    assert switched.status_code == 200 and switched.json() == {"outcome": "declined"}
    assert "next refund set to declined by platform admin" in caplog.text
    declined = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert declined.status_code == 201 and declined.json()["status"] == "pending"
    # The switch covered that one refund.
    assert w["client"].get(SWITCH, headers=auth("viewer")).json() == {"outcome": "approved"}
    assert flush(w) == [5.0]
    assert sql("SELECT status FROM marathon.refunds WHERE order_id=%s", (view["id"],)) == [
        ("failed",)
    ]
    assert state(w, view["id"], token) == "paid" and download(w, token).status_code == 200
    approved = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert approved.status_code == 201
    # Requested only: still paid until the provider confirms.
    assert download(w, token).status_code == 200
    flush(w)
    assert sql(
        "SELECT status FROM marathon.refunds WHERE order_id=%s ORDER BY created_at", (view["id"],)
    ) == [("failed",), ("succeeded",)]
    assert state(w, view["id"], token) == "refunded"
    assert live(w) == [] and download(w, token).status_code == 404


def notification(w, checkout, code="000", **changed):
    fields = checkout["paymentFields"]
    key = w["sim"].credentials(w["merchant"], fields["MERCHANT_ID"]).secured_key
    body = {
        "transaction_id": "SIM" + uuid4().hex[:16].upper(),
        "err_code": code,
        "err_msg": "x",
        "basket_id": fields["BASKET_ID"],
        "validation_hash": validation_hash(fields["BASKET_ID"], key, fields["MERCHANT_ID"], code),
        "transaction_amount": fields["TXNAMT"],
        "transaction_currency": fields["CURRENCY_CODE"],
        **changed,
    }
    return urlencode(body).encode()


def webhook(w, body, locator=None):
    return w["client"].post(
        f"/v1/webhooks/payments/test/{locator or w['locator']}",
        content=body,
        headers={"content-type": "application/x-www-form-urlencoded"},
    )


def test_forged_replayed_or_foreign_notifications_change_nothing(sim):
    w = sim
    view, token, checkout = start(w)
    fields = checkout["paymentFields"]
    key = w["sim"].credentials(w["merchant"], fields["MERCHANT_ID"]).secured_key
    declined_hash = validation_hash(fields["BASKET_ID"], key, fields["MERCHANT_ID"], "301")
    foreign_key = w["sim"].credentials(uuid4(), fields["MERCHANT_ID"]).secured_key
    refused = [
        # A made-up hash, the hash of a declined result reused as paid, another merchant's key.
        notification(w, checkout, validation_hash="0" * 64),
        notification(w, checkout, validation_hash=declined_hash),
        notification(
            w,
            checkout,
            validation_hash=validation_hash(
                fields["BASKET_ID"], foreign_key, fields["MERCHANT_ID"], "000"
            ),
        ),
        # A hash over another basket, a basket that is not ours, missing or repeated fields.
        notification(w, checkout, basket_id=str(uuid4())),
        notification(w, checkout, basket_id=fields["BASKET_ID"].upper()),
        notification(w, checkout, transaction_amount="five"),
        notification(w, checkout) + b"&err_code=000",
        b"err_code=000",
        b"",
        b"\xff\xfe",
    ]
    for body in refused:
        assert webhook(w, body).status_code == 400
    # The JSON events of the free adapter mean nothing to the PayFast adapter.
    assert webhook(w, b'{"id":"evt_1","type":"payment.succeeded"}').status_code == 400
    # A good notification sent to another organization's endpoint.
    sql(
        "INSERT INTO marathon.merchant_accounts (id,organization_id,provider,"
        "provider_merchant_reference,status) VALUES (%s,%s,'test',%s,'verified')",
        (theirs := uuid4(), w["foreign"], f"platform:{w['foreign']}"),
    )
    foreign_locator = issue_webhook_endpoint(w["context"], w["foreign"], theirs, "test")
    assert webhook(w, notification(w, checkout), foreign_locator).status_code == 400
    assert state(w, view["id"], token) == "awaiting_payment" and live(w) == []
    assert sql(
        "SELECT count(*) FROM marathon.payment_webhook_events WHERE organization_id = ANY(%s)",
        ([w["org"], w["foreign"]],),
    ) == [(0,)]
    # The hash does not cover the amount: a true hash with another amount is stored as
    # rejected and kept for refund, never paid.
    assert webhook(w, notification(w, checkout, transaction_amount="1.00")).json() == {
        "status": "rejected"
    }
    assert state(w, view["id"], token) == "awaiting_payment" and captures(w) == [
        ("amount_mismatch",)
    ]
    # The true notification pays once; a replay of it is a duplicate, a second transaction
    # for the same basket changes nothing more.
    good = notification(w, checkout)
    assert webhook(w, good).json() == {"status": "processed"}
    assert webhook(w, good).json() == {"status": "duplicate"}
    assert webhook(w, notification(w, checkout)).json() == {"status": "processed"}
    assert state(w, view["id"], token) == "paid" and live(w) == [("photo", "purchase")]


def test_the_payment_page_refuses_what_its_token_does_not_cover(sim):
    w = sim
    view, token, checkout = start(w)
    fields = checkout["paymentFields"]
    other_view, other, other_checkout = start(w, [PACKAGE], session_for(w, runner(w, "0003")))
    tampered = fields["TOKEN"][:-2] + ("AA" if not fields["TOKEN"].endswith("AA") else "BB")
    for changed in (
        {"TOKEN": tampered},
        {"TOKEN": ""},
        {"TXNAMT": "0.01"},
        {"SUCCESS_URL": "https://attacker.example.invalid/"},
        {"FAILURE_URL": "https://attacker.example.invalid/"},
        {"BASKET_ID": other_checkout["paymentFields"]["BASKET_ID"]},
        # Another payment's token with this payment's fields.
        {"TOKEN": other_checkout["paymentFields"]["TOKEN"]},
    ):
        page = open_page(w, checkout, **changed)
        assert page.status_code == 400 and "attacker" not in page.text
    for choice, scenario in (("free", "normal"), ("paid", "never"), ("", "normal")):
        assert decide(w, checkout, choice, scenario).status_code == 400
    assert decide(w, checkout, "paid", token=tampered).status_code == 400
    # Size and type limits, before anything is read.
    assert w["client"].post(PAGE, data={"TOKEN": "x" * 20000}).status_code == 413
    assert w["client"].post(PAGE, json={"TOKEN": fields["TOKEN"]}).status_code == 415
    assert (
        w["client"]
        .post(
            DECISION,
            content=b"token=a&token=b",
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        .status_code
        == 400
    )
    assert w["queue"] == []
    assert state(w, view["id"], token) == "awaiting_payment"
    assert state(w, other_view["id"], other) == "awaiting_payment"
    # A choice is bound to its own payment: paying one leaves the other waiting.
    assert decide(w, other_checkout, "paid").status_code == 303
    flush(w)
    assert state(w, other_view["id"], other) == "paid"
    assert state(w, view["id"], token) == "awaiting_payment"


def test_the_simulation_exists_only_while_it_is_the_adapter(sim):
    w = sim
    view, token, checkout = start(w)
    # The instant test-payment route belongs to the free adapter only.
    instant = participant(
        w, "POST", f"orders/{view['id']}/test-payment", token, body={"outcome": "succeeded"}
    )
    assert instant.status_code == 404
    for adapter in (FreeTestModeAdapter(w["context"].config), None):
        w["client"].app.state.payment_adapter = adapter
        assert open_page(w, checkout).status_code == 404
        assert decide(w, checkout, "paid").status_code == 404
        assert w["client"].get(SWITCH, headers=auth("viewer")).status_code == 404
        assert (
            w["client"]
            .put(SWITCH, headers=auth("viewer"), json={"outcome": "declined"})
            .status_code
            == 404
        )
    assert state(w, view["id"], token) == "awaiting_payment" and w["queue"] == []
    # A payment the free adapter opened is not reopened as a PayFast payment.
    free = FreeTestModeAdapter(w["context"].config)
    w["client"].app.state.payment_adapter = free
    other = session_for(w, runner(w, "0003"))
    theirs, _, first = start(w, [PACKAGE], other)
    assert first["paymentUrl"] is None and first["paymentFields"] is None
    w["client"].app.state.payment_adapter = w["adapter"]
    again = participant(w, "POST", f"orders/{theirs['id']}/checkout", other).json()
    assert again == {
        "orderId": theirs["id"],
        "state": "awaiting_payment",
        "paymentUrl": None,
        "paymentFields": None,
    }


def test_tokens_hashes_and_return_addresses_stay_out_of_logs(sim, caplog):
    w = sim
    caplog.set_level(logging.DEBUG)
    view, token, checkout = start(w)
    fields = checkout["paymentFields"]
    key = w["sim"].credentials(w["merchant"], fields["MERCHANT_ID"]).secured_key
    chosen = decide(w, checkout, "paid")
    paid_hash = parse_qs(urlsplit(chosen.headers["location"]).query)["validation_hash"][0]
    flush(w)
    # A delivery that fails is logged without its content.
    w["sim"]._send = lambda *args: (_ for _ in ()).throw(RuntimeError(paid_hash))
    w["sim"].resend(w["sim"].read_token(fields["TOKEN"], datetime.now(UTC)))
    assert flush(w) == [0.0] and [delay for delay, _ in w["queue"]] == [2.0]
    server_logs = "\n".join(
        record.getMessage() for record in caplog.records if not record.name.startswith("httpx")
    )
    assert "a notification was not delivered" in server_logs
    for secret in (fields["TOKEN"], key, paid_hash, fields["BASKET_ID"], fields["SUCCESS_URL"]):
        assert secret not in server_logs
    assert key not in open_page(w, checkout).text
    assert state(w, view["id"], token) == "paid"


def test_a_development_stack_binds_its_simulation_and_its_thread_delivers(sim):
    w = sim
    # The adapter a development stack builds from its settings is bound to its application.
    development = w["context"].config.model_copy(
        update={"environment": "development", "payment_test_mode": True}
    )
    app = FastAPI()
    app.state.context = w["context"]
    built = payment_adapter(app, development)
    assert isinstance(built, PayFastAdapter) and isinstance(built.service, PayFastSimulator)
    assert built.service._send is not None and payment_adapter(app, development) is built
    # The real single delivery thread delivers through the verified webhook path.
    real = PayFastSimulator(w["context"].config, confirmation_delay=0.2)
    install_payment_adapter(
        w["client"].app, w["context"].config, PayFastAdapter(service=real, provider="test")
    )
    view, token, checkout = start(w)
    assert decide(w, checkout, "paid").status_code == 303
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and state(w, view["id"], token) != "paid":
        time.sleep(0.2)
    assert state(w, view["id"], token) == "paid" and download(w, token).status_code == 200
    assert real.in_flight == set()


def test_the_scheduler_runs_in_time_order_on_one_thread_and_is_bounded():
    scheduler = Scheduler(limit=3)
    ran: list[tuple[str, str]] = []
    finished = threading.Event()

    def note(name):
        def run():
            ran.append((name, threading.current_thread().name))
            if len(ran) == 3:
                finished.set()

        return run

    # Due late enough that all three are still queued when the fourth is refused.
    scheduler(3.0, note("third"))
    scheduler(2.0, note("first"))
    scheduler(2.5, note("second"))
    with pytest.raises(SimulatorRefused) as refused:
        scheduler(0.0, note("too many"))
    assert refused.value.reason == "busy"
    assert finished.wait(10)
    assert [name for name, _ in ran] == ["first", "second", "third"]
    assert {thread for _, thread in ran} == {"payfast-simulator"}
    # A failing delivery does not stop the thread.
    done = threading.Event()
    scheduler(0.0, lambda: (_ for _ in ()).throw(RuntimeError("x")))
    scheduler(0.0, done.set)
    assert done.wait(5)


def test_free_adapter_orders_under_the_simulation(sim):
    w = sim
    w["client"].app.state.payment_adapter = FreeTestModeAdapter(w["context"].config)
    token = session_for(w, w["runner"])
    view = order(w, token, [single(w)]).json()["order"]
    participant(w, "POST", f"orders/{view['id']}/checkout", token)
    other = session_for(w, runner(w, "0003"))
    paid = order(w, other, [PACKAGE]).json()["order"]
    participant(w, "POST", f"orders/{paid['id']}/checkout", other)
    instant = participant(
        w, "POST", f"orders/{paid['id']}/test-payment", other, body={"outcome": "succeeded"}
    )
    assert instant.status_code == 200
    w["client"].app.state.payment_adapter = w["adapter"]
    # A payment the free adapter started cannot be continued, and ends after the window.
    again = participant(w, "POST", f"orders/{view['id']}/checkout", token).json()
    assert again["paymentUrl"] is None and again["paymentFields"] is None
    age(view["id"], PAYMENT_WINDOW_SECONDS + 200)
    assert state(w, view["id"], token) == "cancelled"
    # An order the free adapter paid is refunded through the pretend provider.
    assert (
        call(w, "POST", f"orders/{paid['id']}/refunds", actor="owner", body={}).status_code == 201
    )
    assert flush(w) == [5.0] and state(w, paid["id"], other) == "refunded"


def test_amounts_hash_and_form_parsing():
    assert [amount_text(value) for value in (0, 5, 50000, 123456789)] == [
        "0.00",
        "0.05",
        "500.00",
        "1234567.89",
    ]
    assert [amount_minor(value) for value in ("500", "500.5", "500.50", "0.05")] == [
        50000,
        50050,
        50050,
        5,
    ]
    for bad in ("", "5.", ".5", "5.005", "-5", "05", "5,00", "1e3", " 5"):
        with pytest.raises(ValueError):
            amount_minor(bad)
    with pytest.raises(ValueError):
        amount_text(-1)
    # SHA-256 of "basket_id|secured_key|merchant_id|err_code", in that order, as hex.
    assert (
        validation_hash("basket", "key", "merchant", "000")
        == hashlib.sha256(b"basket|key|merchant|000").hexdigest()
    )
    assert validation_hash("basket", "key", "merchant", "000") != validation_hash(
        "basket", "merchant", "key", "000"
    )
    assert form_fields(b"A=1&b=two+words&c=") == {"a": "1", "b": "two words", "c": ""}
    assert form_fields(b"") == {}
    for bad in (b"a=1&A=2", b"a", b"&".join(b"f%d=1" % n for n in range(70))):
        with pytest.raises(ValueError):
            form_fields(bad)
