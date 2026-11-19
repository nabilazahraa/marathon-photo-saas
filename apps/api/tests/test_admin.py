"""Platform-admin API (P2-007) against real PostgreSQL through the scoped identity LOGIN role."""

import os
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, ORG_B, TestVerifier
from fastapi.testclient import TestClient

from marathon_api.main import create_app

ADMIN_USER = UUID("11000000-0000-4000-8000-0000000000ad")
OWNER_B_EMAIL = "b@example.invalid"


def headers(token="platform-admin"):
    return {"Authorization": f"Bearer {token}"}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


class FakeProvisioner:
    def __init__(self):
        self.calls = []
        self.subjects = {OWNER_B_EMAIL: "owner-b"}

    def ensure_user(self, email_normalized):
        self.calls.append(email_normalized)
        return self.subjects.setdefault(email_normalized, f"provisioned-{uuid4().hex}")


@pytest.fixture(scope="module")
def platform_admin(seeded):
    sql(
        "INSERT INTO marathon.app_users(id, auth_subject, email_normalized) "
        "VALUES (%s, 'platform-admin', 'admin@example.invalid') ON CONFLICT DO NOTHING",
        (ADMIN_USER,),
    )
    sql(
        "INSERT INTO marathon.platform_admins(user_id) VALUES (%s) ON CONFLICT DO NOTHING",
        (ADMIN_USER,),
    )
    yield ADMIN_USER


@pytest.fixture
def provisioner():
    return FakeProvisioner()


@pytest.fixture
def admin_client(settings, platform_admin, provisioner):
    app = create_app(settings, verifier=TestVerifier(), provisioner=provisioner)
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    sql("UPDATE marathon.app_users SET status='active'")
    sql("UPDATE marathon.platform_admins SET status='active', revoked_at=NULL")


def new_org(client):
    org_id, slug = uuid4(), f"org-{uuid4().hex[:10]}"
    response = client.post(
        "/v1/admin/organizations",
        json={"id": str(org_id), "name": "Synthetic Org", "slug": slug},
        headers=headers(),
    )
    assert response.status_code == 201, response.text
    return org_id, slug, response.json()


FEE = {
    "participantTierLimit": 1000,
    "registeredParticipantCount": 500,
    "fixedFeeMinor": 100,
    "includedUniquePhotoCount": 10,
    "perExtraPhotoMinor": 1,
    "currency": "PKR",
}


def test_readiness_includes_admin_functions(admin_client):
    assert admin_client.get("/health/ready").status_code == 200


def test_non_admins_are_refused_without_side_effects(admin_client, provisioner):
    org = str(ORG_A)
    calls = [
        ("get", "/v1/admin/organizations", None),
        ("post", "/v1/admin/organizations", {"id": str(uuid4()), "name": "X", "slug": "x-org"}),
        ("post", f"/v1/admin/organizations/{org}/status", {"status": "suspended"}),
        (
            "post",
            f"/v1/admin/organizations/{org}/owner-invitations",
            {"email": "nobody-new@example.invalid"},
        ),
        ("put", f"/v1/admin/organizations/{org}/events/{EVENT_A}/fee-contract", FEE),
    ]
    for method, path, body in calls:
        kwargs = {"json": body} if body is not None else {}
        assert getattr(admin_client, method)(path, **kwargs).status_code == 401
        for token in ["owner-a", "photographer-a", "stranger"]:
            response = getattr(admin_client, method)(path, headers=headers(token), **kwargs)
            assert response.status_code in {401, 403}, (path, token, response.status_code)
    assert provisioner.calls == []
    assert sql("SELECT status FROM marathon.organizations WHERE id=%s", (ORG_A,)) == [("active",)]


def test_onboarding_lifecycle(admin_client):
    org_id, slug, created = new_org(admin_client)
    assert created["status"] == "pending"
    assert set(created) == {"id", "name", "slug", "status", "createdAt"}

    duplicate_id = {"id": str(org_id), "name": "Again", "slug": f"{slug}-2"}
    duplicate_slug = {"id": str(uuid4()), "name": "Again", "slug": slug}
    for body, status in [
        (duplicate_id, 409),
        (duplicate_slug, 409),
        ({"id": str(uuid4()), "name": "Bad", "slug": "Bad Slug"}, 422),
        ({"id": str(uuid4()), "name": "Bad", "slug": "ok-slug", "status": "active"}, 422),
        ({"id": str(uuid4()), "name": " ", "slug": "blank-name"}, 422),
    ]:
        assert (
            admin_client.post("/v1/admin/organizations", json=body, headers=headers()).status_code
            == status
        )

    listed = admin_client.get("/v1/admin/organizations", headers=headers()).json()["items"]
    assert {"id": str(org_id), "status": "pending"}.items() <= next(
        item for item in listed if item["id"] == str(org_id)
    ).items()

    status_path = f"/v1/admin/organizations/{org_id}/status"
    assert (
        admin_client.post(status_path, json={"status": "suspended"}, headers=headers()).status_code
        == 409
    )
    assert (
        admin_client.post(status_path, json={"status": "pending"}, headers=headers()).status_code
        == 422
    )
    response = admin_client.post(status_path, json={"status": "active"}, headers=headers())
    assert response.status_code == 200
    assert response.json() == {"organizationId": str(org_id), "status": "active"}
    assert (
        admin_client.post(status_path, json={"status": "closed"}, headers=headers()).status_code
        == 200
    )
    assert (
        admin_client.post(status_path, json={"status": "active"}, headers=headers()).status_code
        == 409
    )
    assert (
        admin_client.post(
            f"/v1/admin/organizations/{uuid4()}/status",
            json={"status": "active"},
            headers=headers(),
        ).status_code
        == 404
    )
    actions = sql(
        "SELECT action, safe_metadata FROM marathon.platform_audit_events "
        "WHERE organization_id=%s AND actor_user_id=%s ORDER BY occurred_at, id",
        (org_id, ADMIN_USER),
    )
    assert [a for a, _ in actions].count("organization.status_changed") == 2
    assert actions[0][0] == "organization.created"


def test_owner_invitations(admin_client, provisioner):
    org_id, _, _ = new_org(admin_client)
    path = f"/v1/admin/organizations/{org_id}/owner-invitations"

    response = admin_client.post(path, json={"email": " B@Example.INVALID "}, headers=headers())
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "invited" and response.json()["role"] == "owner"
    assert "example.invalid" not in response.text.lower()
    assert provisioner.calls == [OWNER_B_EMAIL]
    assert (
        admin_client.post(path, json={"email": OWNER_B_EMAIL}, headers=headers()).status_code == 409
    )

    # Invited, not active: owner-b cannot operate the new organization.
    admin_client.post(
        f"/v1/admin/organizations/{org_id}/status", json={"status": "active"}, headers=headers()
    )
    mine = admin_client.get("/v1/organizer/organizations", headers=headers("owner-b")).json()
    assert str(org_id) not in {item["organizationId"] for item in mine["items"]}

    new_email = f"new-owner-{uuid4().hex[:8]}@example.invalid"
    assert admin_client.post(path, json={"email": new_email}, headers=headers()).status_code == 201
    assert provisioner.calls == [OWNER_B_EMAIL, OWNER_B_EMAIL, new_email]
    assert sql(
        "SELECT count(*) FROM marathon.app_users WHERE email_normalized=%s", (new_email,)
    ) == [(1,)]

    for body in [{"email": "not-an-email"}, {"email": OWNER_B_EMAIL, "role": "admin"}]:
        assert admin_client.post(path, json=body, headers=headers()).status_code == 422
    assert (
        admin_client.post(
            f"/v1/admin/organizations/{uuid4()}/owner-invitations",
            json={"email": OWNER_B_EMAIL},
            headers=headers(),
        ).status_code
        == 404
    )
    metadata = sql(
        "SELECT safe_metadata::text FROM marathon.platform_audit_events WHERE organization_id=%s",
        (org_id,),
    )
    assert all("example.invalid" not in row[0] for row in metadata)


def test_ambiguous_or_unprovisioned_emails(admin_client, client):
    org_id, _, _ = new_org(admin_client)
    path = f"/v1/admin/organizations/{org_id}/owner-invitations"
    shared = f"shared-{uuid4().hex[:8]}@example.invalid"
    for subject in ["dup-1-" + uuid4().hex[:6], "dup-2-" + uuid4().hex[:6]]:
        sql(
            "INSERT INTO marathon.app_users(auth_subject, email_normalized) VALUES (%s, %s)",
            (subject, shared),
        )
    assert admin_client.post(path, json={"email": shared}, headers=headers()).status_code == 409

    # The default app has no provisioner: unknown emails are unavailable, nothing is created.
    unknown = f"unknown-{uuid4().hex[:8]}@example.invalid"
    assert client.post(path, json={"email": unknown}, headers=headers()).status_code == 503
    assert sql("SELECT count(*) FROM marathon.app_users WHERE email_normalized=%s", (unknown,)) == [
        (0,)
    ]


def test_fee_contracts(admin_client):
    path = f"/v1/admin/organizations/{ORG_A}/events/{EVENT_OTHER}/fee-contract"
    first = admin_client.put(path, json=FEE, headers=headers())
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "draft"
    second = admin_client.put(path, json={**FEE, "fixedFeeMinor": 200}, headers=headers())
    assert second.json()["feeContractId"] == first.json()["feeContractId"]

    mismatched = f"/v1/admin/organizations/{ORG_B}/events/{EVENT_A}/fee-contract"
    assert admin_client.put(mismatched, json=FEE, headers=headers()).status_code == 404
    for body in [
        {**FEE, "currency": "pkr"},
        {**FEE, "participantTierLimit": 0},
        {**FEE, "fixedFeeMinor": -1},
        {**FEE, "status": "accepted"},
    ]:
        assert admin_client.put(path, json=body, headers=headers()).status_code == 422

    sql(
        "UPDATE marathon.event_fee_contracts SET status='accepted', accepted_at=now() "
        "WHERE event_id=%s",
        (EVENT_OTHER,),
    )
    assert admin_client.put(path, json=FEE, headers=headers()).status_code == 409


def test_revoked_admin_is_refused(admin_client):
    sql(
        "UPDATE marathon.platform_admins SET status='revoked', revoked_at=now() WHERE user_id=%s",
        (ADMIN_USER,),
    )
    assert admin_client.get("/v1/admin/organizations", headers=headers()).status_code == 403


def test_admin_payloads_validate_against_v0_4_contract(admin_client):
    from pathlib import Path

    import yaml
    from openapi_schema_validator import OAS30Validator

    contract = yaml.safe_load(
        (
            Path(__file__).resolve().parents[3] / "docs/api/marathon_photo_openapi_v0_4.yaml"
        ).read_text()
    )
    schemas = contract["components"]["schemas"]

    def resolve(schema):
        if isinstance(schema, dict):
            if "$ref" in schema:
                return resolve(schemas[schema["$ref"].split("/")[-1]])
            return {key: resolve(value) for key, value in schema.items()}
        if isinstance(schema, list):
            return [resolve(value) for value in schema]
        return schema

    org_id, _, created = new_org(admin_client)
    status = admin_client.post(
        f"/v1/admin/organizations/{org_id}/status", json={"status": "active"}, headers=headers()
    ).json()
    invitation = admin_client.post(
        f"/v1/admin/organizations/{org_id}/owner-invitations",
        json={"email": f"contract-{uuid4().hex[:8]}@example.invalid"},
        headers=headers(),
    ).json()
    listed = admin_client.get("/v1/admin/organizations", headers=headers()).json()
    contract_view = admin_client.put(
        f"/v1/admin/organizations/{ORG_A}/events/{EVENT_A}/fee-contract",
        json=FEE,
        headers=headers(),
    ).json()
    for name, payload in [
        ("AdminOrganization", created),
        ("AdminOrganizationStatus", status),
        ("AdminOwnerInvitation", invitation),
        ("AdminOrganizationList", listed),
        ("AdminFeeContract", contract_view),
        ("AdminOrganizationCreate", {"id": str(uuid4()), "name": "N", "slug": "n"}),
        ("AdminFeeContractTerms", FEE),
    ]:
        OAS30Validator(resolve(schemas[name])).validate(payload)
