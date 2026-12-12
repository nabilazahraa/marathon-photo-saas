"""P5-005 test-mode checkout: a runner's pretend payment completes through the verified
webhook path. Real PostgreSQL, restricted LOGINs and the free test-mode adapter.

Covers: Pay finishes the runner's own open attempt (order paid, photos downloadable,
balance owed to the organizer); Cancel and Fail grant nothing; another runner's order, a
paid order, a missing Origin and a stack without the test adapter all get nothing.
Concurrent buyers of one organization are serialized; a busy account answers 503.
"""

import os
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import runner, sql
from test_entitlements import download
from test_entitlements import ent_case as _ent_case  # noqa: F401
from test_orders import PACKAGE, order, participant, session_for, single
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_payouts import balance, collect, org_payouts
from test_payouts import payouts_case as _payouts_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api import payment_webhook_routes


@pytest.fixture
def tc(request):
    return request.getfixturevalue("_payouts_case")


def checkout(w, items=None, token=None):
    token = token or session_for(w, w["runner"])
    view = order(w, token, items or [single(w)]).json()["order"]
    assert participant(w, "POST", f"orders/{view['id']}/checkout", token).status_code == 200
    return view, token


def pay(w, order_id, token, outcome="succeeded", origin=True):
    return participant(
        w,
        "POST",
        f"orders/{order_id}/test-payment",
        token,
        body={"outcome": outcome},
        origin=origin,
    )


def status(order_id):
    return sql("SELECT status FROM marathon.orders WHERE id=%s", (order_id,))[0][0]


def test_pretend_payment_completes_the_purchase(tc):
    w = tc
    collect(w)
    view, token = checkout(w)
    assert download(w, token).status_code == 404
    paid = pay(w, view["id"], token)
    assert paid.status_code == 200
    assert paid.json() == {"status": "processed", "orderState": "paid"}
    assert status(view["id"]) == "paid"
    assert download(w, token).status_code == 200
    # The money is owed to the organizer, collected in the platform's account.
    assert balance(org_payouts(w))["salesMinor"] == "500"
    # Nothing left to pay for this order.
    assert pay(w, view["id"], token).status_code == 404


def test_cancel_or_fail_grants_nothing(tc):
    w = tc
    collect(w)
    for outcome, bib in (("cancelled", "0001"), ("failed", "0003")):
        token = session_for(w, w["runner"] if bib == "0001" else runner(w, bib))
        view, token = checkout(w, [PACKAGE], token)
        ended = pay(w, view["id"], token, outcome).json()
        assert ended["status"] == "processed" and ended["orderState"] != "paid"
        assert status(view["id"]) != "paid"
        # Nothing left to pay once the attempt ended.
        assert pay(w, view["id"], token).status_code == 404
    assert download(w, session_for(w, w["runner"])).status_code == 404
    assert org_payouts(w).json()["balances"] == []


def test_pretend_payment_is_scoped_and_test_only(tc):
    w = tc
    collect(w)
    view, token = checkout(w)
    neighbour = session_for(w, runner(w, "0002"))
    assert pay(w, view["id"], neighbour).status_code == 404
    assert pay(w, view["id"], None).status_code == 401
    assert pay(w, view["id"], token, origin=False).status_code == 403
    assert pay(w, view["id"], token, "refunded").status_code == 422
    assert status(view["id"]) != "paid"
    # Without the free test-mode adapter (any real provider, or none) the route is absent.
    w["client"].app.state.payment_adapter = None
    assert pay(w, view["id"], token).status_code == 404
    assert status(view["id"]) != "paid"


def test_simultaneous_pretend_payments_all_complete(tc, monkeypatch):
    w = tc
    collect(w)
    # Widen the window between issuing a buyer's endpoint and using it, so that without the
    # per-account lock the other buyer's issue would revoke it and one payment would fail.
    real_issue = payment_webhook_routes.issue_webhook_endpoint

    def slow_issue(*args, **kwargs):
        locator = real_issue(*args, **kwargs)
        time.sleep(0.3)
        return locator

    monkeypatch.setattr(payment_webhook_routes, "issue_webhook_endpoint", slow_issue)
    # A slow CI runner must not turn the waiting buyer into a 503.
    monkeypatch.setattr(payment_webhook_routes, "IN_PROCESS_LOCK_SECONDS", 15.0)
    buyers = [session_for(w, w["runner"]), session_for(w, runner(w, "0003"))]
    orders = [checkout(w, [PACKAGE], token)[0]["id"] for token in buyers]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda pair: pay(w, pair[0], pair[1]), zip(orders, buyers, strict=True))
        )
    assert [r.status_code for r in results] == [200, 200]
    assert [r.json()["orderState"] for r in results] == ["paid", "paid"]
    assert [status(order_id) for order_id in orders] == ["paid", "paid"]
    assert balance(org_payouts(w))["salesMinor"] == "5000"


def test_busy_account_answers_503_without_waiting_forever(tc, monkeypatch):
    w = tc
    collect(w)
    view, token = checkout(w)
    monkeypatch.setattr(payment_webhook_routes, "IN_PROCESS_LOCK_SECONDS", 0.3)
    key = f"p5-test-pay:{w['merchant']}"
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"], autocommit=True) as holder:
        holder.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (key,))
        started = time.monotonic()
        busy = pay(w, view["id"], token)
        assert busy.status_code == 503
        assert time.monotonic() - started < 5
        assert status(view["id"]) != "paid"
        holder.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))
    # Once the account is free the same payment completes.
    assert pay(w, view["id"], token).json()["orderState"] == "paid"
