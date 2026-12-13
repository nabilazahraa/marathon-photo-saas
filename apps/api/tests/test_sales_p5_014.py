"""P5-014 organizer sales insights, searchable orders and order details, on restricted LOGINs
with real RLS and the free test-mode payment adapter.

Covers: summary figures (sales, confirmed refunds, net, coupon discounts, average order,
photos and packages sold, list prices, days, buyers against registered runners, coupon
table, every order's status) and the date range; the order list's search, status filter,
paging and wildcard escaping; order details with lines, payments and refunds; runner email
only for owners and admins (billing members neither see nor search it); billing capability
and event scope; no payment provider reference in any response.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import runner, sql
from test_coupons_p5_013 import buy, make
from test_coupons_p5_013 import coupon_case as _coupon_case  # noqa: F401
from test_entitlements import bought, refund_event
from test_entitlements import ent_case as _ent_case  # noqa: F401
from test_orders import PACKAGE, participant, session_for, single
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import checked_out, deliver
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401


@pytest.fixture
def sales_case(request):
    return request.getfixturevalue("_coupon_case")


def assign_billing(w):
    sql(
        """INSERT INTO marathon.event_staff_assignments
           (organization_id,event_id,membership_id,event_role) VALUES (%s,%s,%s,'viewer')""",
        (w["org"], w["event"], w["members"]["billing"]),
    )


def name(registration, display_name):
    sql(
        "UPDATE marathon.registrations SET display_name=%s WHERE id=%s",
        (display_name, registration),
    )


def email_of(registration):
    return sql("SELECT email_normalized FROM marathon.registrations WHERE id=%s", (registration,))[
        0
    ][0]


def sales(w, suffix, actor="owner", event=None, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return call(
        w, "GET", f"sales/{suffix}" + (f"?{query}" if query else ""), actor=actor, event=event
    )


def two_orders(w):
    """A paid two-line order (one line refunded) and an unpaid package order."""
    name(w["runner"], "Ayesha Khan")
    view, attempt, token = bought(w, [single(w), PACKAGE])
    lines = {item["productKind"]: item["id"] for item in view["items"]}
    call(
        w,
        "POST",
        f"orders/{view['id']}/refunds",
        actor="owner",
        body={"orderItemIds": [lines["single_photo"]]},
    )
    refund_event(w, attempt)
    second = runner(w, "0002")
    name(second, "Bilal 100% Fast")
    pending, _, _ = checked_out(w, [PACKAGE], session_for(w, second))
    return view, attempt, pending, second


def test_summary_counts_sales_refunds_and_every_status(sales_case):
    w = sales_case
    view, _, pending, _ = two_orders(w)
    body = sales(w, "summary").json()
    today = datetime.now(UTC).date()
    assert body["timezone"] and body["dateFrom"] is None and body["dateTo"] is None
    [usd] = body["currencies"]
    assert usd == {
        "currency": "USD",
        "paidOrders": 1,
        "salesMinor": "3000",
        "refundedMinor": "500",
        "netMinor": "2500",
        "discountMinor": "0",
        "averageOrderMinor": "3000",
        "photosSold": 1,
        "packagesSold": 1,
        "photoListMinor": "500",
        "packageListMinor": "2500",
        "days": [usd["days"][0]],
    }
    day = usd["days"][0]
    assert (day["orders"], day["salesMinor"]) == (1, "3000")
    assert abs((datetime.fromisoformat(day["day"]).date() - today).days) <= 1
    registered = sql(
        "SELECT count(*) FROM marathon.registrations WHERE event_id=%s AND status='active'",
        (w["event"],),
    )[0][0]
    assert (body["buyers"], body["registeredRunners"]) == (1, registered)
    assert body["coupons"] == []
    legacy = call(w, "GET", "orders", actor="owner").json()
    assert body["acceptedPhotos"] == legacy["platformUsage"]["acceptedPhotos"]
    assert {s["status"]: s["orders"] for s in body["statuses"]} == {
        "partially_refunded": 1,
        "pending": 1,
    }
    # A range with no orders shows nothing; a reversed range is refused.
    old = today - timedelta(days=30)
    empty = sales(w, "summary", **{"from": old, "to": old + timedelta(days=1)}).json()
    assert (empty["currencies"], empty["statuses"], empty["buyers"]) == ([], [], 0)
    assert empty["dateFrom"] == old.isoformat()
    around = sales(
        w, "summary", **{"from": today - timedelta(days=1), "to": today + timedelta(days=1)}
    ).json()
    assert around["currencies"][0]["paidOrders"] == 1
    assert sales(w, "summary", **{"from": today, "to": old}).status_code == 422
    assert sales(w, "summary", **{"from": "yesterday"}).status_code == 422
    for far in ("1999-12-31", "2101-01-01", "9999-12-31"):
        assert sales(w, "summary", to=far).status_code == 422, far
        assert sales(w, "orders", **{"from": far}).status_code == 422, far
    assert pending["id"] != view["id"]


def test_coupon_sales_are_summarized(sales_case):
    w = sales_case
    created = make(w, code="SAVE20").json()
    token = session_for(w, w["runner"])
    placed = buy(w, token, [single(w)], code="SAVE20").json()["order"]
    assert participant(w, "POST", f"orders/{placed['id']}/checkout", token).status_code == 200
    attempt = sql(
        "SELECT id, provider_payment_reference, amount_minor FROM marathon.payment_attempts "
        "WHERE order_id=%s",
        (placed["id"],),
    )[0]
    assert deliver(w, attempt).json() == {"status": "processed"}
    body = sales(w, "summary").json()
    [usd] = body["currencies"]
    assert (usd["salesMinor"], usd["discountMinor"], usd["photoListMinor"]) == ("400", "100", "500")
    assert body["coupons"] == [
        {
            "couponId": created["id"],
            "name": "Finishers",
            "percentOff": 20,
            "currency": "USD",
            "paidOrders": 1,
            "discountMinor": "100",
            "salesMinor": "400",
        }
    ]
    row = sales(w, "orders").json()["orders"][0]
    assert (row["couponName"], row["couponPercentOff"], row["discountMinor"]) == (
        "Finishers",
        20,
        "100",
    )


def test_order_list_searches_filters_pages_and_hides_email_from_billing(sales_case):
    w = sales_case
    view, _, pending, second = two_orders(w)
    page = sales(w, "orders").json()
    assert (page["total"], page["limit"], page["offset"]) == (2, 25, 0)
    assert [o["id"] for o in page["orders"]] == [pending["id"], view["id"]]
    paid = page["orders"][1]
    assert paid["runner"] == {
        "bibNumber": "0001",
        "displayName": "Ayesha Khan",
        "email": email_of(w["runner"]),
    }
    assert (paid["photos"], paid["packages"], paid["status"]) == (1, 1, "partially_refunded")
    assert (paid["totalMinor"], paid["refundedMinor"], paid["discountMinor"]) == (
        "3000",
        "500",
        "0",
    )
    assert paid["couponName"] is None and paid["paidAt"]
    reference = paid["orderReference"]

    def ids(**params):
        return [o["id"] for o in sales(w, "orders", **params).json()["orders"]]

    assert ids(q="ayesha") == [view["id"]]
    assert ids(q="000") == [pending["id"], view["id"]]
    assert ids(q="0002") == [pending["id"]]
    assert ids(q=reference[:6].lower()) == [view["id"]]
    assert ids(q=email_of(second)[:10]) == [pending["id"]]
    # Wildcards are matched literally: "%" finds only the name containing it.
    assert ids(q="%25") == [pending["id"]]
    assert ids(q="_") == []
    assert ids(status="unpaid") == [pending["id"]]
    assert ids(status="refunded") == [view["id"]]
    assert ids(status="paid") == []
    second_page = sales(w, "orders", limit=1, offset=1).json()
    assert second_page["total"] == 2 and [o["id"] for o in second_page["orders"]] == [view["id"]]
    for bad in (
        {"q": "%00"},
        {"q": "a%0Ab"},
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"status": "lost"},
        {"q": "x" * 101},
    ):
        assert sales(w, "orders", **bad).status_code == 422, bad
    # Billing members see names and bibs, never emails, and cannot search by email.
    assert sales(w, "orders", actor="billing").status_code == 403
    assign_billing(w)
    billing = sales(w, "orders", actor="billing").json()
    assert {o["runner"]["email"] for o in billing["orders"]} == {None}
    assert billing["orders"][1]["runner"]["displayName"] == "Ayesha Khan"
    assert email_of(w["runner"]) not in sales(w, "orders", actor="billing").text
    assert sales(w, "orders", actor="billing", q=email_of(second)[:10]).json()["total"] == 0
    detail = sales(w, f"orders/{view['id']}", actor="billing").json()
    assert detail["runner"]["email"] is None
    # Admins see emails like owners.
    assert sales(w, "orders", actor="admin").json()["orders"][1]["runner"]["email"]


def test_order_detail_shows_lines_payments_and_refunds_only_in_scope(sales_case):
    w = sales_case
    view, attempt, pending, _ = two_orders(w)
    response = sales(w, f"orders/{view['id']}")
    assert response.status_code == 200
    detail = response.json()
    assert detail["orderReference"] == view["orderReference"]
    assert sorted((line["productKind"], line["refunded"]) for line in detail["lines"]) == [
        ("all_event_photos", False),
        ("single_photo", True),
    ]
    photo_line = next(line for line in detail["lines"] if line["productKind"] == "single_photo")
    assert photo_line["photoId"] == str(w["photo"]) and photo_line["unitPriceMinor"] == "500"
    package_line = next(line for line in detail["lines"] if line["productKind"] != "single_photo")
    assert package_line["photoId"] is None
    [payment] = detail["payments"]
    assert (payment["status"], payment["amountMinor"], payment["capturedMinor"]) == (
        "succeeded",
        "3000",
        "3000",
    )
    assert set(payment) == {
        "provider",
        "status",
        "amountMinor",
        "capturedMinor",
        "currency",
        "createdAt",
    }
    [refund] = detail["refunds"]
    assert (refund["status"], refund["amountMinor"]) == ("succeeded", "500")
    # Provider references never leave the server.
    assert attempt[1] not in response.text
    refund_reference = sql(
        "SELECT provider_refund_reference FROM marathon.refunds WHERE order_id=%s",
        (view["id"],),
    )[0][0]
    assert refund_reference is None or refund_reference not in response.text
    unpaid = sales(w, f"orders/{pending['id']}").json()
    assert unpaid["status"] == "pending" and unpaid["refunds"] == []
    # Unknown orders, other events, other roles and other tenants get nothing.
    assert sales(w, f"orders/{uuid4()}").status_code == 404
    assert sales(w, f"orders/{view['id']}", event=w["other"]).status_code == 404
    assert sales(w, f"orders/{view['id']}", event=w["foreign_event"]).status_code == 404
    for suffix in (f"orders/{view['id']}", "orders", "summary"):
        assert sales(w, suffix, actor="photo").status_code == 403, suffix
        assert sales(w, suffix, actor="viewer").status_code == 403, suffix
        assert sales(w, suffix, actor="foreign").status_code in {403, 404}, suffix
