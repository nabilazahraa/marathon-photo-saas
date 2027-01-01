"""Public event directory (P2-012) through the scoped public LOGIN role. No authentication."""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
import yaml
from conftest import (
    EVENT_A,
    EVENT_B,
    EVENT_OTHER,
    ORG_A,
    ORG_B,
    TestVerifier,
    approve_events,
)
from fastapi.testclient import TestClient
from openapi_schema_validator import OAS30Validator

from marathon_api.main import create_app

SEEDED_EVENTS = [EVENT_A, EVENT_B, EVENT_OTHER]


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def public_client(client):
    yield client
    created = "SELECT id FROM marathon.events WHERE id <> ALL(%s)"
    sql(
        f"DELETE FROM marathon.event_gallery_settings WHERE event_id IN ({created})",
        (SEEDED_EVENTS,),
    )
    sql(f"DELETE FROM marathon.audit_events WHERE event_id IN ({created})", (SEEDED_EVENTS,))
    sql("DELETE FROM marathon.events WHERE id <> ALL(%s)", (SEEDED_EVENTS,))


def event(client, name, *, org=ORG_A, token="owner-a", starts=None, status="published"):
    auth = {"Authorization": f"Bearer {token}"}
    body = {
        "id": str(uuid4()),
        "organizationId": str(org),
        "name": name,
        "slug": f"pub-{uuid4().hex[:8]}",
    }
    if starts:
        body["startsAt"] = starts
    created = client.post("/v1/organizer/events", json=body, headers=auth)
    assert created.status_code == 201, created.text
    path = f"/v1/organizer/events/{body['id']}/status"
    if status in {"published", "archived"}:
        assert client.post(path, json={"status": "published"}, headers=auth).status_code == 200
        approve_events()
    if status == "archived":
        assert client.post(path, json={"status": "archived"}, headers=auth).status_code == 200
    return body["id"]


def public_ids(client, **params):
    response = client.get("/v1/events", params=params)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_directory_shows_published_events_only(public_client):
    draft = event(public_client, "Draft City Run", status="draft")
    december = event(public_client, "December Marathon", starts="2026-12-01T04:00:00Z")
    november = event(public_client, "November 10K", starts="2026-11-01T04:00:00Z")
    archived = event(public_client, "Old Run", starts="2025-11-01T04:00:00Z", status="archived")
    other_org = event(
        public_client, "Org B Run", org=ORG_B, token="owner-b", starts="2026-10-01T04:00:00Z"
    )

    ids = public_ids(public_client)
    assert ids == [december, november, other_org]  # newest first; seeded events are drafts
    assert draft not in ids and archived not in ids

    card = public_client.get(f"/v1/events/{december}").json()
    assert (card["organizerName"], card["organizerSlug"]) == ("Synthetic A", "synthetic-a")
    assert card["status"] == "published"
    assert not {"organizationId", "logoObjectKey", "coverObjectKey"} & card.keys()
    for hidden in [draft, archived, str(EVENT_A), str(uuid4())]:
        assert public_client.get(f"/v1/events/{hidden}").status_code == 404

    # A suspended organization disappears from the directory (client fixture restores it).
    sql("UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (ORG_B,))
    assert other_org not in public_ids(public_client)
    assert public_client.get(f"/v1/events/{other_org}").status_code == 404


def test_filters_and_pagination(public_client):
    first = event(public_client, "Lahore Marathon", starts="2026-12-10T04:00:00Z")
    second = event(public_client, "Karachi 50% Run", starts="2026-12-05T04:00:00Z")
    third = event(public_client, "Islamabad Trail", starts="2026-11-20T04:00:00Z")

    assert public_ids(public_client, name="lahore") == [first]
    assert public_ids(public_client, name="50%") == [second]
    assert public_ids(public_client, name="%") == [second]  # literal, not a wildcard
    assert public_ids(public_client, name="_") == []
    assert public_ids(
        public_client, startsFrom="2026-12-01T00:00:00Z", startsBefore="2026-12-07T00:00:00Z"
    ) == [second]

    walked, cursor = [], None
    while True:
        params = {"limit": 1, **({"cursor": cursor} if cursor else {})}
        page = public_client.get("/v1/events", params=params).json()
        walked += [item["id"] for item in page["items"]]
        cursor = page["nextCursor"]
        if not cursor:
            break
    assert walked == public_ids(public_client) == [first, second, third]

    for bad in [{"cursor": "not-a-cursor"}, {"limit": 0}, {"limit": 51}, {"startsFrom": "x"}]:
        assert public_client.get("/v1/events", params=bad).status_code == 422


def test_payloads_match_v0_4_contract(public_client):
    published = event(public_client, "Contract Run", starts="2026-12-01T04:00:00Z")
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

    OAS30Validator(resolve(schemas["EventPage"])).validate(public_client.get("/v1/events").json())
    OAS30Validator(resolve(schemas["PublicEvent"])).validate(
        public_client.get(f"/v1/events/{published}").json()
    )


def test_directory_shows_prepaid_galleries(public_client):
    """P4-002 follow-up (migration 0029): prepaid shows as prepaid, as in the staff views."""
    free = event(public_client, "Free Run", starts="2026-12-03T04:00:00Z")
    prepaid = event(public_client, "Prepaid Run", starts="2026-12-02T04:00:00Z")
    paid = event(public_client, "Paid Run", starts="2026-12-01T04:00:00Z")
    other = event(
        public_client, "Org B Prepaid", org=ORG_B, token="owner-b", starts="2026-11-30T04:00:00Z"
    )
    sql("UPDATE marathon.events SET gallery_mode='free' WHERE id=%s", (free,))
    sql(
        "INSERT INTO marathon.event_gallery_settings(organization_id, event_id, prepaid) "
        "VALUES (%s,%s,true),(%s,%s,true),(%s,%s,false),(%s,%s,true)",
        (ORG_A, free, ORG_A, prepaid, ORG_A, paid, ORG_B, other),
    )

    items = public_client.get("/v1/events").json()["items"]
    modes = {item["id"]: item["galleryMode"] for item in items}
    assert modes == {free: "free", prepaid: "prepaid", paid: "paid", other: "prepaid"}
    for event_id, mode in modes.items():
        assert public_client.get(f"/v1/events/{event_id}").json()["galleryMode"] == mode
    contract = yaml.safe_load(
        (
            Path(__file__).resolve().parents[3] / "docs/api/marathon_photo_openapi_v0_27.yaml"
        ).read_text()
    )["components"]["schemas"]
    public_event = dict(contract["PublicEvent"])
    public_event["properties"] = {
        key: {"type": "string"} if "$ref" in value else value
        for key, value in public_event["properties"].items()
    }
    OAS30Validator(public_event).validate(public_client.get(f"/v1/events/{prepaid}").json())

    # A suspended organization's prepaid event disappears, and the others are unaffected.
    sql("UPDATE marathon.organizations SET status='suspended' WHERE id=%s", (ORG_B,))
    assert public_client.get(f"/v1/events/{other}").status_code == 404
    items = public_client.get("/v1/events").json()["items"]
    assert {item["id"]: item["galleryMode"] for item in items} == {
        free: "free",
        prepaid: "prepaid",
        paid: "paid",
    }


def test_without_public_principal_routes_are_unavailable(settings, seeded):
    app = create_app(settings.model_copy(update={"public_dsn": None}), verifier=TestVerifier())
    with TestClient(app, base_url="https://testserver") as local:
        assert local.get("/v1/events").status_code == 503
        assert local.get(f"/v1/events/{uuid4()}").status_code == 503
        assert local.get("/health/ready").status_code == 200
