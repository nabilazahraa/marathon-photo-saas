"""Organizer staff management (P2-008) through the scoped app and identity LOGIN roles."""

import os
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, ORG_B, TestVerifier
from fastapi.testclient import TestClient

from marathon_api.main import create_app

OWNER_A_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000001")
OWNER_B_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000002")
PHOTOGRAPHER_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000003")
ADMIN_A_USER = UUID("11000000-0000-4000-8000-0000000000a1")
ADMIN_A_MEMBERSHIP = UUID("12000000-0000-4000-8000-0000000000a1")
SEEDED = (OWNER_A_MEMBERSHIP, OWNER_B_MEMBERSHIP, PHOTOGRAPHER_MEMBERSHIP)


def headers(token="owner-a"):
    return {"Authorization": f"Bearer {token}"}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


class FakeProvisioner:
    def __init__(self):
        self.calls = []
        self.subjects = {
            "stranger@example.invalid": "stranger",
            "photo@example.invalid": "photographer-a",
        }

    def ensure_user(self, email_normalized):
        self.calls.append(email_normalized)
        return self.subjects.setdefault(email_normalized, f"staff-provisioned-{uuid4().hex}")


@pytest.fixture
def provisioner():
    return FakeProvisioner()


@pytest.fixture
def staff_client(settings, seeded, provisioner):
    sql(
        "INSERT INTO marathon.app_users(id, auth_subject, email_normalized) "
        "VALUES (%s, 'admin-a', 'admin-a@example.invalid') ON CONFLICT DO NOTHING",
        (ADMIN_A_USER,),
    )
    sql(
        "INSERT INTO marathon.organization_memberships(id, organization_id, user_id, role, status) "
        "VALUES (%s, %s, %s, 'admin', 'active') ON CONFLICT DO NOTHING",
        (ADMIN_A_MEMBERSHIP, ORG_A, ADMIN_A_USER),
    )
    app = create_app(settings, verifier=TestVerifier(), provisioner=provisioner)
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    # Remove everything this module created so shared fixtures keep their meaning.
    sql(
        "DELETE FROM marathon.event_staff_assignments WHERE membership_id <> ALL(%s) "
        "OR (membership_id = %s AND event_id = %s)",
        (list(SEEDED), PHOTOGRAPHER_MEMBERSHIP, EVENT_OTHER),
    )
    sql(
        "DELETE FROM marathon.organization_memberships "
        "WHERE organization_id IN (%s, %s) AND id <> ALL(%s)",
        (ORG_A, ORG_B, list(SEEDED)),
    )
    sql(
        "UPDATE marathon.organization_memberships SET status='active', role='photographer' "
        "WHERE id = %s",
        (PHOTOGRAPHER_MEMBERSHIP,),
    )


def invite(client, email, role, token="owner-a", org=ORG_A):
    return client.post(
        f"/v1/organizer/organizations/{org}/invitations",
        json={"email": email, "role": role},
        headers=headers(token),
    )


def email():
    return f"staff-{uuid4().hex[:10]}@example.invalid"


def test_non_admin_and_cross_tenant_refused(staff_client, provisioner):
    org = f"/v1/organizer/organizations/{ORG_A}"
    calls = [
        ("get", f"{org}/members", None),
        ("post", f"{org}/invitations", {"email": email(), "role": "viewer"}),
        ("patch", f"{org}/members/{PHOTOGRAPHER_MEMBERSHIP}", {"role": "viewer"}),
        ("get", f"/v1/organizer/events/{EVENT_A}/staff", None),
        (
            "put",
            f"/v1/organizer/events/{EVENT_A}/staff/{PHOTOGRAPHER_MEMBERSHIP}",
            {"eventRole": "photographer"},
        ),
    ]
    for method, path, body in calls:
        kwargs = {"json": body} if body is not None else {}
        assert getattr(staff_client, method)(path, **kwargs).status_code == 401
        for token in ["photographer-a", "stranger", "owner-b"]:
            status = getattr(staff_client, method)(path, headers=headers(token), **kwargs)
            assert status.status_code in {403, 404}, (path, token, status.status_code)
    assert provisioner.calls == []
    assert sql(
        "SELECT role, status FROM marathon.organization_memberships WHERE id=%s",
        (PHOTOGRAPHER_MEMBERSHIP,),
    ) == [("photographer", "active")]


def test_list_members(staff_client):
    response = staff_client.get(f"/v1/organizer/organizations/{ORG_A}/members", headers=headers())
    assert response.status_code == 200
    items = {item["membershipId"]: item for item in response.json()["items"]}
    assert items[str(PHOTOGRAPHER_MEMBERSHIP)]["role"] == "photographer"
    assert items[str(PHOTOGRAPHER_MEMBERSHIP)]["email"] == "photo@example.invalid"
    assert str(OWNER_B_MEMBERSHIP) not in items
    assert set(items[str(OWNER_A_MEMBERSHIP)]) == {
        "membershipId",
        "userId",
        "email",
        "displayName",
        "role",
        "status",
        "createdAt",
    }


def test_invitations(staff_client, client, provisioner):
    new = email()
    response = invite(staff_client, new, "viewer")
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "invited"
    assert new not in response.text
    assert provisioner.calls == [new]
    assert invite(staff_client, new, "viewer").status_code == 409

    # Existing staff user, invited only: no access to the organization yet.
    assert invite(staff_client, " Stranger@Example.invalid ", "billing").status_code == 201
    mine = staff_client.get("/v1/organizer/organizations", headers=headers("stranger")).json()
    assert str(ORG_A) not in {item["organizationId"] for item in mine["items"]}

    # Admins cannot create owners or admins; owners can.
    assert invite(staff_client, email(), "admin", token="admin-a").status_code == 403
    assert invite(staff_client, email(), "owner", token="admin-a").status_code == 403
    assert invite(staff_client, email(), "photographer", token="admin-a").status_code == 201
    assert invite(staff_client, email(), "admin").status_code == 201

    for body in [{"email": "bad", "role": "viewer"}, {"email": email(), "role": "superuser"}]:
        response = staff_client.post(
            f"/v1/organizer/organizations/{ORG_A}/invitations", json=body, headers=headers()
        )
        assert response.status_code == 422

    # Without a provisioner an unknown email is unavailable and nothing is created.
    unknown = email()
    assert invite(client, unknown, "viewer").status_code == 503
    assert sql("SELECT count(*) FROM marathon.app_users WHERE email_normalized=%s", (unknown,)) == [
        (0,)
    ]
    audits = sql(
        "SELECT safe_metadata::text FROM marathon.audit_events "
        "WHERE organization_id=%s AND action='membership.invited'",
        (ORG_A,),
    )
    assert audits and all("example.invalid" not in row[0] for row in audits)


def test_member_updates(staff_client):
    created = invite(staff_client, email(), "viewer").json()
    path = f"/v1/organizer/organizations/{ORG_A}/members/{created['membershipId']}"

    response = staff_client.patch(path, json={"role": "billing"}, headers=headers())
    assert response.status_code == 200
    assert response.json()["role"] == "billing"
    assert staff_client.patch(path, json={}, headers=headers()).status_code == 422
    assert (
        staff_client.patch(path, json={"role": "admin"}, headers=headers("admin-a")).status_code
        == 403
    )

    # No self-changes; admins cannot touch owners.
    own = f"/v1/organizer/organizations/{ORG_A}/members/{OWNER_A_MEMBERSHIP}"
    assert staff_client.patch(own, json={"status": "revoked"}, headers=headers()).status_code == 403
    assert (
        staff_client.patch(own, json={"role": "viewer"}, headers=headers("admin-a")).status_code
        == 403
    )
    assert (
        staff_client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{uuid4()}",
            json={"status": "revoked"},
            headers=headers(),
        ).status_code
        == 404
    )
    assert (
        staff_client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{OWNER_B_MEMBERSHIP}",
            json={"status": "revoked"},
            headers=headers(),
        ).status_code
        == 404
    )

    assert (
        staff_client.patch(path, json={"status": "revoked"}, headers=headers()).status_code == 200
    )
    assert staff_client.patch(path, json={"role": "viewer"}, headers=headers()).status_code == 409
    actions = sql(
        "SELECT action FROM marathon.audit_events WHERE resource_id=%s ORDER BY occurred_at",
        (UUID(created["membershipId"]),),
    )
    assert [a for (a,) in actions] == [
        "membership.invited",
        "membership.updated",
        "membership.updated",
    ]


def test_event_staff_assignment(staff_client):
    path = f"/v1/organizer/events/{EVENT_OTHER}/staff/{PHOTOGRAPHER_MEMBERSHIP}"
    event = f"/v1/organizer/events/{EVENT_OTHER}"
    assert staff_client.get(event, headers=headers("photographer-a")).status_code == 403

    response = staff_client.put(path, json={"eventRole": "photographer"}, headers=headers())
    assert response.status_code == 200, response.text
    assert staff_client.get(event, headers=headers("photographer-a")).status_code == 200
    listed = staff_client.get(f"{event}/staff", headers=headers()).json()["items"]
    assert {"membershipId": str(PHOTOGRAPHER_MEMBERSHIP), "status": "active"}.items() <= listed[
        0
    ].items()

    # Photographers get photographer assignments only, and only photographers get them.
    assert (
        staff_client.put(path, json={"eventRole": "manager"}, headers=headers()).status_code == 422
    )
    viewer = invite(staff_client, email(), "viewer").json()["membershipId"]
    viewer_path = f"{event}/staff/{viewer}"
    assert (
        staff_client.put(
            viewer_path, json={"eventRole": "photographer"}, headers=headers()
        ).status_code
        == 422
    )
    assert (
        staff_client.put(
            viewer_path, json={"eventRole": "viewer"}, headers=headers("admin-a")
        ).status_code
        == 200
    )

    # Unknown and other-tenant memberships are invisible.
    for other in [uuid4(), OWNER_B_MEMBERSHIP]:
        assert (
            staff_client.put(
                f"{event}/staff/{other}", json={"eventRole": "viewer"}, headers=headers()
            ).status_code
            == 404
        )

    revoked = staff_client.put(
        path, json={"eventRole": "photographer", "status": "revoked"}, headers=headers()
    )
    assert revoked.status_code == 200
    assert staff_client.get(event, headers=headers("photographer-a")).status_code == 403
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE action='staff_assignment.saved' "
        "AND event_id=%s",
        (EVENT_OTHER,),
    ) == [(3,)]
