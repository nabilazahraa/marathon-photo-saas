"""Phase 2 acceptance (P2-018): two-tenant negative tests across every new route.

Each tenant's owner attacks the other tenant's real resources (events, races, checkpoints,
import batches, memberships) on every Phase 2 organizer and platform-admin route. Requests
carry valid bodies, so a refusal comes from authorization rather than validation. The test
then proves that nothing changed by fingerprinting every table those routes can write.
"""

import os
from dataclasses import dataclass
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, ORG_A, ORG_B, REG_A, TestVerifier
from fastapi.testclient import TestClient
from test_events import PNG
from test_upload_workflow import PART, PARTS

from marathon_api.main import create_app

OWNER_A_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000001")
OWNER_B_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000002")
PHOTOGRAPHER_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000003")
CSV = b"bib,email,status\nM-1,matrix@example.invalid,active\n"

# Tables any Phase 2 route can write. A refused request must leave all of them unchanged.
WRITABLE = [
    "face_enrollment_clearances",
    "face_enrollments",
    "face_search_requests",
    "participant_consent_events",
    "photos",
    "organizations",
    "organization_memberships",
    "app_users",
    "events",
    "event_races",
    "event_checkpoints",
    "event_staff_assignments",
    "registrations",
    "registration_import_batches",
    "registration_import_rows",
    "photo_products",
    "event_gallery_settings",
    "event_fee_contracts",
    "audit_events",
    "platform_audit_events",
    "event_upload_windows",
    "photo_upload_batches",
    "photo_upload_sessions",
    "photo_registration_matches",
    "photo_match_reviews",
    "detected_bibs",
    "photo_match_evidence",
    "photo_match_validity_events",
    "bib_rematch_state",
    "bib_rematch_pages",
    "job_publications",
    "photo_bib_evaluations",
    "upload_cleanup_jobs",
    "photo_deletions",
    "event_ai_configs",
    "event_face_attestations",
    "photo_emails",
    "photo_email_stops",
    "photo_email_settings",
]

# Routes that take no tenant-owned identifier, so there is nothing to attack across tenants.
# P5-012: the payment simulation's next-refund switch is platform-admin only and names no
# organization (tests/test_payfast_simulation.py covers who may use it).
# P6-014: the staff viewer answers only about the caller (tests/test_staff_viewer_p6_014.py).
NOT_TENANT_SCOPED = {
    ("GET", "/v1/organizer/organizations"),
    ("GET", "/v1/organizer/viewer"),
    ("GET", "/v1/admin/payment-simulator/next-refund"),
    ("PUT", "/v1/admin/payment-simulator/next-refund"),
}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


def fingerprint():
    return {
        table: sql(
            f"SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) "
            f"FROM marathon.{table} t"
        )[0]
        for table in WRITABLE
    }


def auth(token, **extra):
    return {"Authorization": f"Bearer {token}", **extra}


@dataclass(frozen=True)
class Tenant:
    org: UUID
    event: UUID
    owner_token: str
    owner_membership: UUID
    race: str
    checkpoint: str
    batch: str


@pytest.fixture
def matrix_client(settings, seeded, tmp_path):
    before_audit = [row[0] for row in sql("SELECT id FROM marathon.audit_events")]
    app = create_app(
        settings.model_copy(update={"branding_storage_dir": str(tmp_path)}),
        verifier=TestVerifier(),
    )
    with TestClient(app, base_url="https://testserver") as client:
        yield client
    sql("DELETE FROM marathon.registration_import_rows")
    sql("DELETE FROM marathon.registration_import_batches")
    sql("DELETE FROM marathon.event_checkpoints")
    sql("DELETE FROM marathon.event_races")
    sql("DELETE FROM marathon.audit_events WHERE NOT (id = ANY(%s::uuid[]))", (before_audit,))


def build_tenant(client, org, event, token, membership):
    race = client.post(
        f"/v1/organizer/events/{event}/races",
        json={"code": f"m{uuid4().hex[:6]}", "name": "Matrix race"},
        headers=auth(token),
    )
    assert race.status_code == 201, race.status_code
    checkpoint = client.post(
        f"/v1/organizer/events/{event}/races/{race.json()['id']}/checkpoints",
        json={"name": "Matrix checkpoint"},
        headers=auth(token),
    )
    assert checkpoint.status_code == 201, checkpoint.status_code
    batch = client.post(
        f"/v1/organizer/events/{event}/registrations/imports",
        content=CSV,
        headers=auth(token, **{"Content-Type": "text/csv"}),
    )
    assert batch.status_code == 201 and batch.json()["status"] == "uploaded"
    return Tenant(
        org,
        event,
        token,
        membership,
        race.json()["id"],
        checkpoint.json()["id"],
        batch.json()["id"],
    )


def attacks(victim: Tenant):
    """(method, route template, concrete path, request kwargs, expected status)."""
    e = f"/v1/organizer/events/{victim.event}"
    o = f"/v1/organizer/organizations/{victim.org}"
    a = f"/v1/admin/organizations/{victim.org}"
    imports = f"{e}/registrations/imports"
    et = "/v1/organizer/events/{event_id}"
    ot = "/v1/organizer/organizations/{organization_id}"
    at = "/v1/admin/organizations/{organization_id}"
    new_event = {
        "id": str(uuid4()),
        "organizationId": str(victim.org),
        "name": "Hijack",
        "slug": f"hijack-{uuid4().hex[:6]}",
    }
    contract = {
        "participantTierLimit": 100,
        "registeredParticipantCount": 10,
        "fixedFeeMinor": 1000,
        "includedUniquePhotoCount": 100,
        "perExtraPhotoMinor": 10,
        "currency": "PKR",
    }
    png = {"content": PNG, "extra": {"Content-Type": "image/png"}}
    csv = {"content": CSV, "extra": {"Content-Type": "text/csv"}}
    return [
        # Organizer event workspace (P2-009) and Phase 1 event routes.
        (
            "GET",
            "/v1/organizer/events",
            "/v1/organizer/events",
            {"params": {"organizationId": str(victim.org)}},
            403,
        ),
        ("POST", "/v1/organizer/events", "/v1/organizer/events", {"json": new_event}, 403),
        ("GET", et, e, {}, 404),
        ("PATCH", et, e, {"json": {"name": "Hijacked"}}, 404),
        ("POST", f"{et}/status", f"{e}/status", {"json": {"status": "archived"}}, 404),
        ("PUT", f"{et}/branding/{{kind}}", f"{e}/branding/logo", png, 404),
        ("GET", f"{et}/branding/{{kind}}", f"{e}/branding/logo", {}, 404),
        ("DELETE", f"{et}/branding/{{kind}}", f"{e}/branding/logo", {}, 404),
        ("GET", f"{et}/races", f"{e}/races", {}, 404),
        ("POST", f"{et}/races", f"{e}/races", {"json": {"code": "hijack", "name": "H"}}, 404),
        (
            "PATCH",
            f"{et}/races/{{race_id}}",
            f"{e}/races/{victim.race}",
            {"json": {"name": "H"}},
            404,
        ),
        (
            "POST",
            f"{et}/races/{{race_id}}/checkpoints",
            f"{e}/races/{victim.race}/checkpoints",
            {"json": {"name": "H"}},
            404,
        ),
        (
            "PATCH",
            f"{et}/checkpoints/{{checkpoint_id}}",
            f"{e}/checkpoints/{victim.checkpoint}",
            {"json": {"name": "H"}},
            404,
        ),
        ("GET", f"{et}/pipeline-progress", f"{e}/pipeline-progress", {}, 404),
        (
            "GET",
            f"{et}/upload-batches/{{batch_id}}/progress",
            f"{e}/upload-batches/{victim.batch}/progress",
            {},
            404,
        ),
        ("GET", f"{et}/orders", f"{e}/orders", {}, 404),
        ("GET", f"{et}/matches", f"{e}/matches", {}, 404),
        ("GET", f"{et}/match-runners", f"{e}/match-runners", {}, 404),
        ("GET", f"{et}/photos", f"{e}/photos", {}, 404),
        (
            "PATCH",
            f"{et}/photos/{{photo_id}}",
            f"{e}/photos/{victim.batch}",
            {"json": {"publicationStatus": "review"}},
            404,
        ),
        ("DELETE", f"{et}/photos/{{photo_id}}", f"{e}/photos/{victim.batch}", {}, 404),
        (
            "POST",
            f"{et}/photos/deletions",
            f"{e}/photos/deletions",
            {"json": {"photoIds": [victim.batch]}},
            404,
        ),
        (
            "PATCH",
            f"{et}/photos/publication",
            f"{e}/photos/publication",
            {"json": {"publicationStatus": "review", "photoIds": [victim.batch]}},
            404,
        ),
        (
            "GET",
            f"{et}/matches/{{match_id}}/history",
            f"{e}/matches/{victim.batch}/history",
            {},
            404,
        ),
        *[
            (
                "POST",
                f"{et}/matches/{{match_id}}/{action}",
                f"{e}/matches/{victim.batch}/{action}",
                {
                    "json": {
                        "expectedDecision": "candidate",
                        "reason": "Scope check",
                        "reviewToken": "0" * 64,
                    }
                },
                404,
            )
            for action in ("approve", "reject", "reset")
        ],
        (
            "POST",
            f"{et}/matches/manual",
            f"{e}/matches/manual",
            {
                "json": {
                    "photoId": victim.batch,
                    "registrationId": victim.batch,
                    "reason": "Scope check",
                }
            },
            404,
        ),
        (
            "GET",
            f"{et}/detected-bibs/{{detected_bib_id}}",
            f"{e}/detected-bibs/{victim.batch}",
            {},
            404,
        ),
        (
            "POST",
            f"{et}/detected-bibs/{{detected_bib_id}}/correction",
            f"{e}/detected-bibs/{victim.batch}/correction",
            {
                "json": {
                    "registrationId": victim.batch,
                    "correctedBibNumber": "0002",
                    "expectedCorrectedBibNumber": None,
                    "reason": "Scope check",
                    "correctionToken": "0" * 64,
                }
            },
            404,
        ),
        (
            "POST",
            f"{et}/upload-batches",
            f"{e}/upload-batches",
            {"json": {"batchId": str(uuid4())}},
            404,
        ),
        ("GET", f"{et}/upload-window", f"{e}/upload-window", {}, 404),
        ("PUT", f"{et}/upload-window", f"{e}/upload-window", {"json": {"isOpen": True}}, 404),
        ("GET", f"{et}/upload-batches/{{batch_id}}", f"{e}/upload-batches/{victim.batch}", {}, 404),
        # P3-010 sealing must also reject foreign scope without mutation.
        (
            "POST",
            f"{et}/upload-batches/{{batch_id}}/complete",
            f"{e}/upload-batches/{victim.batch}/complete",
            {},
            404,
        ),
        (
            "POST",
            f"{et}/upload-batches/{{batch_id}}/sessions",
            f"{e}/upload-batches/{victim.batch}/sessions",
            {"json": {"uploadId": str(uuid4())}},
            404,
        ),
        ("GET", f"{et}/uploads/{{upload_id}}", f"{e}/uploads/{victim.batch}", {}, 404),
        (
            "POST",
            f"{et}/uploads/{{upload_id}}/parts",
            f"{e}/uploads/{victim.batch}/parts",
            {"json": {"partNumber": 1, **PART}},
            404,
        ),
        (
            "POST",
            f"{et}/uploads/{{upload_id}}/complete",
            f"{e}/uploads/{victim.batch}/complete",
            {"json": PARTS},
            404,
        ),
        ("POST", f"{et}/uploads/{{upload_id}}/abort", f"{e}/uploads/{victim.batch}/abort", {}, 404),
        # P3-008 derivative URL requests must reject foreign event scope before signing.
        (
            "GET",
            f"{et}/photos/{{photo_id}}/variants/{{variant_kind}}/url",
            f"{e}/photos/{victim.batch}/variants/watermarked_preview/url",
            {},
            404,
        ),
        # P6-014 batched thumbnail URLs: the same foreign event scope refusal before signing.
        (
            "POST",
            f"{et}/photos/thumbnail-urls",
            f"{e}/photos/thumbnail-urls",
            {"json": {"photoIds": [victim.batch]}},
            404,
        ),
        # Roster (P2-010).
        ("POST", f"{et}/registrations/imports", imports, csv, 404),
        ("GET", f"{et}/registrations/imports/{{import_id}}", f"{imports}/{victim.batch}", {}, 404),
        (
            "POST",
            f"{et}/registrations/imports/{{import_id}}/commit",
            f"{imports}/{victim.batch}/commit",
            {},
            404,
        ),
        (
            "POST",
            f"{et}/registrations/imports/{{import_id}}/discard",
            f"{imports}/{victim.batch}/discard",
            {},
            404,
        ),
        ("GET", f"{et}/registrations", f"{e}/registrations", {}, 404),
        # Add a runner by hand (P4-009).
        (
            "POST",
            f"{et}/registrations",
            f"{e}/registrations",
            {"json": {"bibNumber": "9901", "email": "matrix@example.invalid"}},
            404,
        ),
        # Pricing and usage (P2-011).
        ("GET", f"{et}/pricing", f"{e}/pricing", {}, 404),
        (
            "PUT",
            f"{et}/pricing",
            f"{e}/pricing",
            {"json": {"singlePhoto": {"priceMinor": 100, "currency": "PKR"}}},
            404,
        ),
        ("GET", f"{et}/usage", f"{e}/usage", {}, 404),
        # Gallery mode (P5-001).
        ("GET", f"{et}/gallery-mode", f"{e}/gallery-mode", {}, 404),
        ("PUT", f"{et}/gallery-mode", f"{e}/gallery-mode", {"json": {"mode": "free"}}, 404),
        # Roster email correction (P4-004): a real registration of the victim's event.
        (
            "PUT",
            f"{et}/registrations/{{registration_id}}/email",
            f"{e}/registrations/{REG_A if victim.event == EVENT_A else uuid4()}/email",
            {"json": {"email": "matrix@example.invalid"}},
            404,
        ),
        # Refunds (P5-003); sales (GET orders) are covered above.
        (
            "POST",
            et + "/orders/{order_id}/refunds",
            f"{e}/orders/{uuid4()}/refunds",
            {"json": {}},
            404,
        ),
        # Coupons (P5-013).
        ("GET", f"{et}/coupons", f"{e}/coupons", {}, 404),
        (
            "POST",
            f"{et}/coupons",
            f"{e}/coupons",
            {
                "json": {
                    "name": "Hijack",
                    "percentOff": 100,
                    "appliesTo": "any",
                    "kind": "shared",
                    "code": "HIJACK100",
                }
            },
            404,
        ),
        (
            "PUT",
            et + "/coupons/{coupon_id}",
            f"{e}/coupons/{uuid4()}",
            {"json": {"active": True}},
            404,
        ),
        ("GET", et + "/coupons/{coupon_id}/codes", f"{e}/coupons/{uuid4()}/codes", {}, 404),
        # Sales insights and orders (P5-014).
        ("GET", f"{et}/sales/summary", f"{e}/sales/summary", {}, 404),
        ("GET", f"{et}/sales/orders", f"{e}/sales/orders", {}, 404),
        ("GET", et + "/sales/orders/{order_id}", f"{e}/sales/orders/{uuid4()}", {}, 404),
        # Face settings (P4-004 part 2): attestation and face flags.
        ("GET", f"{et}/face-settings", f"{e}/face-settings", {}, 404),
        (
            "PUT",
            f"{et}/face-settings",
            f"{e}/face-settings",
            {
                "json": {
                    "indexingEnabled": True,
                    "searchEnabled": True,
                    "attestationVersion": "2026-12-07.1",
                }
            },
            404,
        ),
        # Clearing an enrolled face (P4-004 part 3): a real registration of the victim's event.
        (
            "POST",
            f"{et}/registrations/{{registration_id}}/face-enrollment/clear",
            f"{e}/registrations/{REG_A if victim.event == EVENT_A else uuid4()}"
            "/face-enrollment/clear",
            {},
            404,
        ),
        # Staff management (P2-008).
        ("GET", f"{ot}/members", f"{o}/members", {}, 403),
        (
            "POST",
            f"{ot}/invitations",
            f"{o}/invitations",
            {"json": {"email": "matrix@example.invalid", "role": "viewer"}},
            403,
        ),
        (
            "PATCH",
            f"{ot}/members/{{membership_id}}",
            f"{o}/members/{victim.owner_membership}",
            {"json": {"role": "viewer"}},
            403,
        ),
        ("GET", f"{et}/staff", f"{e}/staff", {}, 404),
        (
            "PUT",
            f"{et}/staff/{{membership_id}}",
            f"{e}/staff/{victim.owner_membership}",
            {"json": {"eventRole": "viewer"}},
            404,
        ),
        # Selling and payouts (P5-005).
        ("GET", f"{et}/payments", f"{e}/payments", {}, 404),
        ("PUT", f"{et}/payments", f"{e}/payments", {"json": {"enabled": False}}, 404),
        ("GET", f"{ot}/payouts", f"{o}/payouts", {}, 403),
        ("GET", f"{at}/payouts", f"{a}/payouts", {}, 403),
        (
            "POST",
            f"{at}/payouts",
            f"{a}/payouts",
            {
                "json": {
                    "currency": "USD",
                    "amountMinor": 1,
                    "paidOn": "2026-12-08",
                    "transferReference": "matrix",
                }
            },
            403,
        ),
        # Telling runners their photos are ready (P6-069).
        ("GET", f"{et}/photo-emails", f"{e}/photo-emails", {}, 404),
        (
            "POST",
            f"{et}/photo-emails/batches",
            f"{e}/photo-emails/batches",
            {"json": {"upTo": 1}},
            404,
        ),
        # Platform admin (P2-007): a tenant owner is not a platform admin.
        # P6-039: cross-organization inspection/editing is a separate admin capability.
        ("GET", "/v1/admin/overview", "/v1/admin/overview", {}, 403),
        ("GET", "/v1/admin/events", "/v1/admin/events", {}, 403),
        ("GET", "/v1/admin/activity", "/v1/admin/activity", {}, 403),
        ("GET", "/v1/admin/statistics", "/v1/admin/statistics", {}, 403),
        ("GET", "/v1/admin/approvals", "/v1/admin/approvals", {}, 403),
        ("GET", "/v1/admin/photo-emails", "/v1/admin/photo-emails", {}, 403),
        (
            "PUT",
            "/v1/admin/photo-emails",
            "/v1/admin/photo-emails",
            {"json": {"dailyLimit": 9}},
            403,
        ),
        (
            "POST",
            "/v1/admin/approvals/{event_id}/decisions",
            f"/v1/admin/approvals/{EVENT_A}/decisions",
            {"json": {"versions": {"event": "0" * 32}, "approve": True}},
            403,
        ),
        (
            "GET",
            "/v1/admin/approvals/{event_id}/images/{kind}",
            f"/v1/admin/approvals/{EVENT_A}/images/cover",
            {},
            403,
        ),
        (
            "PUT",
            "/v1/admin/events/{event_id}/visibility",
            f"/v1/admin/events/{EVENT_A}/visibility",
            {"json": {"hidden": True}},
            403,
        ),
        ("GET", f"{at}/overview", f"{a}/overview", {}, 403),
        ("GET", f"{at}/details", f"{a}/details", {}, 403),
        ("GET", f"{at}/staff", f"{a}/staff", {}, 403),
        ("GET", "/v1/admin/events/{event_id}", f"/v1/admin/events/{victim.event}", {}, 403),
        (
            "PUT",
            "/v1/admin/events/{event_id}/details",
            f"/v1/admin/events/{victim.event}/details",
            {
                "json": {
                    "expectedVersion": "0" * 32,
                    "name": "Denied edit",
                    "startsAt": None,
                    "timezoneName": "UTC",
                    "locationLabel": None,
                }
            },
            403,
        ),
        ("GET", "/v1/admin/failed-jobs", "/v1/admin/failed-jobs", {}, 403),
        (
            "POST",
            "/v1/admin/failed-jobs/{category}/{job_id}/retry",
            f"/v1/admin/failed-jobs/upload_cleanup/{uuid4()}/retry",
            {"json": {}},
            403,
        ),
        (
            "POST",
            "/v1/admin/photos/{photo_id}/usage-reversal",
            f"/v1/admin/photos/{victim.batch}/usage-reversal",
            {"json": {"reason": "billing_error"}},
            403,
        ),
        (
            "GET",
            f"{at}/events/{{event_id}}/fee-contract",
            f"{a}/events/{victim.event}/fee-contract",
            {},
            403,
        ),
        ("GET", "/v1/admin/organizations", "/v1/admin/organizations", {}, 403),
        (
            "POST",
            "/v1/admin/organizations",
            "/v1/admin/organizations",
            {"json": {"id": str(uuid4()), "name": "Hijack", "slug": f"hijack-{uuid4().hex[:6]}"}},
            403,
        ),
        ("POST", f"{at}/status", f"{a}/status", {"json": {"status": "suspended"}}, 403),
        (
            "POST",
            f"{at}/owner-invitations",
            f"{a}/owner-invitations",
            {"json": {"email": "matrix@example.invalid"}},
            403,
        ),
        (
            "PUT",
            f"{at}/events/{{event_id}}/fee-contract",
            f"{a}/events/{victim.event}/fee-contract",
            {"json": contract},
            403,
        ),
    ]


def send(client, method, path, token, kwargs):
    extra = kwargs.get("extra", {})
    return client.request(
        method,
        path,
        headers=auth(token, **extra),
        json=kwargs.get("json"),
        content=kwargs.get("content"),
        params=kwargs.get("params"),
    )


def test_matrix_covers_every_phase_2_route(matrix_client):
    dummy = Tenant(
        ORG_A, EVENT_A, "owner-a", OWNER_A_MEMBERSHIP, str(uuid4()), str(uuid4()), str(uuid4())
    )
    covered = {(method, template) for method, template, *_ in attacks(dummy)}
    registered = {
        (method.upper(), path)
        for path, operations in matrix_client.app.openapi()["paths"].items()
        if path.startswith(("/v1/organizer", "/v1/admin"))
        for method in operations
        if method in {"get", "post", "put", "patch", "delete"}
    }
    # FastAPI uses lazy included routers: app.routes is not a flat APIRoute list.
    # Read the generated schema so newly included routers cannot escape this check.
    assert registered - covered == NOT_TENANT_SCOPED
    assert covered <= registered


@pytest.mark.parametrize("attacker,victim_side", [("owner-b", "A"), ("owner-a", "B")])
def test_cross_tenant_requests_are_refused_without_side_effects(
    matrix_client, attacker, victim_side
):
    a = build_tenant(matrix_client, ORG_A, EVENT_A, "owner-a", OWNER_A_MEMBERSHIP)
    b = build_tenant(matrix_client, ORG_B, EVENT_B, "owner-b", OWNER_B_MEMBERSHIP)
    victim = a if victim_side == "A" else b
    before = fingerprint()
    failures = []
    for method, template, path, kwargs, expected in attacks(victim):
        response = send(matrix_client, method, path, attacker, kwargs)
        if response.status_code != expected:
            failures.append((method, template, response.status_code, expected))
        # Refusals never echo the victim's identifiers or data.
        body = response.text
        assert victim.race not in body and victim.batch not in body
        assert "matrix@example.invalid" not in body
    assert failures == []
    assert fingerprint() == before
    # The victim still sees its own resources intact.
    own = matrix_client.get(
        f"/v1/organizer/events/{victim.event}/races", headers=auth(victim.owner_token)
    )
    assert own.status_code == 200 and victim.race in {r["id"] for r in own.json()["items"]}
    batch = matrix_client.get(
        f"/v1/organizer/events/{victim.event}/registrations/imports/{victim.batch}",
        headers=auth(victim.owner_token),
    )
    assert batch.status_code == 200 and batch.json()["status"] == "uploaded"


def test_member_less_staff_user_is_refused_everywhere(matrix_client):
    victim = build_tenant(matrix_client, ORG_A, EVENT_A, "owner-a", OWNER_A_MEMBERSHIP)
    before = fingerprint()
    for method, template, path, kwargs, expected in attacks(victim):
        response = send(matrix_client, method, path, "stranger", kwargs)
        assert response.status_code == expected, (method, template, response.status_code)
    assert fingerprint() == before


def test_photographer_has_no_roster_staff_billing_or_manage_access(matrix_client):
    """Same tenant, assigned event: only metadata reads succeed (photographer invariant)."""
    own = build_tenant(matrix_client, ORG_A, EVENT_A, "owner-a", OWNER_A_MEMBERSHIP)
    before = fingerprint()
    allowed_reads = {
        ("GET", "/v1/organizer/events/{event_id}"),
        ("GET", "/v1/organizer/events/{event_id}/races"),
        ("GET", "/v1/organizer/events"),
        ("GET", "/v1/organizer/events/{event_id}/upload-window"),
    }
    for method, template, path, kwargs, _ in attacks(own):
        response = send(matrix_client, method, path, "photographer-a", kwargs)
        if (method, template) in allowed_reads:
            assert response.status_code == 200, (method, template, response.status_code)
        elif (method, template) == ("GET", "/v1/organizer/events/{event_id}/branding/{kind}"):
            assert response.status_code == 404  # readable capability; no logo is stored
        elif (method, template) == ("POST", "/v1/organizer/events/{event_id}/upload-batches"):
            assert response.status_code == 409  # P3-006: upload window is closed
        elif template == "/v1/organizer/events/{event_id}/upload-batches/{batch_id}/complete":
            # Sealing works with a closed window; this is not an owned upload batch.
            assert response.status_code == 404
        elif "/uploads/" in template or "/upload-batches/" in template:
            assert response.status_code == (
                409 if method == "POST" and not template.endswith("/abort") else 404
            )
        else:
            assert response.status_code == 403, (method, template, response.status_code)
    assert fingerprint() == before
