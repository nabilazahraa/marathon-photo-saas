"""P5-003 entitled downloads, organizer sales and refunds on restricted LOGINs, real RLS,
the free test-mode payment adapter and a test-only download signer.

Covers: downloads only through short-lived signed links with live rechecks (session,
entitlement, purchasable photo, gallery open, not deleted); every download audited;
download period ends when the gallery closes; the package covers later photos; refunds
change state only on provider confirmation, full refunds revoke everything and partial
refunds only their lines; over-cap, unrelated and unpaid refunds fail; role and event
checks; sales visible only to billing staff with platform usage reported apart; no signed
link or object key in logs.
"""

import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import runner, sql
from test_orders import (
    PACKAGE,
    _as_app,
    manual_entitlement,
    order,
    participant,
    session_for,
    single,
)
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import checked_out, deliver
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api import entitlements_routes
from marathon_api.entitlements_routes import DOWNLOAD_LINK_SECONDS, install_download_signer


class FakeSigner:
    """Stands in for S3Storage.presign_get; records keys it signed."""

    def __init__(self):
        self.keys = []
        self.files = []

    def presign_get(self, key, *, expires_in, content_type, download_name):
        assert expires_in <= 300
        self.keys.append(key)
        self.files.append((content_type, download_name))
        return f"https://signed.invalid/{uuid4().hex}?expires={expires_in}"


@pytest.fixture
def ent_case(request):
    w = request.getfixturevalue("_pay_case")
    w["signer"] = FakeSigner()
    install_download_signer(w["client"].app, w["context"].config, w["signer"])
    return w


def bought(w, items=None, token=None):
    view, attempt, token = checked_out(w, items, token)
    assert deliver(w, attempt).json() == {"status": "processed"}
    return view, attempt, token


def download(w, token, photo=None, *, origin=True):
    return participant(w, "POST", f"photos/{photo or w['photo']}/download", token, origin=origin)


def live(w):
    return sql(
        """SELECT access_kind, grant_reason FROM marathon.download_entitlements
           WHERE organization_id=%s AND revoked_at IS NULL ORDER BY access_kind""",
        (w["org"],),
    )


def refund_event(w, attempt, kind="refund.succeeded", refund=None, **overrides):
    refund_id, reference, amount = sql(
        """SELECT id, provider_refund_reference, amount_minor FROM marathon.refunds
           WHERE payment_attempt_id=%s AND (%s::uuid IS NULL OR id=%s::uuid)
           ORDER BY created_at DESC LIMIT 1""",
        (attempt[0], refund, refund),
    )[0]
    fields = {
        "amount_minor": amount,
        "provider_refund_reference": reference,
        "refund_id": refund_id,
        **overrides,
    }
    return deliver(w, attempt, kind, **fields)


def test_paid_photo_downloads_through_a_short_lived_audited_link(ent_case):
    w = ent_case
    view, _, token = bought(w)
    listed = participant(w, "GET", "entitlements", token).json()
    assert listed["galleryOpen"] is True
    assert [(e["accessKind"], e["grantReason"]) for e in listed["entitlements"]] == [
        ("photo", "purchase")
    ]
    before = datetime.now(UTC)
    link = download(w, token)
    assert link.status_code == 200
    body = link.json()
    assert body["url"].startswith("https://signed.invalid/")
    expires = datetime.fromisoformat(body["expiresAt"])
    assert expires - before <= timedelta(seconds=DOWNLOAD_LINK_SECONDS + 5)
    original = sql("SELECT original_object_key FROM marathon.photos WHERE id=%s", (w["photo"],))
    assert w["signer"].keys == [original[0][0]]
    # P5-010: the link names the image type and a file name made from the photo ID only.
    assert w["signer"].files == [("image/jpeg", f"marathon-photo-{w['photo'].hex[:12]}")]
    assert sql(
        "SELECT photo_id FROM marathon.download_events WHERE organization_id=%s", (w["org"],)
    ) == [(w["photo"],)]
    audit = sql(
        "SELECT safe_metadata FROM marathon.audit_events WHERE organization_id=%s "
        "AND action='photo.download_issued'",
        (w["org"],),
    )
    assert len(audit) == 1 and "signed.invalid" not in str(audit)
    # P5-010: the type comes from the photo row (any type the schema allows), not a literal.
    sql("UPDATE marathon.photos SET mime_type='image/png' WHERE id=%s", (w["photo"],))
    assert download(w, token).status_code == 200
    assert w["signer"].files[-1] == ("image/png", f"marathon-photo-{w['photo'].hex[:12]}")
    sql("UPDATE marathon.photos SET mime_type='image/jpeg' WHERE id=%s", (w["photo"],))
    # Signing in again later: purchases are still there and download again.
    again = session_for(w, w["runner"])
    assert participant(w, "GET", "entitlements", again).json()["entitlements"]
    assert download(w, again).status_code == 200


def test_unpaid_unentitled_or_foreign_requests_get_nothing(ent_case):
    w = ent_case
    token = session_for(w, w["runner"])
    assert download(w, token).status_code == 404  # nothing bought
    checked_out(w, token=token)  # awaiting payment: still nothing
    assert download(w, token).status_code == 404
    assert download(w, token, uuid4()).status_code == 404
    neighbour = session_for(w, runner(w, "0002"))
    assert download(w, neighbour).status_code == 404
    assert download(w, token, origin=False).status_code == 403
    assert download(w, None).status_code == 401
    assert participant(w, "GET", "entitlements", None).status_code == 401
    assert w["signer"].keys == []
    assert sql(
        "SELECT count(*) FROM marathon.download_events WHERE organization_id=%s", (w["org"],)
    ) == [(0,)]


def test_no_signer_means_unavailable_and_nothing_recorded(ent_case):
    w = ent_case
    _, _, token = bought(w)
    w["client"].app.state.download_signer = None
    assert download(w, token).status_code == 503
    assert sql(
        "SELECT count(*) FROM marathon.download_events WHERE organization_id=%s", (w["org"],)
    ) == [(0,)]


def test_downloads_stop_when_the_gallery_closes(ent_case):
    w = ent_case
    _, _, token = bought(w)
    entitlement = sql(
        "SELECT id FROM marathon.download_entitlements WHERE organization_id=%s", (w["org"],)
    )[0][0]
    for status in ("archived", "review"):
        sql("UPDATE marathon.events SET status=%s WHERE id=%s", (status, w["event"]))
        # P4-002 suspends participant sessions while the gallery is closed, before the
        # download check (which would answer 409 gallery_closed) is reached.
        assert download(w, token).status_code == 401
        assert participant(w, "GET", "entitlements", token).status_code == 401
        # The database guard refuses too.
        with pytest.raises(DBAPIError, match="download requires current entitlement"):
            _as_app(
                w,
                """INSERT INTO marathon.download_events(organization_id,event_id,
                   registration_id,photo_id,entitlement_id,signed_url_expires_at)
                   VALUES (:o,:e,:r,:p,:ent, now() + interval '1 minute')""",
                {
                    "o": w["org"],
                    "e": w["event"],
                    "r": w["runner"],
                    "p": w["photo"],
                    "ent": entitlement,
                },
            )
    sql("UPDATE marathon.events SET status='published' WHERE id=%s", (w["event"],))
    assert download(w, token).status_code == 200


def test_revoked_expired_or_deleted_stops_downloads(ent_case):
    w = ent_case
    token = session_for(w, w["runner"])
    manual_entitlement(w, w["runner"], w["photo"])
    assert download(w, token).status_code == 200
    sql(
        "UPDATE marathon.download_entitlements SET valid_from=now() - interval '1 hour', "
        "valid_until=now() - interval '1 second' WHERE organization_id=%s",
        (w["org"],),
    )
    assert download(w, token).status_code == 404
    manual_entitlement(w, w["runner"])  # event_all, no expiry
    assert download(w, token).status_code == 200
    # A photo taken down (hidden) is no longer downloadable, even with the package.
    sql("UPDATE marathon.photos SET publication_status='hidden' WHERE id=%s", (w["photo"],))
    assert download(w, token).status_code == 404
    sql("UPDATE marathon.photos SET publication_status='published' WHERE id=%s", (w["photo"],))
    assert download(w, token).status_code == 200
    sql(
        "UPDATE marathon.download_entitlements SET revoked_at=now() WHERE organization_id=%s",
        (w["org"],),
    )
    assert download(w, token).status_code == 404
    assert participant(w, "GET", "entitlements", token).json()["entitlements"] == []


def test_package_covers_photos_published_after_purchase(ent_case):
    w = ent_case
    sql("UPDATE marathon.photos SET publication_status='review' WHERE id=%s", (w["photo"],))
    token = session_for(w, w["runner"])
    bought(w, [PACKAGE], token)
    assert download(w, token).status_code == 404  # not published yet
    sql("UPDATE marathon.photos SET publication_status='published' WHERE id=%s", (w["photo"],))
    assert download(w, token).status_code == 200


def test_full_refund_changes_state_only_on_provider_confirmation(ent_case):
    w = ent_case
    view, attempt, token = bought(w)
    requested = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert requested.status_code == 201
    assert requested.json()["status"] == "pending" and requested.json()["amountMinor"] == "500"
    # Requested only: the order stays paid and the photo still downloads.
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("paid",)]
    assert download(w, token).status_code == 200
    assert refund_event(w, attempt).json() == {"status": "processed"}
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("refunded",)]
    assert live(w) == []
    assert download(w, token).status_code == 404
    # A repeat of the confirmation has no further effect.
    assert refund_event(w, attempt).json()["status"] == "processed"
    again = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert again.status_code == 409 and again.json()["reason"] == "order_not_refundable"


def test_partial_refund_revokes_only_its_lines(ent_case):
    w = ent_case
    view, attempt, token = bought(w, [single(w), PACKAGE])
    lines = {item["productKind"]: item["id"] for item in view["items"]}
    assert len(live(w)) == 2
    requested = call(
        w,
        "POST",
        f"orders/{view['id']}/refunds",
        actor="owner",
        body={"orderItemIds": [lines["all_event_photos"]]},
    )
    assert requested.status_code == 201 and requested.json()["amountMinor"] == "2500"
    assert refund_event(w, attempt).json() == {"status": "processed"}
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [
        ("partially_refunded",)
    ]
    assert live(w) == [("photo", "purchase")]
    assert download(w, token).status_code == 200
    # The refunded line cannot be refunded again; the rest can.
    twice = call(
        w,
        "POST",
        f"orders/{view['id']}/refunds",
        actor="owner",
        body={"orderItemIds": [lines["all_event_photos"]]},
    )
    assert twice.status_code == 409 and twice.json()["reason"] == "nothing_to_refund"
    rest = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert rest.status_code == 201 and rest.json()["amountMinor"] == "500"
    assert refund_event(w, attempt).json() == {"status": "processed"}
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("refunded",)]
    assert live(w) == []


def test_mismatched_refund_webhooks_change_nothing(ent_case):
    w = ent_case
    view, attempt, token = bought(w)
    requested = call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={})
    assert requested.status_code == 201
    refund = requested.json()["id"]
    for overrides in (
        {"amount_minor": 499},
        {"provider_refund_reference": "re_unknown"},
        {"refund_id": uuid4()},
        {"currency": "EUR"},
    ):
        assert refund_event(w, attempt, **overrides).json() == {"status": "rejected"}
    assert sql("SELECT status FROM marathon.refunds WHERE id=%s", (refund,)) == [("pending",)]
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("paid",)]
    assert live(w) == [("photo", "purchase")]
    assert download(w, token).status_code == 200
    assert refund_event(w, attempt).json() == {"status": "processed"}
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("refunded",)]


def test_failed_unrelated_unpaid_and_unauthorized_refunds(ent_case):
    w = ent_case
    view, attempt, token = bought(w)
    assert (
        call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={}).status_code == 201
    )
    assert refund_event(w, attempt, "refund.failed").json() == {"status": "processed"}
    assert sql("SELECT status FROM marathon.orders WHERE id=%s", (view["id"],)) == [("paid",)]
    assert live(w) == [("photo", "purchase")]
    # After a failed refund the line can be refunded again.
    assert (
        call(w, "POST", f"orders/{view['id']}/refunds", actor="owner", body={}).status_code == 201
    )
    # Another order's line.
    other, _, _ = bought(w, [PACKAGE], token)
    foreign_line = other["items"][0]["id"]
    unrelated = call(
        w,
        "POST",
        f"orders/{view['id']}/refunds",
        actor="owner",
        body={"orderItemIds": [foreign_line]},
    )
    assert unrelated.status_code == 409 and unrelated.json()["reason"] == "nothing_to_refund"
    # An order that was never paid has no captured payment to refund.
    pending_id = order(w, session_for(w, runner(w, "0003")), [PACKAGE]).json()["order"]["id"]
    assert (
        call(w, "POST", f"orders/{pending_id}/refunds", actor="owner", body={}).status_code == 404
    )
    # Photographers and other events see nothing.
    assert call(w, "POST", f"orders/{other['id']}/refunds", body={}).status_code in (403, 404)
    assert call(w, "GET", "orders").status_code in (403, 404)
    assert (
        call(
            w, "POST", f"orders/{other['id']}/refunds", actor="owner", body={}, event=w["other"]
        ).status_code
        == 404
    )
    assert call(w, "GET", "orders", actor="owner", event=w["foreign_event"]).status_code == 404


def test_sales_show_orders_refunds_and_platform_usage_apart(ent_case, monkeypatch):
    w = ent_case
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
    checked_out(w, [PACKAGE], session_for(w, runner(w, "0002")))
    sales = call(w, "GET", "orders", actor="owner")
    assert sales.status_code == 200
    body = sales.json()
    assert body["totals"] == [
        {
            "currency": "USD",
            "paidOrders": 1,
            "grossMinor": "3000",
            "refundedMinor": "500",
            "netMinor": "2500",
        }
    ]
    assert len(body["orders"]) == 2
    paid = next(o for o in body["orders"] if o["id"] == view["id"])
    assert paid["status"] == "partially_refunded" and paid["refundedMinor"] == "500"
    assert paid["refunds"][0]["orderItemIds"] == [lines["single_photo"]]
    assert sorted((line["productKind"], line["refunded"]) for line in paid["lines"]) == [
        ("all_event_photos", False),
        ("single_photo", True),
    ]
    assert paid["bibNumber"] == "0001"
    assert body["platformUsage"] == {
        "acceptedPhotos": sql(
            "SELECT coalesce(sum(photo_delta),0) FROM marathon.photo_usage_events "
            "WHERE event_id=%s",
            (w["event"],),
        )[0][0]
    }
    assert "acct_" not in sales.text
    assert body["ordersTruncated"] is False
    # Totals cover every order even when the list is cut short.
    monkeypatch.setattr(entitlements_routes, "SALES_ORDER_LIMIT", 1)
    short = call(w, "GET", "orders", actor="owner").json()
    assert len(short["orders"]) == 1 and short["ordersTruncated"] is True
    assert short["totals"] == body["totals"]


def test_database_refund_line_guard(ent_case):
    w = ent_case
    view, attempt, _ = bought(w, [single(w), PACKAGE])
    other, _, _ = bought(w, [PACKAGE], session_for(w, runner(w, "0002")))
    lines = {item["productKind"]: item["id"] for item in view["items"]}
    item, package_line = lines["single_photo"], lines["all_event_photos"]
    first = call(
        w,
        "POST",
        f"orders/{view['id']}/refunds",
        actor="owner",
        body={"orderItemIds": [item]},
    ).json()["id"]
    second = uuid4()
    _as_app(
        w,
        """INSERT INTO marathon.refunds(id, organization_id, event_id, order_id,
           payment_attempt_id, provider_refund_reference, amount_minor, status)
           VALUES (:id, :o, :e, :order, :a, :ref, 500, 'pending')""",
        {
            "id": second,
            "o": w["org"],
            "e": w["event"],
            "order": view["id"],
            "a": attempt[0],
            "ref": f"re_{uuid4().hex}",
        },
    )

    def add(refund, line, amount):
        _as_app(
            w,
            """INSERT INTO marathon.refund_lines(organization_id,event_id,refund_id,
               order_id,order_item_id,amount_minor) VALUES (:o,:e,:r,:order,:item,:a)""",
            {
                "o": w["org"],
                "e": w["event"],
                "r": refund,
                "order": view["id"],
                "item": line,
                "a": amount,
            },
        )

    for refund, line, amount, message in (
        (second, other["items"][0]["id"], 2500, "refund line must be a line of the refunded"),
        (second, item, 1, "refund line must be a line of the refunded order"),
        (first, item, 500, "duplicate key"),
        # The guard's main rule: a line already in another live refund.
        (second, item, 500, "order line is already refunded"),
    ):
        with pytest.raises(DBAPIError, match=message):
            add(refund, line, amount)
    # Once the first refund fails, its line may join another open refund.
    assert refund_event(w, attempt, "refund.failed", first).json() == {"status": "processed"}
    add(second, item, 500)
    # A closed (failed or succeeded) refund takes no new lines.
    with pytest.raises(DBAPIError, match="only to an open refund"):
        add(first, package_line, 2500)


def test_signed_links_and_keys_never_reach_logs(ent_case, caplog):
    w = ent_case
    caplog.set_level(logging.DEBUG)
    _, _, token = bought(w)
    link = download(w, token).json()["url"]
    key = w["signer"].keys[0]
    server_logs = "\n".join(
        record.getMessage() for record in caplog.records if not record.name.startswith("httpx")
    )
    assert server_logs and link not in server_logs and key not in server_logs


def test_hosted_download_signs_through_the_event_scoped_download_role(ent_case, monkeypatch):
    """No injected signer: the S3 storage signs with a download-role session narrowed to the
    runner's own event. Offline client; no AWS call."""
    import boto3
    from botocore.config import Config

    from marathon_api import aws_clients

    w = ent_case
    _, _, token = bought(w)
    w["client"].app.state.download_signer = None
    config = w["context"].config
    for name, value in {
        "object_storage_backend": "s3",
        "originals_bucket": "synthetic-originals",
        "previews_bucket": "synthetic-previews",
        "download_role_arn": (
            "arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-Download"
        ),
    }.items():
        monkeypatch.setattr(config, name, value)
    sessions = []

    def offline_session(role, region, policy, session_name):
        sessions.append((role, policy, session_name))
        return boto3.client(
            "s3",
            region_name=region,
            aws_access_key_id="AKIASYNTHETICEXAMPLE",
            aws_secret_access_key="synthetic-secret",
            config=Config(signature_version="s3v4"),
        )

    aws_clients._assumed_download_client.cache_clear()
    monkeypatch.setattr(aws_clients, "_assumed_s3_client", offline_session)
    try:
        link = download(w, token)
    finally:
        aws_clients._assumed_download_client.cache_clear()
    assert link.status_code == 200
    key = sql("SELECT original_object_key FROM marathon.photos WHERE id=%s", (w["photo"],))[0][0]
    url = link.json()["url"]
    assert url.startswith(f"https://synthetic-originals.s3.amazonaws.com/{key}?")
    assert f"X-Amz-Expires={DOWNLOAD_LINK_SECONDS}" in url
    assert [(s[0].rsplit("/", 1)[1], s[2]) for s in sessions] == [
        ("MarathonPhotoDev-Download", "marathon-download")
    ]
    assert f"originals/{w['org']}/{w['event']}/*" in sessions[0][1]
    # Without the role the hosted stack answers 503 and records nothing more.
    monkeypatch.setattr(config, "download_role_arn", "")
    assert download(w, token).status_code == 503
    assert sql(
        "SELECT count(*) FROM marathon.download_events WHERE organization_id=%s", (w["org"],)
    ) == [(1,)]


def test_a_failed_download_role_session_answers_503_and_records_nothing(ent_case, monkeypatch):
    """STS refusing the download role (or any storage setup failure) is a generic 503 with no
    download event or audit row. Offline; no AWS call."""
    from marathon_api import aws_clients
    from marathon_api.storage import StorageError

    w = ent_case
    _, _, token = bought(w)
    w["client"].app.state.download_signer = None
    config = w["context"].config
    for name, value in {
        "object_storage_backend": "s3",
        "originals_bucket": "synthetic-originals",
        "previews_bucket": "synthetic-previews",
        "download_role_arn": (
            "arn:aws:iam::000000000000:role/marathon-photo/dev/MarathonPhotoDev-Download"
        ),
    }.items():
        monkeypatch.setattr(config, name, value)

    def refused(*args, **kwargs):
        raise StorageError()

    aws_clients._assumed_download_client.cache_clear()
    monkeypatch.setattr(aws_clients, "_assumed_s3_client", refused)
    try:
        failed = download(w, token)
    finally:
        aws_clients._assumed_download_client.cache_clear()
    assert failed.status_code == 503
    assert "synthetic" not in failed.text and "originals/" not in failed.text
    assert sql(
        "SELECT count(*) FROM marathon.download_events WHERE organization_id=%s", (w["org"],)
    ) == [(0,)]
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE organization_id=%s "
        "AND action='photo.download_issued'",
        (w["org"],),
    ) == [(0,)]
