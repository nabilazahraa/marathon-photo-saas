"""P6-039 integration checks use real PostgreSQL and real service LOGIN roles."""

# ruff: noqa: F811 -- imported pytest fixtures are resolved by their argument names.

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from conftest import EVENT_A, ORG_A, ORG_B
from test_admin import (  # noqa: F401, F811 - shared real-PostgreSQL fixtures
    ADMIN_USER,
    admin_client,
    headers,
    platform_admin,
    provisioner,
    sql,
)

ROUTES = [
    "/v1/admin/overview",
    "/v1/admin/events",
    f"/v1/admin/organizations/{ORG_A}/overview",
    f"/v1/admin/organizations/{ORG_A}/details",
    f"/v1/admin/organizations/{ORG_A}/staff",
    f"/v1/admin/events/{EVENT_A}",
    "/v1/admin/activity",
]


@pytest.mark.parametrize(
    "token,status", [(None, 401), ("owner-a", 403), ("photographer-a", 403), ("stranger", 403)]
)
def test_oversight_requires_platform_grant(admin_client, token, status):
    for path in ROUTES:
        response = admin_client.get(path, headers=headers(token) if token else {})
        assert response.status_code == status, (path, response.status_code)
        assert response.headers["cache-control"] == "no-store"
        assert "sql" not in response.text.lower()


def test_admin_without_memberships_sees_both_organizations(admin_client):
    assert (
        sql(
            "SELECT count(*) FROM marathon.organization_memberships WHERE user_id=%s", (ADMIN_USER,)
        )[0][0]
        == 0
    )
    response = admin_client.get("/v1/admin/events", headers=headers())
    assert response.status_code == 200
    items = response.json()["items"]
    assert {str(ORG_A), str(ORG_B)} <= {r["organizationId"] for r in items}
    assert "draft" in {r["status"] for r in items}
    # Oversight does not grant organizer permissions.
    assert admin_client.get(f"/v1/organizer/events/{EVENT_A}", headers=headers()).status_code == 404


def test_event_pagination_filters_and_literal_search(admin_client):
    first = admin_client.get("/v1/admin/events", params={"limit": 1}, headers=headers()).json()
    assert len(first["items"]) == 1 and first["nextCursor"]
    second = admin_client.get(
        "/v1/admin/events", params={"limit": 1, "cursor": first["nextCursor"]}, headers=headers()
    ).json()
    assert second["items"][0]["id"] != first["items"][0]["id"]
    assert second["items"][0]["id"] > first["items"][0]["id"]
    for params in ({"organizationId": str(ORG_A)}, {"q": "Synthetic A"}):
        page = admin_client.get("/v1/admin/events", params=params, headers=headers()).json()
        assert page["items"] and all(r["organizationId"] == str(ORG_A) for r in page["items"])
    assert (
        admin_client.get("/v1/admin/events", params={"q": "%"}, headers=headers()).json()["items"]
        == []
    )
    assert (
        admin_client.get(
            "/v1/admin/events", params={"q": "'; SELECT 1; --"}, headers=headers()
        ).json()["items"]
        == []
    )


def test_suspended_and_archived_events_remain_inspectable(admin_client):
    event_id = uuid4()
    sql(
        "INSERT INTO marathon.events(id,organization_id,name,slug,status) "
        "VALUES(%s,%s,'Archived synthetic','archived-synthetic','archived')",
        (event_id, ORG_B),
    )
    sql("UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (ORG_B,))
    try:
        data = admin_client.get(
            "/v1/admin/events",
            params={"organizationId": str(ORG_B), "status": "archived"},
            headers=headers(),
        ).json()
        row = next(r for r in data["items"] if r["id"] == str(event_id))
        assert row["organizationStatus"] == "suspended"
        response = admin_client.get(f"/v1/admin/events/{event_id}", headers=headers())
        assert response.status_code == 200
        assert response.json()["overview"]["archivedEvents"] == 1
    finally:
        sql("UPDATE marathon.organizations SET status='active' WHERE id=%s", (ORG_B,))


def test_overviews_are_scoped_and_metadata_only(admin_client):
    global_data = admin_client.get("/v1/admin/overview", headers=headers()).json()
    scoped = admin_client.get(f"/v1/admin/organizations/{ORG_A}/overview", headers=headers()).json()
    assert global_data["organizations"] >= 2 and scoped["organizations"] == 1
    assert scoped["registrations"] == 1
    data = admin_client.get(f"/v1/admin/events/{EVENT_A}", headers=headers()).json()
    assert data["event"]["id"] == str(EVENT_A) and data["overview"]["events"] == 1
    serialized = str(data).lower()
    for forbidden in (
        "object_key",
        "objectkey",
        "runner@example",
        "auth_subject",
        "token",
        "face_reference",
    ):
        assert forbidden not in serialized
    staff = admin_client.get(f"/v1/admin/organizations/{ORG_A}/staff", headers=headers()).json()
    assert staff["items"]
    assert not {"email", "authSubject", "userId"} & staff["items"][0].keys()


@pytest.mark.parametrize(
    "path",
    [
        "/v1/admin/events?limit=0",
        "/v1/admin/events?limit=101",
        "/v1/admin/events?status=bogus",
        "/v1/admin/events?cursor=bogus",
        "/v1/admin/activity?cursor=bogus",
        "/v1/admin/activity?cursor=2026-01-01|00000000-0000-4000-8000-000000000001",
    ],
)
def test_invalid_queries_are_bounded(admin_client, path):
    assert admin_client.get(path, headers=headers()).status_code == 422


def test_missing_scope_is_not_found(admin_client):
    for suffix in ("overview", "details", "staff"):
        assert (
            admin_client.get(
                f"/v1/admin/organizations/{uuid4()}/{suffix}", headers=headers()
            ).status_code
            == 404
        )
    assert admin_client.get(f"/v1/admin/events/{uuid4()}", headers=headers()).status_code == 404


def test_revoked_admin_and_inactive_user_are_denied(admin_client):
    sql(
        "UPDATE marathon.platform_admins SET status='revoked',revoked_at=now() WHERE user_id=%s",
        (ADMIN_USER,),
    )
    assert admin_client.get("/v1/admin/overview", headers=headers()).status_code == 403
    sql(
        "UPDATE marathon.platform_admins SET status='active',revoked_at=NULL WHERE user_id=%s",
        (ADMIN_USER,),
    )
    sql("UPDATE marathon.app_users SET status='disabled' WHERE id=%s", (ADMIN_USER,))
    assert admin_client.get("/v1/admin/overview", headers=headers()).status_code == 401


def test_edit_rolls_back_when_its_audit_cannot_be_written(admin_client):
    path = f"/v1/admin/events/{EVENT_A}"
    event = admin_client.get(path, headers=headers()).json()["event"]
    body = edit_payload(event)
    body["name"] = "Must roll back"
    sql("REVOKE INSERT ON marathon.platform_audit_events FROM marathon_platform_admin_resolver")
    try:
        response = admin_client.put(path + "/details", headers=headers(), json=body)
        assert response.status_code == 403
        assert (
            sql("SELECT name FROM marathon.events WHERE id=%s", (EVENT_A,))[0][0] == event["name"]
        )
    finally:
        sql("GRANT INSERT ON marathon.platform_audit_events TO marathon_platform_admin_resolver")


def edit_payload(event):
    return {
        "expectedVersion": event["version"],
        "name": event["name"],
        "startsAt": event["startsAt"],
        "timezoneName": event["timezoneName"],
        "locationLabel": event["locationLabel"],
    }


def test_event_edit_is_audited_and_detects_concurrent_changes(admin_client):
    path = f"/v1/admin/events/{EVENT_A}"
    before = admin_client.get(path, headers=headers()).json()["event"]
    body = edit_payload(before)
    body["name"] = "Platform corrected event"
    response = admin_client.put(path + "/details", headers=headers(), json=body)
    assert response.status_code == 200
    assert response.json()["name"] == body["name"]
    assert response.json()["version"] != before["version"]
    rows = sql(
        "SELECT actor_user_id,safe_metadata FROM marathon.platform_audit_events "
        "WHERE resource_id=%s AND action='event.admin_updated' ORDER BY occurred_at DESC LIMIT 1",
        (EVENT_A,),
    )
    assert rows == [(ADMIN_USER, {"fields": ["name"]})]
    assert admin_client.put(path + "/details", headers=headers(), json=body).status_code == 409
    # No-op saves create no duplicate audit row.
    current = admin_client.get(path, headers=headers()).json()["event"]
    count = sql(
        "SELECT count(*) FROM marathon.platform_audit_events "
        "WHERE resource_id=%s AND action='event.admin_updated'",
        (EVENT_A,),
    )[0][0]
    assert (
        admin_client.put(
            path + "/details", headers=headers(), json=edit_payload(current)
        ).status_code
        == 200
    )
    assert (
        sql(
            "SELECT count(*) FROM marathon.platform_audit_events "
            "WHERE resource_id=%s AND action='event.admin_updated'",
            (EVENT_A,),
        )[0][0]
        == count
    )
    activity = admin_client.get(
        "/v1/admin/activity", params={"eventId": str(EVENT_A)}, headers=headers()
    ).json()
    assert any(row["action"] == "event.admin_updated" for row in activity["items"])
    assert all("safeMetadata" not in row and "actorUserId" not in row for row in activity["items"])


def test_event_edit_refuses_extra_privileges_and_bad_values(admin_client):
    path = f"/v1/admin/events/{EVENT_A}"
    body = edit_payload(admin_client.get(path, headers=headers()).json()["event"])
    for token in ("owner-a", "photographer-a"):
        assert (
            admin_client.put(path + "/details", headers=headers(token), json=body).status_code
            == 403
        )
    for patch in (
        {"organizationId": str(ORG_B)},
        {"status": "published"},
        {"faceSearchEnabled": True},
        {"name": " "},
        {"timezoneName": "not/a-zone"},
        {"startsAt": "2026-12-18T12:00:00"},
    ):
        assert (
            admin_client.put(
                path + "/details", headers=headers(), json={**body, **patch}
            ).status_code
            == 422
        )


def test_activity_cursor_orders_equal_timestamps_without_duplicates(admin_client):
    when = datetime(2026, 12, 18, tzinfo=UTC)
    identifiers = sorted([uuid4(), uuid4(), uuid4()], reverse=True)
    for identifier in identifiers:
        sql(
            "INSERT INTO marathon.platform_audit_events(id,organization_id,action,resource_type,"
            "resource_id,occurred_at,safe_metadata) VALUES(%s,%s,'event.synthetic_test','event',"
            '%s,%s,\'{"secret":"never-shown"}\')',
            (identifier, ORG_A, EVENT_A, when),
        )
    found, cursor = [], None
    for _ in range(30):
        params = {"eventId": str(EVENT_A), "limit": 1}
        if cursor:
            params["cursor"] = cursor
        data = admin_client.get("/v1/admin/activity", params=params, headers=headers()).json()
        for row in data["items"]:
            if row["id"] in {str(i) for i in identifiers}:
                found.append(row["id"])
            assert "never-shown" not in str(row)
        cursor = data["nextCursor"]
        if cursor is None:
            break
    assert found == [str(i) for i in identifiers]
