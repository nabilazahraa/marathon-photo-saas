"""P5-001 orders and checkout on restricted LOGINs, real RLS and synthetic providers.

Covers price and merchant snapshots, explicit idempotent checkout states, duplicate
purchase prevention, free/prepaid/paid gallery modes, organizer gallery-mode authority,
and cross-tenant, cross-event and cross-registration denial.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import process, results, runner, sql
from test_bib_rematching import contribute_face, synthetic_face_evidence
from test_match_review import review
from test_photo_deletion import publish
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.participant import SyntheticChallengeAdapter
from marathon_api.payments import FreeTestModeAdapter, install_payment_adapter

COMMERCE_TABLES = (
    "payment_webhook_events",
    "payment_captures_to_refund",
    "payment_reconciliation_findings",
    "payment_attempts",
    "merchant_webhook_endpoints",
    "download_events",
    "order_checkouts",
    "order_snapshots",
    "event_gallery_settings",
    "download_entitlements",
    "order_items",
    "orders",
    "photo_products",
    "event_payment_settings",
    "merchant_accounts",
    "participant_sessions",
    "participant_auth_challenges",
    # Synthetic face evidence from the mixed-evidence test.
    "photo_match_evidence",
    "face_enrollments",
    "participant_consent_events",
    "detected_faces",
)


def key():
    return str(uuid4())


@pytest.fixture
def orders_case(request):
    w = request.getfixturevalue("_ocr_case")
    context = w["client"].app.state.context
    w["context"] = context
    w["runner"] = runner(w)
    # P5-002: the free test-mode payment adapter (no money moves).
    w["payments"] = FreeTestModeAdapter(context.config)
    install_payment_adapter(w["client"].app, context.config, w["payments"])
    assert w["worker"].process(w["message"]).state == "completed"
    assert process(w).state == "completed"
    assert publish(w) == 204
    w["match"] = results(w)[0][0]
    # Bib matches need staff approval before they can be bought (AGENTS.md).
    assert review(w).status_code == 200
    for org, event in ((w["org"], w["event"]), (w["foreign"], w["foreign_event"])):
        merchant = uuid4()
        sql(
            """INSERT INTO marathon.merchant_accounts
               (id,organization_id,provider,provider_merchant_reference,status)
               VALUES (%s,%s,'test',%s,'verified')""",
            (merchant, org, "acct_" + uuid4().hex),
        )
        sql(
            """INSERT INTO marathon.event_payment_settings
               (organization_id,event_id,merchant_account_id,currency,status)
               VALUES (%s,%s,%s,'USD','verified')""",
            (org, event, merchant),
        )
    prices(w, single=500, package=2500)
    # The other event and the foreign tenant sell too, so their refusals come from the
    # photo scope check rather than missing settings.
    sql(
        """INSERT INTO marathon.event_payment_settings
           (organization_id,event_id,merchant_account_id,currency,status)
           SELECT organization_id,%s,merchant_account_id,currency,status
           FROM marathon.event_payment_settings WHERE event_id=%s""",
        (w["other"], w["event"]),
    )
    for org, event in ((w["org"], w["other"]), (w["foreign"], w["foreign_event"])):
        for kind, price in (("single_photo", 500), ("all_event_photos", 2500)):
            sql(
                """INSERT INTO marathon.photo_products
                   (organization_id,event_id,product_kind,currency,price_minor)
                   VALUES (%s,%s,%s,'USD',%s)""",
                (org, event, kind, price),
            )
    yield w
    orgs = [w["org"], w["foreign"]]
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        # Teardown only: skip the insert-only and frozen-line guards.
        conn.execute("SET session_replication_role = replica")
        for table in COMMERCE_TABLES:
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])", (orgs,)
            )


def prices(w, *, single=None, package=None, currency="USD", actor="owner"):
    body = {}
    if single is not None:
        body["singlePhoto"] = {"priceMinor": single, "currency": currency}
    if package is not None:
        body["allEventPhotos"] = {"priceMinor": package, "currency": currency}
    assert call(w, "PUT", "pricing", body=body, actor=actor).status_code == 200


def session_for(w, registration, *, org=None, event=None):
    adapter = SyntheticChallengeAdapter(w["context"].db, w["context"].config)
    org, event = org or w["org"], event or w["event"]
    return adapter.consume(adapter.issue(org, event, registration))


def participant(w, method, path, token, *, body=None, headers=None, origin=True):
    sent = dict(headers or {})
    if origin:
        sent["Origin"] = w["context"].config.allowed_origin
    if token is not None:
        # Header, not the shared cookie jar, so concurrent calls cannot swap sessions.
        sent["Cookie"] = f"participant_session={token}"
    return w["client"].request(method, f"/v1/participant/{path}", json=body, headers=sent)


def order(w, token, items, order_id=None):
    return participant(
        w, "POST", "orders", token, body={"orderId": order_id or key(), "items": items}
    )


def single(w, photo=None):
    return {"productKind": "single_photo", "photoId": str(photo or w["photo"])}


PACKAGE = {"productKind": "all_event_photos"}


def mode(w, value, actor="owner", event=None):
    return call(w, "PUT", "gallery-mode", body={"mode": value}, actor=actor, event=event)


def count(table, org):
    return sql(f"SELECT count(*) FROM marathon.{table} WHERE organization_id=%s", (org,))[0][0]


def audits(w, action):
    return sql(
        "SELECT safe_metadata FROM marathon.audit_events WHERE organization_id=%s AND action=%s",
        (w["org"], action),
    )


def manual_entitlement(w, registration, photo=None):
    sql(
        """INSERT INTO marathon.download_entitlements
           (organization_id,event_id,registration_id,access_kind,photo_id,grant_reason,
            granted_by_membership_id)
           VALUES (%s,%s,%s,%s,%s,'manual',%s)""",
        (
            w["org"],
            w["event"],
            registration,
            "photo" if photo else "event_all",
            photo,
            w["members"]["owner"],
        ),
    )


def test_paid_order_snapshots_prices_and_merchant_and_grants_nothing(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    listing = participant(w, "GET", "orders", token)
    assert listing.status_code == 200
    assert listing.json()["galleryMode"] == "paid"
    assert listing.json()["paymentsReady"] is True
    assert {p["productKind"]: p["priceMinor"] for p in listing.json()["prices"]} == {
        "single_photo": "500",
        "all_event_photos": "2500",
    }

    created = order(w, token, [single(w)])
    assert created.status_code == 201, created.text
    body = created.json()
    view = body["order"]
    assert body["accessGranted"] is False
    assert view["state"] == "pending" and view["totalMinor"] == "500"
    assert view["currency"] == "USD"
    assert [(i["productKind"], i["photoId"], i["unitPriceMinor"]) for i in view["items"]] == [
        ("single_photo", str(w["photo"]), "500")
    ]
    snapshot = sql(
        """SELECT s.item_ids, s.provider, s.provider_merchant_reference, s.total_minor,
                  m.provider_merchant_reference, o.merchant_account_id = s.merchant_account_id
           FROM marathon.order_snapshots s
           JOIN marathon.merchant_accounts m ON m.id = s.merchant_account_id
           JOIN marathon.orders o ON o.id = s.order_id
           WHERE s.order_id=%s""",
        (view["id"],),
    )[0]
    assert [str(i) for i in snapshot[0]] == [view["items"][0]["id"]]
    assert snapshot[1] == "test" and snapshot[2] == snapshot[4] and snapshot[5]
    assert snapshot[3] == 500

    # Price change afterwards leaves the order, its lines and its snapshot untouched.
    prices(w, single=900)
    again = participant(w, "GET", f"orders/{view['id']}", token).json()
    assert again["totalMinor"] == "500" and again["items"][0]["unitPriceMinor"] == "500"

    checkout = participant(w, "POST", f"orders/{view['id']}/checkout", token)
    assert checkout.status_code == 200
    expected = {
        "orderId": view["id"],
        "state": "awaiting_payment",
        "paymentUrl": None,
        "paymentFields": None,
    }
    assert checkout.json() == expected
    assert participant(w, "POST", f"orders/{view['id']}/checkout", token).json() == expected
    assert count("order_checkouts", w["org"]) == 1
    # Checkout opens one provider payment (P5-002) and still grants nothing; only a
    # verified provider callback can.
    assert count("download_entitlements", w["org"]) == 0
    assert sql(
        "SELECT status, amount_minor, currency FROM marathon.payment_attempts WHERE order_id=%s",
        (view["id"],),
    ) == [("pending", 500, "USD")]
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("pending",)]
    assert len(audits(w, "order.created")) == 1
    assert len(audits(w, "order.checkout_started")) == 1
    metadata = audits(w, "order.created")[0][0]
    assert metadata["totalMinor"] == 500 and metadata["currency"] == "usd"
    assert "acct_" not in str(audits(w, "order.created"))


def test_order_creation_is_idempotent_per_client_order_id(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    order_id = key()
    first = order(w, token, [single(w), PACKAGE], order_id)
    assert first.status_code == 201
    assert first.json()["order"]["id"] == order_id
    replay = order(w, token, [PACKAGE, single(w)], order_id)
    assert replay.status_code == 200
    assert replay.json()["order"] == first.json()["order"]
    assert first.json()["order"]["totalMinor"] == "3000"
    assert first.json()["order"]["paidAt"] is None
    reused = order(w, token, [PACKAGE], order_id)
    assert reused.status_code == 409 and reused.json()["reason"] == "order_id_reused"
    # Another runner reusing the id gets a plain conflict and learns nothing about it.
    other = order(w, session_for(w, runner(w, "0002")), [PACKAGE], order_id)
    assert other.status_code == 409 and "reason" not in other.json()
    assert count("orders", w["org"]) == 1
    for bad in (None, "not-a-uuid", "00000000-0000-1000-8000-000000000000"):
        body = {"items": [PACKAGE]} | ({} if bad is None else {"orderId": bad})
        assert participant(w, "POST", "orders", token, body=body).status_code == 422
    assert count("orders", w["org"]) == 1


def test_concurrent_orders_for_the_same_photo_leave_one_live_order(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(order, w, token, [single(w)]) for _ in range(2)]
        codes = sorted(f.result().status_code for f in futures)
    # Serialized per runner: the later order supersedes the earlier unstarted one.
    assert codes == [201, 201]
    assert sorted(
        r[0]
        for r in sql("SELECT status FROM marathon.orders WHERE organization_id=%s", (w["org"],))
    ) == ["cancelled", "pending"]


def test_duplicates_are_prevented_or_flagged_before_payment(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    first = order(w, token, [single(w)]).json()["order"]
    # An order that never started checkout is superseded, not a permanent block.
    second = order(w, token, [single(w)])
    assert second.status_code == 201
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (first["id"],)) == [("cancelled",)]
    assert participant(w, "GET", f"orders/{first['id']}", token).json()["state"] == "cancelled"
    assert second.json()["supersededOrderIds"] == [first["id"]]
    assert [a[0]["reason"] for a in audits(w, "order.cancelled")] == ["superseded"]
    # Once checkout has started the item is blocked until that order resolves.
    second_id = second.json()["order"]["id"]
    assert participant(w, "POST", f"orders/{second_id}/checkout", token).status_code == 200
    dup = order(w, token, [single(w)])
    assert dup.status_code == 409 and dup.json()["reason"] == "in_open_order"
    # P5-012: a package covers every photo, so it overlaps the open single-photo payment
    # (tests/test_payfast_simulation.py covers the reverse and the checkout-time check).
    package = order(w, token, [PACKAGE])
    assert package.status_code == 409 and package.json()["reason"] == "in_open_order"
    # Owning the photo blocks buying it again, and checkout of an open order containing it.
    third = order(w, token, [PACKAGE, single(w)])
    assert third.status_code == 409
    manual_entitlement(w, w["runner"], w["photo"])
    owned = order(w, token, [single(w)])
    assert owned.status_code == 409 and owned.json()["reason"] == "already_owned"


def test_partial_overlap_supersedes_the_whole_old_order_and_reports_it(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    both = order(w, token, [single(w), PACKAGE]).json()["order"]
    created = order(w, token, [PACKAGE]).json()
    assert created["supersededOrderIds"] == [both["id"]]
    assert participant(w, "GET", f"orders/{both['id']}", token).json()["state"] == "cancelled"
    # The photo that dropped out of the cancelled order can be ordered again.
    assert order(w, token, [single(w)]).json()["supersededOrderIds"] == []


def test_owned_photo_blocks_checkout_of_an_unstarted_order(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    created = order(w, token, [single(w)]).json()["order"]
    manual_entitlement(w, w["runner"], w["photo"])
    blocked = participant(w, "POST", f"orders/{created['id']}/checkout", token)
    assert blocked.status_code == 409 and blocked.json()["reason"] == "already_owned"
    assert count("order_checkouts", w["org"]) == 0


def test_package_over_owned_single_is_flagged_and_owned_package_blocks_all(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    manual_entitlement(w, w["runner"], w["photo"])
    flagged = order(w, token, [PACKAGE])
    assert flagged.status_code == 201
    assert flagged.json()["ownedPhotoOverlap"] == [str(w["photo"])]
    manual_entitlement(w, w["runner"])
    listing = participant(w, "GET", "orders", token).json()
    assert listing["ownsAllEventPhotos"] is True
    assert order(w, token, [PACKAGE]).json()["reason"] == "already_owned"
    assert order(w, token, [single(w)]).json()["reason"] == "already_owned"


def test_request_shape_is_validated(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    for items in ([], [single(w), single(w)], [PACKAGE, PACKAGE]):
        assert order(w, token, items).status_code == 422
    for extra in (
        {"productKind": "single_photo"},
        {"productKind": "all_event_photos", "photoId": str(w["photo"])},
        {"productKind": "single_photo", "photoId": str(w["photo"]), "priceMinor": 1},
        {"productKind": "gift_card"},
    ):
        assert order(w, token, [extra]).status_code == 422
    smuggled = participant(
        w,
        "POST",
        "orders",
        token,
        body={"orderId": key(), "items": [PACKAGE], "registrationId": str(uuid4())},
    )
    assert smuggled.status_code == 422
    assert count("orders", w["org"]) == 0


def test_free_mode_grants_access_once_without_an_order(orders_case):
    w = orders_case
    assert mode(w, "free").json() == {"eventId": str(w["event"]), "mode": "free"}
    token = session_for(w, w["runner"])
    assert participant(w, "GET", "orders", token).json()["galleryMode"] == "free"
    for _ in range(2):
        granted = order(w, token, [PACKAGE])
        assert granted.status_code == 200
        assert granted.json() == {
            "galleryMode": "free",
            "order": None,
            "accessGranted": True,
            "ownedPhotoOverlap": [],
            "supersededOrderIds": [],
        }
    assert sql(
        """SELECT access_kind, grant_reason, registration_id FROM marathon.download_entitlements
           WHERE organization_id=%s""",
        (w["org"],),
    ) == [("event_all", "free_event", w["runner"])]
    assert count("orders", w["org"]) == 0
    assert len(audits(w, "entitlement.free_granted")) == 1


def test_prepaid_mode_grants_and_sells_nothing(orders_case):
    w = orders_case
    assert mode(w, "prepaid").json()["mode"] == "prepaid"
    assert sql(
        """SELECT e.gallery_mode, g.prepaid FROM marathon.events e
           JOIN marathon.event_gallery_settings g ON g.event_id = e.id WHERE e.id=%s""",
        (w["event"],),
    ) == [("paid", True)]
    token = session_for(w, w["runner"])
    for items in ([PACKAGE], [single(w)]):
        refused = order(w, token, items)
        assert refused.status_code == 409 and refused.json()["reason"] == "prepaid_gallery"
    assert count("orders", w["org"]) == 0
    assert count("download_entitlements", w["org"]) == 0
    # The frozen v0.2 guard also refuses free grants on a prepaid event.
    with pytest.raises(psycopg.errors.RaiseException):
        sql(
            """INSERT INTO marathon.download_entitlements
               (organization_id,event_id,registration_id,access_kind,grant_reason)
               VALUES (%s,%s,%s,'event_all','free_event')""",
            (w["org"], w["event"], w["runner"]),
        )
    # Switching to free clears the prepaid flag; an events PATCH to free also wins.
    assert mode(w, "free").json()["mode"] == "free"
    assert sql(
        "SELECT prepaid FROM marathon.event_gallery_settings WHERE event_id=%s", (w["event"],)
    ) == [(False,)]
    assert mode(w, "prepaid").json()["mode"] == "prepaid"
    sql("UPDATE marathon.events SET gallery_mode='free' WHERE id=%s", (w["event"],))
    assert call(w, "GET", "gallery-mode", actor="owner").json()["mode"] == "free"


def test_mode_change_after_order_blocks_checkout(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    created = order(w, token, [single(w)]).json()["order"]
    for value in ("prepaid", "free"):
        assert mode(w, value).status_code == 200
        refused = participant(w, "POST", f"orders/{created['id']}/checkout", token)
        assert refused.status_code == 409 and refused.json()["reason"] == "gallery_mode_changed"
    assert mode(w, "paid").status_code == 200
    sql(
        "UPDATE marathon.event_payment_settings SET status='disabled' WHERE event_id=%s",
        (w["event"],),
    )
    refused = participant(w, "POST", f"orders/{created['id']}/checkout", token)
    assert refused.json()["reason"] == "payments_not_ready"
    assert order(w, token, [PACKAGE]).json()["reason"] == "payments_not_ready"
    assert participant(w, "GET", "orders", token).json()["paymentsReady"] is False
    assert count("order_checkouts", w["org"]) == 0


def test_missing_price_or_currency_mismatch_refuses(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    assert (
        call(w, "PUT", "pricing", body={"allEventPhotos": None}, actor="owner").status_code == 200
    )
    assert order(w, token, [PACKAGE]).json()["reason"] == "price_unavailable"
    prices(w, single=500, currency="EUR")
    assert order(w, token, [single(w)]).json()["reason"] == "price_unavailable"
    assert count("orders", w["org"]) == 0


def test_unpublished_or_rejected_photos_cannot_be_bought(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    assert review(w, "reject", "approved").status_code == 200
    assert order(w, token, [single(w)]).status_code == 404
    # Reset returns the match to an unreviewed candidate: still not buyable.
    assert review(w, "reset", "rejected").status_code == 200
    assert order(w, token, [single(w)]).status_code == 404
    assert review(w).status_code == 200
    assert order(w, token, [single(w)]).status_code == 201
    assert (
        call(
            w, "PATCH", f"photos/{w['photo']}", body={"publicationStatus": "hidden"}, actor="owner"
        ).status_code
        == 204
    )
    # The matched runner, whose open order would otherwise be superseded, is refused.
    assert order(w, token, [single(w)]).status_code == 404
    assert count("orders", w["org"]) == 1


@pytest.mark.parametrize("change", ["reject", "hide"])
def test_rejection_or_unpublication_after_ordering_blocks_checkout(orders_case, change):
    w = orders_case
    token = session_for(w, w["runner"])
    created = order(w, token, [single(w)]).json()["order"]
    if change == "reject":
        assert review(w, "reject", "approved").status_code == 200
    else:
        assert (
            call(
                w,
                "PATCH",
                f"photos/{w['photo']}",
                body={"publicationStatus": "hidden"},
                actor="owner",
            ).status_code
            == 204
        )
    refused = participant(w, "POST", f"orders/{created['id']}/checkout", token)
    assert refused.status_code == 409 and refused.json()["reason"] == "item_unavailable"
    assert count("order_checkouts", w["org"]) == 0


def test_download_follows_the_purchase_rule(orders_case):
    w = orders_case
    assert mode(w, "free").status_code == 200
    token = session_for(w, w["runner"])
    assert order(w, token, [PACKAGE]).json()["accessGranted"] is True
    entitlement = sql(
        "SELECT id FROM marathon.download_entitlements WHERE registration_id=%s", (w["runner"],)
    )[0][0]
    insert = """INSERT INTO marathon.download_events(organization_id,event_id,registration_id,
        photo_id,entitlement_id,signed_url_expires_at)
        VALUES (:o,:e,:r,:p,:ent,now() + interval '5 minutes')"""
    params = {"o": w["org"], "e": w["event"], "r": w["runner"], "p": w["photo"], "ent": entitlement}
    # An approved match is deliverable; after a staff rejection it is not.
    _as_app(w, insert, params)
    assert review(w, "reject", "approved").status_code == 200
    with pytest.raises(DBAPIError):
        _as_app(w, insert, params)


def test_unreviewed_bib_match_is_neither_buyable_nor_deliverable(orders_case):
    w = orders_case
    assert review(w, "reset", "approved").status_code == 200
    assert results(w)[0][2] == "candidate"
    token = session_for(w, w["runner"])
    assert order(w, token, [single(w)]).status_code == 404
    with w["context"].db.tenant(w["org"]) as session:
        assert not session.scalar(
            text("SELECT marathon.photo_purchasable(:o,:e,:r,:p)"),
            {"o": w["org"], "e": w["event"], "r": w["runner"], "p": w["photo"]},
        )


def test_face_first_row_with_only_bib_evidence_still_needs_approval(orders_case):
    # A match row keeps the source of its first contributor (0012). A row that began as a
    # face match and now rests only on bib evidence must not count as a strong face match.
    w = orders_case
    assert review(w, "reset", "approved").status_code == 200
    face, enrollment = synthetic_face_evidence(w, w["runner"])
    assert contribute_face(w, w["runner"], face, enrollment) == w["match"]
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            """UPDATE marathon.photo_registration_matches SET source_kind='face',
               detected_bib_id=NULL, detected_face_id=%s, face_enrollment_id=%s WHERE id=%s""",
            (face, enrollment, w["match"]),
        )
    with w["context"].db.tenant(w["org"]) as session:
        evidence = session.execute(
            text(
                "SELECT source_kind, is_active FROM marathon.photo_match_evidence "
                "WHERE match_id=:m ORDER BY source_kind"
            ),
            {"m": w["match"]},
        ).all()
        assert [tuple(row) for row in evidence] == [("bib", True), ("face", False)]
        assert not session.scalar(
            text("SELECT marathon.photo_purchasable(:o,:e,:r,:p)"),
            {"o": w["org"], "e": w["event"], "r": w["runner"], "p": w["photo"]},
        )
    assert order(w, session_for(w, w["runner"]), [single(w)]).status_code == 404


def test_cross_registration_event_and_tenant_purchase_is_denied(orders_case):
    w = orders_case
    owner_token = session_for(w, w["runner"])
    created = order(w, owner_token, [single(w)]).json()["order"]

    neighbour = session_for(w, runner(w, "0002"))
    other_event = session_for(w, runner(w, "0001", event=w["other"]), event=w["other"])
    foreign = session_for(
        w,
        runner(w, "0001", org=w["foreign"], event=w["foreign_event"]),
        org=w["foreign"],
        event=w["foreign_event"],
    )
    for token in (neighbour, other_event, foreign):
        assert order(w, token, [single(w)]).status_code == 404
        assert participant(w, "GET", f"orders/{created['id']}", token).status_code == 404
        assert participant(w, "POST", f"orders/{created['id']}/checkout", token).status_code == 404
        assert participant(w, "GET", "orders", token).json()["orders"] == []
    assert count("order_checkouts", w["org"]) == 0
    assert count("orders", w["foreign"]) == 0


def test_participant_authentication_and_origin(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    assert participant(w, "GET", "orders", None).status_code == 401
    assert participant(w, "GET", "orders", "v1.forged.token.value.sig").status_code == 401
    no_origin = participant(
        w,
        "POST",
        "orders",
        token,
        body={"orderId": key(), "items": [PACKAGE]},
        origin=False,
    )
    assert no_origin.status_code == 403
    wrong_origin = participant(
        w,
        "POST",
        "orders",
        token,
        body={"orderId": key(), "items": [PACKAGE]},
        headers={"Origin": "https://attacker.example.invalid"},
        origin=False,
    )
    assert wrong_origin.status_code == 403
    sql(
        "UPDATE marathon.participant_sessions SET revoked_at=now() WHERE registration_id=%s",
        (w["runner"],),
    )
    assert participant(w, "GET", "orders", token).status_code == 401
    fresh = session_for(w, w["runner"])
    sql("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (w["runner"],))
    assert order(w, fresh, [PACKAGE]).status_code == 401
    assert count("orders", w["org"]) == 0


def test_organizer_gallery_mode_authority(orders_case):
    w = orders_case
    assert call(w, "GET", "gallery-mode", actor="owner").json()["mode"] == "paid"
    for actor in ("photo", "viewer", "foreign"):
        assert mode(w, "free", actor=actor).status_code in {403, 404}
        assert call(w, "GET", "gallery-mode", actor=actor).status_code in {403, 404}
    assert mode(w, "free", event=w["foreign_event"]).status_code == 404
    assert mode(w, "bogus").status_code == 422
    assert mode(w, "prepaid", actor="admin").status_code == 200
    assert mode(w, "prepaid", actor="admin").status_code == 200
    changes = audits(w, "event.gallery_mode_changed")
    assert [c[0] for c in changes] == [{"fromMode": "paid", "toMode": "prepaid"}]
    # Billing members need an assignment to this event.
    assert mode(w, "paid", actor="billing").status_code == 403
    sql(
        """INSERT INTO marathon.event_staff_assignments
           (organization_id,event_id,membership_id,event_role) VALUES (%s,%s,%s,'viewer')""",
        (w["org"], w["event"], w["members"]["billing"]),
    )
    assert mode(w, "paid", actor="billing").json()["mode"] == "paid"


def _as_app(w, statement, params):
    with w["context"].db.tenant(w["org"]) as session:
        session.execute(text(statement), params)


def test_database_freezes_snapshotted_orders_for_the_api_login(orders_case):
    w = orders_case
    token = session_for(w, w["runner"])
    view = order(w, token, [single(w)]).json()["order"]
    participant(w, "POST", f"orders/{view['id']}/checkout", token)
    for statement in (
        "UPDATE marathon.orders SET total_minor=1 WHERE id=:id",
        "UPDATE marathon.orders SET order_reference='MP-FORGED' WHERE id=:id",
        "UPDATE marathon.order_items SET unit_price_minor=1 WHERE order_id=:id",
        "UPDATE marathon.order_snapshots SET total_minor=1 WHERE order_id=:id",
        "UPDATE marathon.order_checkouts SET started_at=now() WHERE order_id=:id",
        "DELETE FROM marathon.order_snapshots WHERE order_id=:id",
        "DELETE FROM marathon.order_checkouts WHERE order_id=:id",
        "DELETE FROM marathon.order_items WHERE order_id=:id",
        """INSERT INTO marathon.order_items(organization_id,event_id,registration_id,order_id,
           product_id,product_kind_snapshot,unit_price_minor,currency)
           SELECT organization_id,event_id,registration_id,order_id,product_id,
             'all_event_photos',2500,'USD'
           FROM marathon.order_items WHERE order_id=:id""",
    ):
        with pytest.raises(DBAPIError):
            _as_app(w, statement, {"id": view["id"]})
    again = participant(w, "GET", f"orders/{view['id']}", token).json()
    assert again == {**view, "state": "awaiting_payment"}
    # Checkout state needs a pending order.
    other = order(w, session_for(w, runner(w, "0003")), [PACKAGE]).json()["order"]
    sql("UPDATE marathon.orders SET status='cancelled' WHERE id=%s", (other["id"],))
    with pytest.raises(DBAPIError):
        _as_app(
            w,
            "INSERT INTO marathon.order_checkouts(organization_id,event_id,order_id) "
            "VALUES (:o,:e,:id)",
            {"o": w["org"], "e": w["event"], "id": other["id"]},
        )


def test_database_refuses_inconsistent_snapshots_and_ineligible_lines(orders_case):
    w = orders_case
    neighbour = runner(w, "0002")
    merchant = sql(
        "SELECT merchant_account_id FROM marathon.event_payment_settings WHERE event_id=%s",
        (w["event"],),
    )[0][0]
    product = sql(
        """SELECT id FROM marathon.photo_products WHERE event_id=%s AND active
           AND product_kind='single_photo'""",
        (w["event"],),
    )[0][0]
    order_id, line = uuid4(), uuid4()
    params = {
        "o": w["org"],
        "e": w["event"],
        "r": neighbour,
        "id": order_id,
        "m": merchant,
        "line": line,
        "p": product,
        "photo": w["photo"],
    }
    _as_app(
        w,
        """INSERT INTO marathon.orders(id,organization_id,event_id,registration_id,
           merchant_account_id,order_reference,currency,total_minor)
           VALUES (:id,:o,:e,:r,:m,'MP-'||:id,'USD',500)""",
        params,
    )
    # The neighbour has no match for the photo: the line is refused.
    with pytest.raises(DBAPIError):
        _as_app(
            w,
            """INSERT INTO marathon.order_items(id,organization_id,event_id,registration_id,
               order_id,product_id,product_kind_snapshot,photo_id,unit_price_minor,currency)
               VALUES (:line,:o,:e,:r,:id,:p,'single_photo',:photo,500,'USD')""",
            params,
        )
    # A snapshot that disagrees with the order lines is refused.
    with pytest.raises(DBAPIError):
        _as_app(
            w,
            """INSERT INTO marathon.order_snapshots(organization_id,event_id,registration_id,
               order_id,merchant_account_id,provider,provider_merchant_reference,item_ids,
               currency,total_minor,request_digest)
               SELECT :o,:e,:r,:id,:m,provider,provider_merchant_reference,ARRAY[:line]::uuid[],
                 'USD',500,sha256('x')
               FROM marathon.merchant_accounts WHERE id=:m""",
            params,
        )
    # Another tenant's context sees and writes none of it.
    with w["context"].db.tenant(w["foreign"]) as session:
        assert session.scalar(text("SELECT count(*) FROM marathon.orders")) == 0
        assert session.scalar(text("SELECT count(*) FROM marathon.order_snapshots")) == 0
        assert not session.scalar(
            text("SELECT marathon.photo_purchasable(:o,:e,:r,:photo)"),
            {**params, "r": w["runner"]},
        )
