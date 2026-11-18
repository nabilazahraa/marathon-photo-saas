"""P2-019 uses real PostgreSQL and scoped LOGIN roles; provider responses are synthetic."""

import os
from dataclasses import replace
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, ORG_B, TestVerifier
from db_races import locked_race
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_admin import platform_admin  # noqa: F401 -- shared fixture for real status API
from test_contract_v0_4 import assert_valid, response_schema
from test_staff import FakeProvisioner, headers, invite, sql

from marathon_api.main import create_app


class SubjectVerifier(TestVerifier):
    def __init__(self, subjects):
        self.subjects = subjects

    def verify(self, token):
        return token if token in self.subjects else super().verify(token)


@pytest.fixture
def onboarding(settings, seeded):
    provider = FakeProvisioner()
    subjects = set()
    app = create_app(settings, verifier=SubjectVerifier(subjects), provisioner=provider)
    members = []
    users = []
    with TestClient(app, base_url="https://testserver") as client:

        def invitation(role="photographer", org=ORG_A, subject=None, email=None):
            subject = subject or str(uuid4())
            email = email or f"onboarding-{uuid4().hex}@example.invalid"
            provider.subjects[email] = subject
            subjects.add(subject)
            response = invite(client, email, role, "owner-a" if org == ORG_A else "owner-b", org)
            assert response.status_code == 201, response.text
            mid = response.json()["membershipId"]
            members.append(UUID(mid))
            users.append(
                sql("SELECT id FROM marathon.app_users WHERE auth_subject=%s", (subject,))[0][0]
            )
            return mid, subject, email

        yield client, invitation, provider, subjects
    # Only remove synthetic rows made by this fixture, in the disposable test DB.
    assert psycopg.conninfo.conninfo_to_dict(os.environ["MARATHON_TEST_DSN"])["dbname"].startswith(
        "marathon_photo_test_"
    )
    if members:
        sql("DELETE FROM marathon.audit_events WHERE resource_id=ANY(%s)", (members,))
        sql("DELETE FROM marathon.event_staff_assignments WHERE membership_id=ANY(%s)", (members,))
        sql("DELETE FROM marathon.organization_memberships WHERE id=ANY(%s)", (members,))
    # app_users may include invitations created by a failure/race test; no deletion of shared seeds.
    if users:
        sql("UPDATE marathon.app_users SET status='active' WHERE id=ANY(%s)", (users,))
    sql("UPDATE marathon.organizations SET status='active' WHERE id IN (%s,%s)", (ORG_A, ORG_B))


def own(client, subject):
    response = client.get("/v1/staff/invitations", headers=headers(subject))
    assert response.status_code == 200, response.text
    assert_valid(response_schema("get", "/staff/invitations", 200), response.json())
    return response.json()["items"]


def accept(client, mid, subject, revision=1, **extra):
    return client.post(
        f"/v1/staff/invitations/{mid}/accept",
        headers=headers(subject),
        json={"invitationRevision": revision, **extra},
    )


@pytest.mark.parametrize("role", ["owner", "admin", "billing", "viewer", "photographer"])
def test_explicit_acceptance_and_invited_only_restrictions(onboarding, role):
    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation(role)
    assert own(client, subject) == [
        {
            "membershipId": mid,
            "organizationId": str(ORG_A),
            "organizationName": "Synthetic A",
            "role": role,
            "invitationRevision": 1,
        }
    ]
    assert client.get("/v1/organizer/organizations", headers=headers(subject)).json() == {
        "items": []
    }
    for path in [
        f"/v1/organizer/organizations/{ORG_A}/members",
        f"/v1/organizer/events/{EVENT_A}",
        f"/v1/organizer/events/{EVENT_A}/registrations",
        "/v1/admin/organizations",
    ]:
        assert client.get(path, headers=headers(subject)).status_code in {403, 404}
    assert accept(client, mid, subject, role="owner").status_code == 422
    response = accept(client, mid, subject)
    assert response.status_code == 200, response.text
    assert_valid(
        response_schema("post", "/staff/invitations/{membershipId}/accept", 200), response.json()
    )
    assert response.json()["role"] == role
    assert own(client, subject) == []
    assert (
        client.get("/v1/organizer/organizations", headers=headers(subject)).json()["items"][0][
            "role"
        ]
        == role
    )
    assert accept(client, mid, subject).status_code == 200
    assert sql(
        "SELECT action, safe_metadata FROM marathon.audit_events WHERE resource_id=%s "
        "AND action='membership.accepted'",
        (UUID(mid),),
    ) == [("membership.accepted", {"role": role, "invitationRevision": 1})]
    # Acceptance does not grant global admin; photographers still need event assignments.
    assert client.get("/v1/admin/organizations", headers=headers(subject)).status_code == 403
    if role == "photographer":
        assert (
            client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers(subject)).status_code
            == 403
        )


def test_exact_subject_and_multiple_independent_organizations(onboarding):
    client, invitation, _, subjects = onboarding
    mid, subject, email = invitation("viewer")
    other_mid, _, _ = invitation("billing", ORG_B, subject, email)
    unrelated, other_subject, _ = invitation("viewer", ORG_B)
    assert {i["membershipId"] for i in own(client, subject)} == {mid, other_mid}
    assert accept(client, unrelated, subject).status_code == 404
    assert accept(client, mid, other_subject).status_code == 404
    same_email_subject = str(uuid4())
    subjects.add(same_email_subject)
    sql(
        "INSERT INTO marathon.app_users(auth_subject,email_normalized) VALUES (%s,%s)",
        (same_email_subject, email),
    )
    assert own(client, same_email_subject) == []
    assert accept(client, mid, same_email_subject).status_code == 404
    assert accept(client, mid, "unregistered-subject").status_code == 401
    assert client.get("/v1/staff/invitations").status_code == 401
    assert accept(client, mid, subject).status_code == 200
    assert [i["membershipId"] for i in own(client, subject)] == [other_mid]
    memberships = client.get("/v1/organizer/organizations", headers=headers(subject)).json()[
        "items"
    ]
    assert {i["organizationId"] for i in memberships} == {str(ORG_A)}
    assert accept(client, other_mid, subject).status_code == 200


def test_revision_revocation_reissue_and_modified_role(onboarding):
    client, invitation, _, _ = onboarding
    mid, subject, email = invitation("viewer")
    path = f"/v1/organizer/organizations/{ORG_A}/members/{mid}"
    assert client.patch(path, json={"role": "billing"}, headers=headers()).status_code == 200
    assert accept(client, mid, subject).status_code == 409
    assert own(client, subject)[0]["invitationRevision"] == 2
    assert client.patch(path, json={"status": "revoked"}, headers=headers()).status_code == 200
    assert own(client, subject) == []
    assert accept(client, mid, subject, 2).status_code == 404
    assert invite(client, email, "viewer").status_code == 201
    current = own(client, subject)[0]["invitationRevision"]
    assert current > 2
    for stale in [1, 2, current - 1]:
        assert accept(client, mid, subject, stale).status_code == 409
    assert accept(client, mid, subject, current).status_code == 200


def test_concurrent_acceptance_one_activation_one_audit(onboarding):
    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation()
    results = locked_race(
        client, lambda: accept(client, mid, subject), lambda: accept(client, mid, subject)
    )
    assert [r.status_code for r in results] == [200, 200]
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s "
        "AND action='membership.accepted'",
        (UUID(mid),),
    ) == [(1,)]
    assert sql(
        "SELECT status, invitation_revision FROM marathon.organization_memberships WHERE id=%s",
        (UUID(mid),),
    ) == [("active", 1)]


def test_stale_event_assignments_never_return(onboarding):
    client, invitation, _, _ = onboarding
    mid, subject, email = invitation()
    assignment = f"/v1/organizer/events/{EVENT_A}/staff/{mid}"
    event = f"/v1/organizer/events/{EVENT_A}"
    other = f"/v1/organizer/events/{EVENT_OTHER}"
    path = f"/v1/organizer/organizations/{ORG_A}/members/{mid}"
    assert accept(client, mid, subject).status_code == 200
    for eid in [EVENT_A, EVENT_OTHER]:
        assert (
            client.put(
                f"/v1/organizer/events/{eid}/staff/{mid}",
                json={"eventRole": "photographer"},
                headers=headers(),
            ).status_code
            == 200
        )
    assert client.get(event, headers=headers(subject)).status_code == 200
    assert client.patch(path, json={"status": "revoked"}, headers=headers()).status_code == 200
    assert client.get(event, headers=headers(subject)).status_code == 404
    assert sql(
        "SELECT status FROM marathon.event_staff_assignments WHERE membership_id=%s", (UUID(mid),)
    ) == [("revoked",), ("revoked",)]
    assert (
        client.put(assignment, json={"eventRole": "photographer"}, headers=headers()).status_code
        == 409
    )
    # Simulate legacy stale assignment data. Reinvitation must invalidate it too.
    sql(
        "UPDATE marathon.event_staff_assignments SET status='active' WHERE membership_id=%s "
        "AND event_id=%s",
        (UUID(mid), EVENT_A),
    )
    assert invite(client, email, "photographer").status_code == 201
    assert client.get(event, headers=headers(subject)).status_code == 404
    revision = own(client, subject)[0]["invitationRevision"]
    assert accept(client, mid, subject, 1).status_code == 409
    assert accept(client, mid, subject, revision).status_code == 200
    for url in [event, other]:
        assert client.get(url, headers=headers(subject)).status_code == 403
    assert (
        client.put(assignment, json={"eventRole": "photographer"}, headers=headers()).status_code
        == 200
    )
    assert client.get(event, headers=headers(subject)).status_code == 200
    assert client.get(other, headers=headers(subject)).status_code == 403
    assert client.get(f"{event}/registrations", headers=headers(subject)).status_code == 403
    assert sql(
        "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s "
        "AND action='staff_assignment.invalidated'",
        (UUID(mid),),
    ) == [(3,)]


def test_inactive_user_org_and_invalid_requests(onboarding):
    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation()
    for revision in [0, -1, "1", True, 1.5, None]:
        assert accept(client, mid, subject, revision).status_code == 422
    assert accept(client, uuid4(), subject).status_code == 404
    sql("UPDATE marathon.app_users SET status='disabled' WHERE auth_subject=%s", (subject,))
    assert accept(client, mid, subject).status_code == 401
    sql("UPDATE marathon.app_users SET status='active' WHERE auth_subject=%s", (subject,))
    sql("UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (ORG_A,))
    assert own(client, subject) == []
    assert accept(client, mid, subject).status_code == 404


def test_audit_failure_rolls_back_activation_and_assignment_invalidation(onboarding, monkeypatch):
    import marathon_api.onboarding as service

    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation()

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(service, "record_audit", fail)
        assert accept(client, mid, subject).status_code == 500
    assert sql(
        "SELECT status FROM marathon.organization_memberships WHERE id=%s", (UUID(mid),)
    ) == [("invited",)]
    assert accept(client, mid, subject).status_code == 200
    assert (
        client.put(
            f"/v1/organizer/events/{EVENT_A}/staff/{mid}",
            json={"eventRole": "photographer"},
            headers=headers(),
        ).status_code
        == 200
    )
    with monkeypatch.context() as patch:
        patch.setattr(service, "record_audit", fail)
        response = client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
            json={"status": "revoked"},
            headers=headers(),
        )
        assert response.status_code == 500
    assert sql(
        "SELECT status FROM marathon.organization_memberships WHERE id=%s", (UUID(mid),)
    ) == [("active",)]
    assert sql(
        "SELECT status FROM marathon.event_staff_assignments WHERE membership_id=%s", (UUID(mid),)
    ) == [("active",)]


def test_provider_mismatch_disabled_adapter_and_failure(onboarding):
    client, invitation, provider, _ = onboarding
    mid, subject, email = invitation()
    provider.subjects[email] = str(uuid4())
    assert invite(client, email, "viewer", "owner-b", ORG_B).status_code == 409
    assert sql(
        "SELECT auth_subject FROM marathon.app_users WHERE email_normalized=%s", (email,)
    ) == [(subject,)]
    client.app.state.context = replace(client.app.state.context, provisioner=None)
    assert invite(client, email, "viewer", "owner-b", ORG_B).status_code == 503
    assert sql(
        "SELECT status FROM marathon.organization_memberships WHERE id=%s", (UUID(mid),)
    ) == [("invited",)]


@pytest.mark.parametrize("revocation_first", [True, False])
def test_assignment_write_racing_revocation_cannot_survive(onboarding, revocation_first):
    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation()
    assert accept(client, mid, subject).status_code == 200

    def assign():
        return client.put(
            f"/v1/organizer/events/{EVENT_A}/staff/{mid}",
            json={"eventRole": "photographer"},
            headers=headers(),
        )

    def revoke():
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
            json={"status": "revoked"},
            headers=headers(),
        )

    operations = (revoke, assign) if revocation_first else (assign, revoke)
    results = locked_race(client, *operations)
    assert [r.status_code for r in results] == ([200, 409] if revocation_first else [200, 200])
    assert audit_count(mid, "staff_assignment.saved") == (0 if revocation_first else 1)
    assert audit_count(mid, "staff_assignment.invalidated") == (0 if revocation_first else 1)
    assert audit_count(mid, "membership.updated") == 1
    assert sql(
        "SELECT count(*) FROM marathon.event_staff_assignments WHERE membership_id=%s "
        "AND status='active'",
        (UUID(mid),),
    ) == [(0,)]
    assert (
        client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers(subject)).status_code == 404
    )


def test_sdk_failure_creates_no_application_identity_or_membership(onboarding):
    import boto3
    from botocore.stub import Stubber

    from marathon_api.cognito_provisioner import CognitoProvisioner

    client, _, _, _ = onboarding
    email = f"failure-{uuid4().hex}@example.invalid"
    sdk = boto3.client(
        "cognito-idp",
        region_name="us-east-1",
        aws_access_key_id="synthetic",
        aws_secret_access_key="synthetic",
    )
    client.app.state.context = replace(
        client.app.state.context, provisioner=CognitoProvisioner(sdk, "us-east-1_Synthetic")
    )
    with Stubber(sdk) as stub:
        stub.add_client_error(
            "admin_get_user",
            "NotAuthorizedException",
            expected_params={
                "UserPoolId": "us-east-1_Synthetic",
                "Username": email,
            },
        )
        assert invite(client, email, "owner").status_code == 503
        stub.assert_no_pending_responses()
    assert sql("SELECT count(*) FROM marathon.app_users WHERE email_normalized=%s", (email,)) == [
        (0,)
    ]


@pytest.mark.parametrize(
    "race_point,second_org",
    [("organization", ORG_A), ("identity_insert", ORG_A), ("identity_insert", ORG_B)],
)
def test_duplicate_concurrent_invitations_converge_on_exact_subject(
    onboarding, race_point, second_org
):
    client, _, provider, subjects = onboarding
    subject = str(uuid4())
    email = f"race-{uuid4().hex}@example.invalid"
    provider.subjects[email] = subject
    subjects.add(subject)
    try:
        results = locked_race(
            client,
            lambda: invite(client, email, "viewer"),
            lambda: invite(
                client, email, "viewer", "owner-a" if second_org == ORG_A else "owner-b", second_org
            ),
            first_kind=race_point,
        )
        assert sorted(r.status_code for r in results) == (
            [201, 409] if second_org == ORG_A else [201, 201]
        )
        assert sql("SELECT count(*) FROM marathon.app_users WHERE auth_subject=%s", (subject,)) == [
            (1,)
        ]
        invitations = own(client, subject)
        assert {item["organizationId"] for item in invitations} == {str(ORG_A), str(second_org)}
        for item in invitations:
            assert audit_count(item["membershipId"], "membership.invited") == 1
        assert sql(
            "SELECT m.organization_id,m.role,m.status,u.auth_subject FROM "
            "marathon.organization_memberships m JOIN marathon.app_users u ON u.id=m.user_id "
            "WHERE u.auth_subject=%s ORDER BY m.organization_id",
            (subject,),
        ) == [(org, "viewer", "invited", subject) for org in sorted({ORG_A, second_org})]
    finally:
        for (mid,) in sql(
            "SELECT m.id FROM marathon.organization_memberships m JOIN marathon.app_users u "
            "ON u.id=m.user_id WHERE u.auth_subject=%s",
            (subject,),
        ):
            sql("DELETE FROM marathon.audit_events WHERE resource_id=%s", (mid,))
            sql("DELETE FROM marathon.organization_memberships WHERE id=%s", (mid,))


def test_reinvitation_audit_failure_rolls_back_status_and_invalidation(onboarding, monkeypatch):
    import marathon_api.onboarding as service

    client, invitation, _, _ = onboarding
    mid, subject, email = invitation()
    # Legacy stale data on a revoked membership cannot become active on a failed reissue.
    sql("UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s", (UUID(mid),))
    sql(
        "INSERT INTO marathon.event_staff_assignments"
        "(organization_id,event_id,membership_id,event_role) "
        "VALUES (%s,%s,%s,'photographer')",
        (ORG_A, EVENT_A, UUID(mid)),
    )

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(service, "record_audit", fail)
    assert invite(client, email, "photographer").status_code == 500
    assert sql(
        "SELECT status FROM marathon.organization_memberships WHERE id=%s", (UUID(mid),)
    ) == [("revoked",)]
    assert sql(
        "SELECT status FROM marathon.event_staff_assignments WHERE membership_id=%s", (UUID(mid),)
    ) == [("active",)]
    assert (
        client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers(subject)).status_code == 404
    )


def audit_count(mid, action):
    return sql(
        "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s AND action=%s",
        (UUID(mid), action),
    )[0][0]


@pytest.mark.parametrize("change", [{"status": "revoked"}, {"role": "billing"}])
@pytest.mark.parametrize("acceptance_first", [True, False])
@pytest.mark.parametrize("role", ["viewer", "photographer"])
def test_acceptance_waits_for_current_revision(onboarding, change, acceptance_first, role):
    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation(role)
    assert (
        client.put(
            f"/v1/organizer/events/{EVENT_A}/staff/{mid}",
            headers=headers(),
            json={"eventRole": role},
        ).status_code
        == 200
    )

    def activation():
        return accept(client, mid, subject)

    def modification():
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
            json=change,
            headers=headers(),
        )

    operations = (activation, modification) if acceptance_first else (modification, activation)
    results = locked_race(client, *operations)
    stale_status = 404 if "status" in change else 409
    assert [r.status_code for r in results] == (
        [200, 200] if acceptance_first else [200, stale_status]
    )
    assert audit_count(mid, "membership.accepted") == int(acceptance_first)
    assert audit_count(mid, "membership.updated") == 1
    assert sql(
        "SELECT status, role, invitation_revision FROM marathon.organization_memberships "
        "WHERE id=%s",
        (UUID(mid),),
    ) == [
        (
            "revoked" if "status" in change else ("active" if acceptance_first else "invited"),
            change.get("role", role),
            2,
        )
    ]
    assert audit_count(mid, "staff_assignment.invalidated") == 1
    assert sql(
        "SELECT status FROM marathon.event_staff_assignments WHERE membership_id=%s", (UUID(mid),)
    ) == [("revoked",)]
    assert client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers(subject)).status_code == (
        403 if acceptance_first and "role" in change else 404
    )


@pytest.mark.parametrize("change", [{"status": "revoked"}, {"role": "viewer"}])
@pytest.mark.parametrize("reverse", [True, False])
def test_two_owners_cannot_remove_each_other(onboarding, change, reverse):
    client, invitation, _, _ = onboarding
    owners = [invitation("owner")[:2], invitation("owner")[:2]]
    for mid, subject in owners:
        assert accept(client, mid, subject).status_code == 200
    seeded_owner = UUID("12000000-0000-4000-8000-000000000001")
    # Controlled fixture setup in the disposable database: exactly two active owners.
    sql(
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s", (seeded_owner,)
    )
    try:
        if reverse:
            owners.reverse()
        (first_mid, first_subject), (second_mid, second_subject) = owners

        def remove(target, actor):
            return client.patch(
                f"/v1/organizer/organizations/{ORG_A}/members/{target}",
                json=change,
                headers=headers(actor),
            )

        results = locked_race(
            client,
            lambda: remove(second_mid, first_subject),
            lambda: remove(first_mid, second_subject),
        )
        assert [r.status_code for r in results] == [200, 403]
        assert sql(
            "SELECT count(*) FROM marathon.organization_memberships "
            "WHERE organization_id=%s AND status='active' AND role='owner'",
            (ORG_A,),
        ) == [(1,)]
        assert audit_count(second_mid, "membership.updated") == 1
        assert audit_count(first_mid, "membership.updated") == 0
    finally:
        sql(
            "UPDATE marathon.organization_memberships SET status='active' WHERE id=%s",
            (seeded_owner,),
        )


@pytest.mark.parametrize("authority_change", ["revoked", "demoted", "suspended"])
@pytest.mark.parametrize("operation", ["membership", "assignment", "invitation"])
@pytest.mark.parametrize("authority_first", [True, False])
@pytest.mark.usefixtures("platform_admin")
def test_privileged_writes_hold_authority_until_commit(
    onboarding, authority_change, operation, authority_first
):
    client, invitation, _, _ = onboarding
    admin_mid, admin_subject, _ = invitation("admin")
    target_mid, target_subject, _ = invitation()
    for mid, subject in [(admin_mid, admin_subject), (target_mid, target_subject)]:
        assert accept(client, mid, subject).status_code == 200

    # Reinvite an existing revoked identity to exercise invitation writes without
    # introducing a provider-created orphan into the fixture's cleanup inventory.
    if operation == "invitation":
        pending_mid, _, pending_email = invitation("viewer")
        assert (
            client.patch(
                f"/v1/organizer/organizations/{ORG_A}/members/{pending_mid}",
                headers=headers(),
                json={"status": "revoked"},
            ).status_code
            == 200
        )
        target_mid = pending_mid
    baseline_updates = audit_count(target_mid, "membership.updated")
    baseline_invites = audit_count(target_mid, "membership.invited")
    platform_audits = sql(
        "SELECT count(*) FROM marathon.platform_audit_events "
        "WHERE organization_id=%s AND action='organization.status_changed'",
        (ORG_A,),
    )[0][0]

    def privileged():
        if operation == "assignment":
            return client.put(
                f"/v1/organizer/events/{EVENT_A}/staff/{target_mid}",
                json={"eventRole": "photographer"},
                headers=headers(admin_subject),
            )
        if operation == "invitation":
            return invite(client, pending_email, "viewer", admin_subject)
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{target_mid}",
            json={"role": "viewer"},
            headers=headers(admin_subject),
        )

    def withdraw_authority():
        if authority_change == "suspended":
            return client.post(
                f"/v1/admin/organizations/{ORG_A}/status",
                json={"status": "suspended"},
                headers=headers("platform-admin"),
            )
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{admin_mid}",
            json={"status": "revoked"} if authority_change == "revoked" else {"role": "viewer"},
            headers=headers(),
        )

    operations = (
        (withdraw_authority, privileged) if authority_first else (privileged, withdraw_authority)
    )
    results = locked_race(
        client,
        *operations,
        first_kind="status"
        if authority_first and authority_change == "suspended"
        else "organization",
    )
    success = 201 if operation == "invitation" else 200
    assert [r.status_code for r in results] == ([200, 403] if authority_first else [success, 200])
    committed = int(not authority_first)
    assert audit_count(target_mid, "membership.updated") == baseline_updates + (
        committed if operation == "membership" else 0
    )
    assert audit_count(target_mid, "staff_assignment.saved") == (
        committed if operation == "assignment" else 0
    )
    assert audit_count(target_mid, "membership.invited") == baseline_invites + (
        committed if operation == "invitation" else 0
    )
    if authority_change == "suspended":
        assert sql("SELECT status FROM marathon.organizations WHERE id=%s", (ORG_A,)) == [
            ("suspended",)
        ]
        assert sql(
            "SELECT count(*) FROM marathon.platform_audit_events "
            "WHERE organization_id=%s AND action='organization.status_changed'",
            (ORG_A,),
        ) == [(platform_audits + 1,)]
    else:
        assert audit_count(admin_mid, "membership.updated") == 1
    if operation == "assignment":
        assert sql(
            "SELECT count(*) FROM marathon.event_staff_assignments WHERE membership_id=%s",
            (UUID(target_mid),),
        ) == [(committed,)]
    else:
        assert sql(
            "SELECT role, status FROM marathon.organization_memberships WHERE id=%s",
            (UUID(target_mid),),
        ) == [
            ("viewer", "invited" if committed else "revoked")
            if operation == "invitation"
            else ("viewer" if committed else "photographer", "active")
        ]


@pytest.mark.parametrize("disable_first", [True, False])
@pytest.mark.parametrize("operation", ["acceptance", "assignment", "membership"])
def test_concurrent_identity_disabling_waits_for_or_prevents_staff_commit(
    onboarding, disable_first, operation
):
    client, invitation, _, _ = onboarding
    actor_mid, actor_subject, _ = invitation("viewer" if operation == "acceptance" else "admin")
    target_mid, target_subject, _ = invitation()
    assert accept(client, target_mid, target_subject).status_code == 200
    if operation != "acceptance":
        assert accept(client, actor_mid, actor_subject).status_code == 200

    def disable():
        # Operator-style identity disable, using the actual scoped identity LOGIN.
        with client.app.state.context.db.identity.begin() as connection:
            connection.execute(
                text("UPDATE marathon.app_users SET status='disabled' WHERE auth_subject=:subject"),
                {"subject": actor_subject},
            )
        return 200

    def mutate():
        if operation == "acceptance":
            return accept(client, actor_mid, actor_subject).status_code
        if operation == "assignment":
            return client.put(
                f"/v1/organizer/events/{EVENT_A}/staff/{target_mid}",
                headers=headers(actor_subject),
                json={"eventRole": "photographer"},
            ).status_code
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{target_mid}",
            headers=headers(actor_subject),
            json={"role": "viewer"},
        ).status_code

    operations = (disable, mutate) if disable_first else (mutate, disable)
    assert locked_race(
        client, *operations, first_kind="identity_disable" if disable_first else "identity_share"
    ) == ((200, 401) if disable_first else (200, 200))
    assert client.get("/v1/staff/invitations", headers=headers(actor_subject)).status_code == 401
    if operation == "acceptance":
        assert audit_count(actor_mid, "membership.accepted") == int(not disable_first)
        assert sql(
            "SELECT status FROM marathon.organization_memberships WHERE id=%s", (UUID(actor_mid),)
        ) == [("invited" if disable_first else "active",)]
    else:
        assert audit_count(
            target_mid,
            "staff_assignment.saved" if operation == "assignment" else "membership.updated",
        ) == int(not disable_first)


@pytest.mark.parametrize(
    "operation", ["acceptance", "revocation", "role", "reinvitation", "assignment"]
)
def test_failure_after_audit_insert_rolls_back_state_revision_and_assignments(
    onboarding, monkeypatch, operation
):
    import marathon_api.onboarding as service
    import marathon_api.routers.staff as router

    client, invitation, _, _ = onboarding
    mid, subject, email = invitation()
    if operation != "acceptance":
        assert accept(client, mid, subject).status_code == 200
        assert (
            client.put(
                f"/v1/organizer/events/{EVENT_A}/staff/{mid}",
                headers=headers(),
                json={"eventRole": "photographer"},
            ).status_code
            == 200
        )
    if operation == "reinvitation":
        assert (
            client.patch(
                f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
                headers=headers(),
                json={"status": "revoked"},
            ).status_code
            == 200
        )

    def snapshot():
        return (
            sql(
                "SELECT status,role,invitation_revision FROM marathon.organization_memberships "
                "WHERE id=%s",
                (UUID(mid),),
            ),
            sql(
                "SELECT event_id,event_role,status FROM marathon.event_staff_assignments "
                "WHERE membership_id=%s ORDER BY event_id",
                (UUID(mid),),
            ),
            sql(
                "SELECT id FROM marathon.audit_events WHERE resource_id=%s ORDER BY id",
                (UUID(mid),),
            ),
        )

    module = service if operation == "acceptance" else router
    original = module.record_audit

    def insert_then_fail(*args, **kwargs):
        original(*args, **kwargs)  # INSERT succeeds in the real transaction, then abort.
        raise RuntimeError("synthetic failure after audit insert")

    def mutate():
        if operation == "acceptance":
            return accept(client, mid, subject)
        if operation == "reinvitation":
            return invite(client, email, "photographer")
        if operation == "assignment":
            return client.put(
                f"/v1/organizer/events/{EVENT_OTHER}/staff/{mid}",
                headers=headers(),
                json={"eventRole": "photographer"},
            )
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
            headers=headers(),
            json={"status": "revoked"} if operation == "revocation" else {"role": "viewer"},
        )

    before = snapshot()
    with monkeypatch.context() as patch:
        patch.setattr(module, "record_audit", insert_then_fail)
        assert mutate().status_code == 500
    assert snapshot() == before
    assert mutate().status_code in {200, 201}


@pytest.mark.parametrize("operation", ["assignment", "revocation"])
@pytest.mark.parametrize("event_first", [True, False])
def test_event_edit_and_staff_writes_have_no_fk_deadlock(onboarding, operation, event_first):
    client, invitation, _, _ = onboarding
    mid, subject, _ = invitation()
    assert accept(client, mid, subject).status_code == 200
    if operation == "revocation":
        assert (
            client.put(
                f"/v1/organizer/events/{EVENT_A}/staff/{mid}",
                headers=headers(),
                json={"eventRole": "photographer"},
            ).status_code
            == 200
        )
    original_name = sql("SELECT name FROM marathon.events WHERE id=%s", (EVENT_A,))[0][0]
    event_audits = sql(
        "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s "
        "AND action='event.updated'",
        (EVENT_A,),
    )[0][0]

    def edit():
        # Independent owner remains authorized; P2-020 now takes the organization
        # lock before the event, serializing these API calls before FK/audit writes.
        return client.patch(
            f"/v1/organizer/events/{EVENT_A}",
            headers=headers(),
            json={"name": "Synthetic concurrency edit"},
        )

    def staff():
        if operation == "assignment":
            return client.put(
                f"/v1/organizer/events/{EVENT_A}/staff/{mid}",
                headers=headers(),
                json={"eventRole": "photographer"},
            )
        return client.patch(
            f"/v1/organizer/organizations/{ORG_A}/members/{mid}",
            headers=headers(),
            json={"status": "revoked"},
        )

    try:
        ordered = (edit, staff) if event_first else (staff, edit)
        results = locked_race(client, *ordered)
        assert [r.status_code for r in results] == [200, 200]
        assert sql("SELECT name FROM marathon.events WHERE id=%s", (EVENT_A,)) == [
            ("Synthetic concurrency edit",)
        ]
        assert sql(
            "SELECT count(*) FROM marathon.audit_events WHERE resource_id=%s "
            "AND action='event.updated'",
            (EVENT_A,),
        ) == [(event_audits + 1,)]
        assert audit_count(mid, "staff_assignment.saved") == 1
        if operation == "revocation":
            assert audit_count(mid, "membership.updated") == 1
            assert audit_count(mid, "staff_assignment.invalidated") == 1
            assert (
                client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers(subject)).status_code
                == 404
            )
            assert sql(
                "SELECT count(*) FROM marathon.event_staff_assignments "
                "WHERE membership_id=%s AND status='active'",
                (UUID(mid),),
            ) == [(0,)]
        else:
            assert (
                client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers(subject)).status_code
                == 200
            )
    finally:
        sql("UPDATE marathon.events SET name=%s WHERE id=%s", (original_name, EVENT_A))
