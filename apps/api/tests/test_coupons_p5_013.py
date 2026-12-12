"""P5-013 organizer coupons on restricted LOGINs, real RLS and the free test-mode adapter.

Covers: organizer authority and coupon shapes; case-insensitive codes; the runner's check
and its wrong-code limit; discounted orders paid through the verified webhook for the
reduced amount; 100% coupons unlocking at once with no payment; applies-to, once per
runner, single-use codes, use caps, on/off and expiry; uses released when an order ends
unpaid or an unstarted order goes stale; full refunds only; sales showing the coupon; the
database guards for the API login; codes never in audit records.
"""

import json
import os
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import runner, sql
from test_entitlements import download
from test_entitlements import ent_case as _ent_case  # noqa: F401
from test_orders import PACKAGE, _as_app, key, participant, session_for, single
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import deliver
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

COUPON_TABLES = ("coupon_code_failures", "coupon_redemptions", "coupon_codes", "coupons")


@pytest.fixture
def coupon_case(request):
    w = request.getfixturevalue("_ent_case")
    yield w
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        for table in COUPON_TABLES:
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])",
                ([w["org"], w["foreign"]],),
            )


def make(w, actor="owner", event=None, **fields):
    body = {"name": "Finishers", "percentOff": 20, "appliesTo": "any", "kind": "shared"}
    body.update(fields)
    return call(w, "POST", "coupons", actor=actor, body=body, event=event)


def buy(w, token, items, code=None, order_id=None):
    body = {"orderId": order_id or key(), "items": items}
    if code is not None:
        body["couponCode"] = code
    return participant(w, "POST", "orders", token, body=body)


def check(w, token, code):
    return participant(w, "POST", "coupons/check", token, body={"code": code})


def reason(response):
    assert response.status_code == 409, response.text
    return response.json()["reason"]


def attempt_of(order_id):
    return sql(
        "SELECT id, provider_payment_reference, amount_minor FROM marathon.payment_attempts "
        "WHERE order_id=%s",
        (order_id,),
    )[0]


def test_organizer_creates_and_lists_coupons_with_billing_authority(coupon_case):
    w = coupon_case
    shared = make(w, code="race-day 20", maxUses=50)
    assert shared.status_code == 201, shared.text
    view = shared.json()
    assert view["code"] == "RACEDAY20" and view["kind"] == "shared"
    assert (view["percentOff"], view["codeCount"], view["used"], view["maxUses"]) == (20, 1, 0, 50)
    batch = make(w, name="Sponsors", kind="single_use", count=5, percentOff=100)
    assert batch.status_code == 201 and batch.json()["code"] is None
    codes = call(w, "GET", f"coupons/{batch.json()['id']}/codes", actor="owner").json()["codes"]
    assert len({c["code"] for c in codes}) == 5 and {c["status"] for c in codes} == {"unused"}
    generated = make(w, name="Generated").json()["code"]
    assert len(generated) == 8 and generated.isalnum()
    listed = call(w, "GET", "coupons", actor="owner").json()["coupons"]
    assert [c["name"] for c in listed] == ["Generated", "Sponsors", "Finishers"]
    # A code is unique in its event; shapes are checked.
    assert make(w, code="RACEDAY20").status_code == 409
    for bad in (
        {"percentOff": 15},
        {"percentOff": 110},
        {"kind": "single_use"},
        {"kind": "single_use", "count": 3, "maxUses": 2},
        {"count": 3},
        {"code": "ab"},
        {"appliesTo": "everything"},
    ):
        assert make(w, **bad).status_code == 422, bad
    # Photographers and unassigned billing members have no say; the foreign tenant sees none.
    assert make(w, actor="photo").status_code == 403
    assert make(w, actor="billing").status_code == 403
    assert call(w, "GET", "coupons", actor="photo").status_code == 403
    off = call(w, "PUT", f"coupons/{view['id']}", actor="owner", body={"active": False})
    assert off.json()["active"] is False
    # Codes never reach audit records.
    trail = json.dumps(
        sql(
            "SELECT action, safe_metadata FROM marathon.audit_events WHERE organization_id=%s",
            (w["org"],),
        ),
        default=str,
    )
    assert "coupon.created" in trail and "coupon.turned_off" in trail
    assert "RACEDAY20" not in trail and generated not in trail
    assert not any(c["code"] in trail for c in codes)


def test_discounted_order_is_paid_for_the_reduced_amount(coupon_case):
    w = coupon_case
    make(w, code="SAVE20")
    token = session_for(w, w["runner"])
    quote = check(w, token, "save-20")
    assert quote.status_code == 200
    assert quote.json() == {"name": "Finishers", "percentOff": 20, "appliesTo": "any"}
    created = buy(w, token, [single(w)], code=" save20 ")
    assert created.status_code == 201, created.text
    view = created.json()["order"]
    assert (view["totalMinor"], view["subtotalMinor"], view["discountMinor"]) == (
        "400",
        "500",
        "100",
    )
    assert view["coupon"] == {"name": "Finishers", "percentOff": 20}
    assert created.json()["accessGranted"] is False
    assert participant(w, "POST", f"orders/{view['id']}/checkout", token).status_code == 200
    attempt = attempt_of(view["id"])
    assert attempt[2] == 400
    assert deliver(w, attempt).json() == {"status": "processed"}
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("paid",)]
    assert download(w, token).status_code == 200
    # Once per runner, even for other photos.
    assert reason(check(w, token, "SAVE20")) == "coupon_already_used"
    assert reason(buy(w, token, [PACKAGE], code="SAVE20")) == "coupon_already_used"
    listed = call(w, "GET", "coupons", actor="owner").json()["coupons"][0]
    assert (listed["used"], listed["reserved"]) == (1, 0)
    sales = call(w, "GET", "orders", actor="owner").json()["orders"][0]
    assert (sales["couponName"], sales["couponPercentOff"], sales["discountMinor"]) == (
        "Finishers",
        20,
        "100",
    )
    assert sales["totalMinor"] == "400"
    # A coupon order is refunded whole, for what was paid.
    line = sales["lines"][0]["id"]
    part = call(
        w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={"orderItemIds": [line]}
    )
    # One line is every line here, so this is the full refund.
    assert part.status_code == 201 and part.json()["amountMinor"] == "400"


def test_partial_refund_of_a_coupon_order_is_refused(coupon_case):
    w = coupon_case
    make(w, code="HALFOFF", percentOff=50)
    token = session_for(w, w["runner"])
    created = buy(w, token, [single(w), PACKAGE], code="HALFOFF")
    assert created.status_code == 201, created.text
    view = created.json()["order"]
    assert view["discountMinor"] == str(int(view["subtotalMinor"]) // 2)
    participant(w, "POST", f"orders/{view['id']}/checkout", token)
    assert deliver(w, attempt_of(view["id"])).json() == {"status": "processed"}
    line = view["items"][0]["id"]
    refused = call(
        w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={"orderItemIds": [line]}
    )
    assert reason(refused) == "coupon_full_refund_only"
    whole = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert whole.status_code == 201 and whole.json()["amountMinor"] == view["totalMinor"]


def test_full_coupon_unlocks_at_once_without_payment(coupon_case):
    w = coupon_case
    make(w, code="FREEPHOTO", percentOff=100, appliesTo="single_photo")
    token = session_for(w, w["runner"])
    created = buy(w, token, [single(w)], code="freephoto")
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["accessGranted"] is True
    assert body["order"]["state"] == "paid" and body["order"]["totalMinor"] == "0"
    assert sql(
        "SELECT count(*) FROM marathon.payment_attempts WHERE order_id=%s", (body["order"]["id"],)
    ) == [(0,)]
    assert sql(
        "SELECT grant_reason, access_kind FROM marathon.download_entitlements "
        "WHERE organization_id=%s AND revoked_at IS NULL",
        (w["org"],),
    ) == [("purchase", "photo")]
    assert download(w, token).status_code == 200
    again = participant(w, "POST", f"orders/{body['order']['id']}/checkout", token)
    assert again.json()["state"] == "paid"
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE organization_id=%s AND action=%s",
        (w["org"], "order.paid_by_coupon"),
    ) == [(1,)]
    # Nothing to refund: no payment was taken.
    assert (
        call(w, "POST", f"orders/{body['order']['id']}/refunds", actor="owner", body={}).status_code
        == 404
    )


def test_applies_to_cap_switch_and_expiry(coupon_case):
    w = coupon_case
    make(w, code="PACKONLY", appliesTo="all_event_photos")
    capped = make(w, name="First one", code="FIRSTONE", maxUses=1).json()
    # A past expiry is refused; one that has passed since creation ends the coupon.
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    assert make(w, name="Old", code="OLDCODE", expiresAt=past).status_code == 422
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    old = make(w, name="Old", code="OLDCODE", expiresAt=future).json()
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "UPDATE marathon.coupons SET expires_at = now() - interval '1 day' WHERE id=%s",
            (old["id"],),
        )
    token = session_for(w, w["runner"])
    assert reason(buy(w, token, [single(w)], code="PACKONLY")) == "coupon_not_applicable"
    other = session_for(w, runner(w, "0002"))
    assert reason(check(w, token, "OLDCODE")) == "coupon_expired"
    assert reason(buy(w, token, [PACKAGE], code="OLDCODE")) == "coupon_expired"
    assert buy(w, token, [PACKAGE], code="FIRSTONE").status_code == 201
    assert reason(check(w, other, "FIRSTONE")) == "coupon_used_up"
    call(w, "PUT", f"coupons/{capped['id']}", actor="owner", body={"active": False})
    assert reason(check(w, other, "FIRSTONE")) == "coupon_invalid"


def test_single_use_code_is_released_when_its_order_ends_unpaid(coupon_case):
    w = coupon_case
    batch = make(w, kind="single_use", count=1, percentOff=50).json()
    code = call(w, "GET", f"coupons/{batch['id']}/codes", actor="owner").json()["codes"][0]["code"]
    first = session_for(w, w["runner"])
    second_runner = runner(w, "0002")
    second = session_for(w, second_runner)
    view = buy(w, first, [PACKAGE], code=code.lower()).json()["order"]
    participant(w, "POST", f"orders/{view['id']}/checkout", first)
    codes = call(w, "GET", f"coupons/{batch['id']}/codes", actor="owner").json()["codes"]
    assert codes[0]["status"] == "reserved"
    assert reason(check(w, second, code)) == "coupon_used_up"
    assert deliver(w, attempt_of(view["id"]), "payment.cancelled").json()["status"] == "processed"
    assert sql(
        "SELECT released_at IS NOT NULL FROM marathon.coupon_redemptions WHERE order_id=%s",
        (view["id"],),
    ) == [(True,)]
    assert check(w, second, code).status_code == 200


def test_unstarted_coupon_order_goes_stale_and_frees_its_use(coupon_case):
    w = coupon_case
    batch = make(w, kind="single_use", count=1).json()
    code = call(w, "GET", f"coupons/{batch['id']}/codes", actor="owner").json()["codes"][0]["code"]
    token = session_for(w, w["runner"])
    view = buy(w, token, [PACKAGE], code=code).json()["order"]
    other = session_for(w, runner(w, "0002"))
    assert reason(check(w, other, code)) == "coupon_used_up"
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "UPDATE marathon.orders SET created_at = created_at - interval '31 minutes' "
            "WHERE id=%s",
            (view["id"],),
        )
    assert check(w, other, code).status_code == 200
    assert (
        reason(participant(w, "POST", f"orders/{view['id']}/checkout", token))
        == "coupon_hold_expired"
    )
    # The runner's own new order with the coupon replaces the stale one.
    again = buy(w, token, [PACKAGE], code=code)
    assert again.status_code == 201 and again.json()["supersededOrderIds"] == [view["id"]]


def test_wrong_codes_are_limited_per_runner(coupon_case):
    w = coupon_case
    make(w, code="REALCODE")
    token = session_for(w, w["runner"])
    for attempt in range(10):
        guess = (
            check(w, token, f"GUESS{attempt:03d}")
            if attempt % 2
            else buy(w, token, [single(w)], code=f"GUESS{attempt:03d}")
        )
        assert reason(guess) == "coupon_invalid"
    assert sql(
        "SELECT count(*) FROM marathon.coupon_code_failures WHERE organization_id=%s",
        (w["org"],),
    ) == [(10,)]
    assert reason(check(w, token, "REALCODE")) == "coupon_rate_limited"
    assert reason(buy(w, token, [single(w)], code="REALCODE")) == "coupon_rate_limited"
    # Another runner is not limited; the check needs a session and the site's origin.
    assert check(w, session_for(w, runner(w, "0002")), "REALCODE").status_code == 200
    assert check(w, None, "REALCODE").status_code == 401
    no_origin = participant(w, "POST", "coupons/check", token, body={"code": "X"}, origin=False)
    assert no_origin.status_code == 403


def test_coupons_stay_in_their_event_and_tenant(coupon_case):
    w = coupon_case
    make(w, code="HOMEONLY")
    make(w, code="OTHEREVT", event=w["other"])
    token = session_for(w, w["runner"])
    assert reason(check(w, token, "OTHEREVT")) == "coupon_invalid"
    foreign = session_for(
        w,
        runner(w, "0009", org=w["foreign"], event=w["foreign_event"]),
        org=w["foreign"],
        event=w["foreign_event"],
    )
    assert reason(check(w, foreign, "HOMEONLY")) == "coupon_invalid"
    assert call(w, "GET", "coupons", actor="owner", event=w["foreign_event"]).status_code in (
        403,
        404,
    )


def test_database_guards_for_the_api_login(coupon_case):
    w = coupon_case
    coupon = make(w, code="GUARDED").json()
    token = session_for(w, w["runner"])
    view = buy(w, token, [single(w)], code="GUARDED").json()["order"]
    plain = buy(w, session_for(w, runner(w, "0002")), [PACKAGE]).json()["order"]
    keys = {
        "id": view["id"],
        "plain": plain["id"],
        "c": coupon["id"],
        "o": w["org"],
        "e": w["event"],
    }
    for statement in (
        # Only the switch changes; coupons are never deleted.
        "UPDATE marathon.coupons SET percent_off=100 WHERE id=:c",
        "DELETE FROM marathon.coupons WHERE id=:c",
        "UPDATE marathon.coupon_codes SET code='FORGED' WHERE coupon_id=:c",
        # A redemption cannot be changed, deleted or released while its order is open.
        "UPDATE marathon.coupon_redemptions SET discount_minor=500 WHERE order_id=:id",
        "UPDATE marathon.coupon_redemptions SET released_at=now() WHERE order_id=:id",
        "DELETE FROM marathon.coupon_redemptions WHERE order_id=:id",
        # No coupon for an order already snapshotted.
        """INSERT INTO marathon.coupon_redemptions (organization_id, event_id, coupon_id,
             coupon_code_id, registration_id, order_id, percent_off, applies_to,
             eligible_minor, discount_minor)
           SELECT :o, :e, :c, k.id, o.registration_id, o.id, 20, 'any', 500, 100
           FROM marathon.coupon_codes k, marathon.orders o
           WHERE k.coupon_id=:c AND o.id=:plain""",
        # A non-zero order is paid only by a full capture.
        "UPDATE marathon.orders SET status='paid', paid_at=now() WHERE id=:id",
        "UPDATE marathon.orders SET status='paid', paid_at=now() WHERE id=:plain",
    ):
        with pytest.raises(DBAPIError):
            _as_app(w, statement, keys)


def test_abandoned_payments_and_own_unstarted_orders_do_not_keep_a_use(coupon_case):
    w = coupon_case
    capped = make(w, code="ONLYONCE", maxUses=1).json()
    first = session_for(w, w["runner"])
    # The runner's own order that never started checkout: Apply answers as Buy would.
    stale = buy(w, first, [PACKAGE], code="ONLYONCE").json()["order"]
    assert check(w, first, "ONLYONCE").status_code == 200
    again = buy(w, first, [PACKAGE], code="ONLYONCE")
    assert again.status_code == 201 and again.json()["supersededOrderIds"] == [stale["id"]]
    view = again.json()["order"]
    assert participant(w, "POST", f"orders/{view['id']}/checkout", first).status_code == 200
    other = session_for(w, runner(w, "0002"))
    assert reason(check(w, other, "ONLYONCE")) == "coupon_used_up"
    # The first runner leaves the payment page; once the payment window has passed, another
    # runner's check or order ends that payment and frees the use.
    w["payments"].payment_window_seconds = 60
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "UPDATE marathon.payment_attempts SET created_at = created_at - interval '1 hour' "
            "WHERE order_id=%s",
            (view["id"],),
        )
    assert check(w, other, "ONLYONCE").status_code == 200
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("cancelled",)]
    assert buy(w, other, [PACKAGE], code="ONLYONCE").status_code == 201
    listed = call(w, "GET", "coupons", actor="owner").json()["coupons"]
    assert [(c["id"], c["reserved"]) for c in listed] == [(capped["id"], 1)]


def test_replaying_a_free_coupon_order_reports_its_access(coupon_case):
    w = coupon_case
    make(w, code="ALLFREE", percentOff=100)
    token = session_for(w, w["runner"])
    order_id = key()
    first = buy(w, token, [single(w)], code="ALLFREE", order_id=order_id)
    assert first.status_code == 201 and first.json()["accessGranted"] is True
    replay = buy(w, token, [single(w)], code="all-free", order_id=order_id)
    assert replay.status_code == 200 and replay.json()["accessGranted"] is True
    # A retry still replays after the coupon is turned off, and counts no wrong code.
    coupon = call(w, "GET", "coupons", actor="owner").json()["coupons"][0]
    call(w, "PUT", f"coupons/{coupon['id']}", actor="owner", body={"active": False})
    again = buy(w, token, [single(w)], code="ALLFREE", order_id=order_id)
    assert again.status_code == 200 and again.json()["accessGranted"] is True
    assert sql(
        "SELECT count(*) FROM marathon.coupon_code_failures WHERE organization_id=%s",
        (w["org"],),
    ) == [(0,)]
    assert reason(buy(w, token, [single(w)], order_id=order_id)) == "order_id_reused"
