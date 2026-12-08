"""P5-005 platform collection and organizer payouts on restricted LOGINs, real RLS and the
free test-mode payment adapter.

Covers: turning selling on creates one platform collection account per organization and
payments then land there through the verified webhook; currency and role checks; the
organizer balance (paid sales minus succeeded refunds minus payouts); payouts recorded only
by platform admins, never above the balance, audited without the transfer reference;
tenant isolation of balances and payouts.
"""

from datetime import date, timedelta

import pytest
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_entitlements import bought, download, refund_event
from test_entitlements import ent_case as _ent_case  # noqa: F401
from test_orders import PACKAGE, order, session_for, single
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.payment_webhook_routes import issue_webhook_endpoint


@pytest.fixture
def payouts_case(request):
    w = request.getfixturevalue("_ent_case")
    w["admin"] = w["users"]["viewer"]
    sql("INSERT INTO marathon.platform_admins(user_id) VALUES(%s)", (w["admin"],))
    yield w
    # Disposable synthetic data only; release references before the inherited teardown.
    sql(
        "DELETE FROM marathon.organizer_payouts WHERE organization_id = ANY(%s::uuid[])",
        ([w["org"], w["foreign"]],),
    )
    sql("DELETE FROM marathon.platform_audit_events WHERE actor_user_id=%s", (w["admin"],))
    sql("DELETE FROM marathon.platform_admins WHERE user_id=%s", (w["admin"],))


def auth(actor):
    return {"Authorization": f"Bearer {actor}"}


def payments(w, body=None, actor="owner", event=None):
    method = "GET" if body is None else "PUT"
    return call(w, method, "payments", actor=actor, event=event, body=body)


def org_payouts(w, actor="owner", org=None):
    return w["client"].get(
        f"/v1/organizer/organizations/{org or w['org']}/payouts", headers=auth(actor)
    )


def admin_payouts(w, org=None, actor="viewer"):
    return w["client"].get(
        f"/v1/admin/organizations/{org or w['org']}/payouts", headers=auth(actor)
    )


def pay_out(
    w, amount, *, currency="USD", paid_on=None, reference="TRX-0001", actor="viewer", org=None
):
    return w["client"].post(
        f"/v1/admin/organizations/{org or w['org']}/payouts",
        headers=auth(actor),
        json={
            "currency": currency,
            "amountMinor": amount,
            "paidOn": str(paid_on or date.today()),
            "transferReference": reference,
        },
    )


def collect(w):
    """Turn selling on: the event's payments now land in the platform collection account."""
    assert payments(w, {"enabled": True, "currency": "USD"}).status_code == 200
    w["merchant"], w["merchant_ref"] = sql(
        "SELECT id, provider_merchant_reference FROM marathon.merchant_accounts "
        "WHERE organization_id=%s AND provider_merchant_reference=%s",
        (w["org"], f"platform:{w['org']}"),
    )[0]
    w["locator"] = issue_webhook_endpoint(w["context"], w["org"], w["merchant"], "test")


def balance(response, currency="USD"):
    found = [b for b in response.json()["balances"] if b["currency"] == currency]
    return found[0] if found else None


def test_selling_collects_into_one_platform_account(payouts_case):
    w = payouts_case
    off = payments(w, {"enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert off.json()["collectedBy"] == "platform"
    refused = order(w, session_for(w, w["runner"]), [single(w)])
    assert refused.status_code == 409 and refused.json()["reason"] == "payments_not_ready"
    # Active prices are in USD, so another currency could never be bought.
    mismatch = payments(w, {"enabled": True, "currency": "PKR"})
    assert mismatch.status_code == 409 and mismatch.json()["reason"] == "currency_mismatch"
    on = payments(w, {"enabled": True, "currency": "USD"})
    assert on.status_code == 200
    assert on.json() | {"eventId": None} == {
        "eventId": None,
        "enabled": True,
        "currency": "USD",
        "collectedBy": "platform",
        "providerReady": True,
    }
    assert payments(w, {"enabled": True, "currency": "USD"}).status_code == 200
    accounts = sql(
        """SELECT id, provider, status FROM marathon.merchant_accounts
           WHERE organization_id=%s AND provider_merchant_reference=%s""",
        (w["org"], f"platform:{w['org']}"),
    )
    assert len(accounts) == 1 and accounts[0][1:] == ("test", "verified")
    collection = accounts[0][0]
    assert sql(
        "SELECT merchant_account_id, status FROM marathon.event_payment_settings "
        "WHERE organization_id=%s AND event_id=%s",
        (w["org"], w["event"]),
    ) == [(collection, "verified")]
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE organization_id=%s "
        "AND action='event.payments_changed'",
        (w["org"],),
    ) == [(3,)]
    # A runner's payment now lands in the platform collection account.
    w["merchant"], w["merchant_ref"] = collection, f"platform:{w['org']}"
    w["locator"] = issue_webhook_endpoint(w["context"], w["org"], collection, "test")
    view, _, token = bought(w)
    assert sql(
        "SELECT status, merchant_account_id FROM marathon.orders WHERE id=%s", (view["id"],)
    ) == [("paid", collection)]
    assert download(w, token).status_code == 200


def test_selling_needs_billing_authority_and_a_provider(payouts_case):
    w = payouts_case
    for actor in ("photo", "viewer", "foreign"):
        assert payments(w, actor=actor).status_code in {403, 404}
        assert payments(w, {"enabled": False}, actor=actor).status_code in {403, 404}
    assert payments(w, {"enabled": False}, event=w["foreign_event"]).status_code == 404
    # Billing members need an assignment to this event.
    assert payments(w, {"enabled": False}, actor="billing").status_code == 403
    assert payments(w, {"enabled": True, "currency": "usd"}).status_code == 422
    w["client"].app.state.payment_adapter = None
    assert payments(w).json()["providerReady"] is False
    no_provider = payments(w, {"enabled": True, "currency": "USD"})
    assert no_provider.status_code == 409 and no_provider.json()["reason"] == "payments_not_ready"


def test_balance_counts_paid_sales_refunds_and_payouts(payouts_case):
    w = payouts_case
    assert org_payouts(w).json() == {"organizationId": str(w["org"]), "balances": [], "payouts": []}
    collect(w)
    view, attempt, _ = bought(w, [single(w), PACKAGE])
    lines = {item["productKind"]: item["id"] for item in view["items"]}
    refund = call(
        w,
        "POST",
        f"orders/{view['id']}/refunds",
        actor="owner",
        body={"orderItemIds": [lines["single_photo"]]},
    )
    assert refund.status_code == 201
    # A pending refund does not reduce the balance, but it cannot be paid out.
    pending = balance(org_payouts(w))
    assert pending["refundedMinor"] == "0" and pending["pendingRefundMinor"] == "500"
    assert pay_out(w, 2501).status_code == 409
    assert refund_event(w, attempt).json() == {"status": "processed"}
    expected = {
        "currency": "USD",
        "salesMinor": "3000",
        "refundedMinor": "500",
        "paidOutMinor": "0",
        "balanceMinor": "2500",
        "pendingRefundMinor": "0",
    }
    assert balance(org_payouts(w)) == expected
    assert balance(admin_payouts(w)) == expected

    recorded = pay_out(w, 1000, reference="  TRX-0001  ")
    assert recorded.status_code == 201
    payout = recorded.json()
    assert payout["amountMinor"] == "1000" and payout["transferReference"] == "TRX-0001"
    after = org_payouts(w).json()
    assert balance(org_payouts(w))["balanceMinor"] == "1500"
    assert [p["id"] for p in after["payouts"]] == [payout["id"]]
    assert admin_payouts(w).json()["payouts"][0]["id"] == payout["id"]
    # Never above the balance, never in a currency with no balance.
    over = pay_out(w, 1501)
    assert over.status_code == 409
    assert pay_out(w, 1, currency="PKR").status_code == 409
    assert pay_out(w, 1500).status_code == 201
    assert balance(org_payouts(w))["balanceMinor"] == "0"
    assert pay_out(w, 1).status_code == 409
    # Audited without the transfer reference.
    audit = sql(
        "SELECT safe_metadata FROM marathon.platform_audit_events "
        "WHERE actor_user_id=%s AND action='organizer.payout_recorded' ORDER BY occurred_at",
        (w["admin"],),
    )
    assert len(audit) == 2 and "TRX" not in str(audit)
    assert audit[0][0]["amount_minor"] == 1000


def test_payout_input_and_admin_authority(payouts_case):
    w = payouts_case
    collect(w)
    bought(w)
    assert pay_out(w, 0).status_code == 422
    assert pay_out(w, 100, reference="").status_code == 422
    assert pay_out(w, 100, reference="x" * 121).status_code == 422
    assert pay_out(w, 100, currency="usd").status_code == 422
    assert pay_out(w, 100, paid_on=date.today() + timedelta(days=10)).status_code == 422
    # Organization owners are not platform admins.
    assert pay_out(w, 100, actor="owner").status_code == 403
    assert admin_payouts(w, actor="owner").status_code == 403
    assert pay_out(w, 100, org="00000000-0000-4000-8000-000000000000").status_code == 404
    assert sql(
        "SELECT count(*) FROM marathon.organizer_payouts WHERE organization_id=%s", (w["org"],)
    ) == [(0,)]


def test_balances_and_payouts_stay_in_their_organization(payouts_case):
    w = payouts_case
    collect(w)
    bought(w)
    assert pay_out(w, 200).status_code == 201
    # The foreign organization has no sales, so nothing to pay out and nothing visible.
    assert admin_payouts(w, org=w["foreign"]).json()["balances"] == []
    assert pay_out(w, 1, org=w["foreign"]).status_code == 409
    # Staff of another organization, and roles without money access, see nothing here.
    assert org_payouts(w, actor="foreign").status_code in {403, 404}
    for actor in ("photo", "viewer"):
        assert org_payouts(w, actor=actor).status_code == 403
    assert org_payouts(w, actor="billing").status_code == 200
    assert org_payouts(w, actor="admin").status_code == 200


def test_only_money_collected_by_the_platform_counts(payouts_case):
    w = payouts_case
    # Paid into the organizer's own (pre-P5-005) merchant account: never owed by us.
    bought(w)
    assert org_payouts(w).json()["balances"] == []
    assert pay_out(w, 1).status_code == 409
    collect(w)
    bought(w, [PACKAGE])
    assert balance(org_payouts(w))["salesMinor"] == "2500"
