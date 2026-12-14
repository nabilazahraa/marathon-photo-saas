"""P6-014 staff viewer against real PostgreSQL: memberships and platform-admin status in one call.

The viewer replaces two dashboard calls (GET /v1/organizer/organizations and a probe of
GET /v1/admin/organizations). It must answer exactly what those two answered and grant nothing.
"""

import os
from uuid import uuid4

import psycopg
import pytest
from conftest import ORG_A, ORG_B
from sqlalchemy.exc import OperationalError
from test_admin import platform_admin as _platform_admin  # noqa: F401

from marathon_api import admin

PHOTOGRAPHER_MEMBERSHIP = "12000000-0000-4000-8000-000000000003"


@pytest.fixture
def admin_user(request):
    """An active platform admin without memberships, subject "platform-admin" (test_admin)."""
    return request.getfixturevalue("_platform_admin")


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


def get(client, path, token):
    return client.get(path, headers={"Authorization": f"Bearer {token}"})


def viewer(client, token):
    return get(client, "/v1/organizer/viewer", token)


def old_calls(client, token):
    """What the dashboard asked before: the membership list and the platform-admin probe."""
    organizations = get(client, "/v1/organizer/organizations", token)
    probe = get(client, "/v1/admin/organizations", token)
    assert probe.status_code in {200, 403}
    return organizations, probe.status_code == 200


@pytest.mark.parametrize("token", ["owner-a", "owner-b", "photographer-a", "stranger"])
def test_viewer_answers_what_the_two_old_calls_answered(client, token):
    response = viewer(client, token)
    assert response.status_code == 200, response.text
    organizations, admin = old_calls(client, token)
    assert response.json() == {
        "platformAdmin": admin,
        "organizations": organizations.json()["items"],
    }
    assert response.headers["cache-control"] == "no-store"


def test_viewer_lists_memberships_with_names_and_roles(client):
    assert viewer(client, "owner-a").json() == {
        "platformAdmin": False,
        "organizations": [
            {"organizationId": str(ORG_A), "organizationName": "Synthetic A", "role": "owner"}
        ],
    }
    assert viewer(client, "photographer-a").json()["organizations"] == [
        {"organizationId": str(ORG_A), "organizationName": "Synthetic A", "role": "photographer"}
    ]
    assert viewer(client, "stranger").json() == {"platformAdmin": False, "organizations": []}


def test_platform_admin_with_and_without_a_membership(client, admin_user):
    assert viewer(client, "platform-admin").json() == {"platformAdmin": True, "organizations": []}
    membership = uuid4()
    sql(
        "INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'viewer','active')",
        (membership, ORG_B, admin_user),
    )
    try:
        response = viewer(client, "platform-admin")
        assert response.status_code == 200, response.text
        assert response.json() == {
            "platformAdmin": True,
            "organizations": [
                {"organizationId": str(ORG_B), "organizationName": "Synthetic B", "role": "viewer"}
            ],
        }
        organizations, admin = old_calls(client, "platform-admin")
        assert admin is True and organizations.json()["items"] == response.json()["organizations"]
    finally:
        sql("DELETE FROM marathon.organization_memberships WHERE id=%s", (membership,))


def test_revoked_platform_admin_is_not_an_admin(client, admin_user):
    sql(
        "UPDATE marathon.platform_admins SET status='revoked', revoked_at=now() WHERE user_id=%s",
        (admin_user,),
    )
    try:
        assert viewer(client, "platform-admin").json() == {
            "platformAdmin": False,
            "organizations": [],
        }
    finally:
        sql(
            "UPDATE marathon.platform_admins SET status='active', revoked_at=NULL WHERE user_id=%s",
            (admin_user,),
        )


class _DriverError(Exception):
    """Stands in for the database driver's error; the API reads only its SQLSTATE."""

    def __init__(self, sqlstate):
        super().__init__("synthetic-database-detail")
        self.sqlstate = sqlstate


@pytest.mark.parametrize("sqlstate", ["57014", "55P03", "XX000"])
def test_a_failed_admin_check_fails_the_request(client, admin_user, monkeypatch, sqlstate):
    """Only the admin check's own refusal (42501) reads as "not an admin". A statement timeout, a
    lock wait or any other database error answers 503, so a real platform admin never loses the
    Platform admin navigation to a passing fault, and no database detail reaches the response."""

    def failing_check(session, actor):
        raise OperationalError("SELECT 1", {}, _DriverError(sqlstate))

    monkeypatch.setattr(admin, "_require_admin", failing_check)
    for token in ("platform-admin", "owner-a"):
        response = viewer(client, token)
        assert response.status_code == 503, response.text
        assert "synthetic-database-detail" not in response.text
        assert "platformAdmin" not in response.text


def test_revoked_membership_is_not_listed(client):
    sql(
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
        (PHOTOGRAPHER_MEMBERSHIP,),
    )
    assert viewer(client, "photographer-a").json() == {"platformAdmin": False, "organizations": []}


def test_suspended_organization_matches_the_membership_list(client):
    sql("UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (ORG_A,))
    response = viewer(client, "owner-a")
    organizations, _ = old_calls(client, "owner-a")
    assert response.status_code == organizations.status_code
    if response.status_code == 200:
        assert response.json()["organizations"] == organizations.json()["items"]


def test_unknown_token_disabled_user_and_no_token_are_refused(client):
    assert client.get("/v1/organizer/viewer").status_code == 401
    assert viewer(client, "not-a-staff-token").status_code == 401
    sql("UPDATE marathon.app_users SET status='disabled' WHERE auth_subject='owner-a'")
    response = viewer(client, "owner-a")
    assert response.status_code == 401
    assert "Synthetic" not in response.text
