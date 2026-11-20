"""Event workspace (P2-009) through the scoped app LOGIN role."""

import os
from io import BytesIO
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_A, ORG_B, TestVerifier
from fastapi.testclient import TestClient
from PIL import Image

from marathon_api.main import create_app

SEEDED_EVENTS = [EVENT_A, EVENT_B, EVENT_OTHER]


def synthetic_image(format):
    output = BytesIO()
    Image.new("RGB", (4, 4), "blue").save(output, format=format)
    return output.getvalue()


PNG = synthetic_image("PNG")
JPEG = synthetic_image("JPEG")


def headers(token="owner-a"):
    return {"Authorization": f"Bearer {token}"}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def events_client(settings, seeded, tmp_path):
    app = create_app(
        settings.model_copy(update={"branding_storage_dir": str(tmp_path)}),
        verifier=TestVerifier(),
    )
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    # Keep shared fixtures exact: test_foundation asserts Org A's event set.
    created = "SELECT id FROM marathon.events WHERE id <> ALL(%s)"
    sql("DELETE FROM marathon.event_checkpoints")
    sql("DELETE FROM marathon.event_races")
    sql(f"DELETE FROM marathon.audit_events WHERE event_id IN ({created})", (SEEDED_EVENTS,))
    sql("DELETE FROM marathon.events WHERE id <> ALL(%s)", (SEEDED_EVENTS,))
    sql(
        "UPDATE marathon.events SET logo_object_key=NULL, cover_object_key=NULL, "
        "brand_primary_color=NULL"
    )


def create(client, org=ORG_A, token="owner-a", **fields):
    body = {
        "id": str(uuid4()),
        "organizationId": str(org),
        "name": "Synthetic Run",
        "slug": f"run-{uuid4().hex[:8]}",
        **fields,
    }
    return client.post("/v1/organizer/events", json=body, headers=headers(token))


def test_organizer_creates_two_separate_events(events_client):
    first, second = create(events_client), create(events_client, startsAt="2026-12-01T05:00:00Z")
    assert first.status_code == second.status_code == 201
    assert first.json()["status"] == "draft" and first.json()["timezoneName"] == "Asia/Karachi"
    assert first.json()["id"] != second.json()["id"]
    listed = events_client.get(
        f"/v1/organizer/events?organizationId={ORG_A}", headers=headers()
    ).json()["items"]
    assert {first.json()["id"], second.json()["id"]} <= {item["id"] for item in listed}

    slug = first.json()["slug"]
    assert create(events_client, id=first.json()["id"]).status_code == 409
    assert create(events_client, slug=slug).status_code == 409
    assert create(events_client, org=ORG_B, token="owner-b", slug=slug).status_code == 201
    assert create(events_client, timezoneName="Mars/Olympus").status_code == 422
    assert create(events_client, galleryMode="auction").status_code == 422
    assert create(events_client, status="published").status_code == 422
    assert create(events_client, token="photographer-a").status_code == 403
    assert create(events_client, token="owner-b").status_code == 403


def test_event_updates(events_client):
    event = create(events_client).json()
    path = f"/v1/organizer/events/{event['id']}"
    response = events_client.patch(
        path,
        json={"name": "Renamed", "brandPrimaryColor": "#1a2b3c", "locationLabel": None},
        headers=headers(),
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["brandPrimaryColor"] == "#1A2B3C"
    for body in [{}, {"name": None}, {"brandPrimaryColor": "red"}, {"status": "published"}]:
        assert events_client.patch(path, json=body, headers=headers()).status_code == 422
    other = create(events_client).json()
    assert (
        events_client.patch(path, json={"slug": other["slug"]}, headers=headers()).status_code
        == 409
    )
    assert (
        events_client.patch(
            f"/v1/organizer/events/{EVENT_A}", json={"name": "x"}, headers=headers("photographer-a")
        ).status_code
        == 403
    )
    assert (
        events_client.patch(path, json={"name": "x"}, headers=headers("owner-b")).status_code == 404
    )


def test_publication_lifecycle(events_client):
    event = create(events_client).json()
    status = f"/v1/organizer/events/{event['id']}/status"
    assert (
        events_client.post(status, json={"status": "published"}, headers=headers()).status_code
        == 409
    )
    events_client.patch(
        f"/v1/organizer/events/{event['id']}",
        json={"startsAt": "2026-12-01T05:00:00Z"},
        headers=headers(),
    )
    published = events_client.post(status, json={"status": "published"}, headers=headers())
    assert published.status_code == 200
    assert published.json()["status"] == "published" and published.json()["publishedAt"]
    draft = events_client.post(status, json={"status": "draft"}, headers=headers())
    assert draft.json()["status"] == "draft" and draft.json()["publishedAt"] is None
    events_client.post(status, json={"status": "published"}, headers=headers())
    assert (
        events_client.post(status, json={"status": "archived"}, headers=headers()).status_code
        == 200
    )
    for target in ["published", "draft", "archived"]:
        assert (
            events_client.post(status, json={"status": target}, headers=headers()).status_code
            == 409
        )
    assert (
        events_client.post(status, json={"status": "review"}, headers=headers()).status_code == 422
    )
    assert (
        events_client.post(
            f"/v1/organizer/events/{EVENT_A}/status",
            json={"status": "published"},
            headers=headers("photographer-a"),
        ).status_code
        == 403
    )
    changes = sql(
        "SELECT safe_metadata->>'from', safe_metadata->>'to' FROM marathon.audit_events "
        "WHERE event_id=%s AND action='event.status_changed' ORDER BY occurred_at, id",
        (event["id"],),
    )
    assert changes == [
        ("draft", "published"),
        ("published", "draft"),
        ("draft", "published"),
        ("published", "archived"),
    ]


def test_branding(events_client, client, tmp_path):
    logo = f"/v1/organizer/events/{EVENT_A}/branding/logo"
    png = {**headers(), "Content-Type": "image/png"}
    assert client.put(logo, content=PNG, headers=png).status_code == 503
    response = events_client.put(logo, content=PNG, headers=png)
    assert response.status_code == 200, response.text
    assert response.json()["hasLogo"] is True and response.json()["hasCover"] is False
    assert "objectKey" not in response.text and "branding/" not in response.text

    fetched = events_client.get(logo, headers=headers("photographer-a"))
    assert fetched.status_code == 200
    with Image.open(BytesIO(fetched.content)) as image:
        assert image.size == (4, 4) and image.format == "PNG"
    assert fetched.headers["content-type"] == "image/png"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    assert events_client.get(logo, headers=headers("owner-b")).status_code == 404
    assert (
        events_client.get(
            f"/v1/organizer/events/{EVENT_A}/branding/cover", headers=headers()
        ).status_code
        == 404
    )
    stored = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(stored) == 1 and stored[0].read_bytes() == fetched.content

    cover = f"/v1/organizer/events/{EVENT_A}/branding/cover"
    assert (
        events_client.put(
            cover, content=JPEG, headers={**headers(), "Content-Type": "image/jpeg"}
        ).status_code
        == 200
    )
    assert (
        events_client.put(
            cover, content=b"<svg/>", headers={**headers(), "Content-Type": "image/svg+xml"}
        ).status_code
        == 415
    )
    assert (
        events_client.put(
            cover, content=b"<html>", headers={**headers(), "Content-Type": "text/html"}
        ).status_code
        == 415
    )
    assert events_client.put(cover, content=JPEG, headers=png).status_code == 422
    too_big = PNG + b"\x00" * (2 * 1024 * 1024)
    assert events_client.put(cover, content=too_big, headers=png).status_code == 413

    # Chunked upload without Content-Length: the streaming limit must still apply.
    def chunks():
        yield PNG
        for _ in range(33):
            yield b"\x00" * (64 * 1024)

    assert events_client.put(cover, content=chunks(), headers=png).status_code == 413
    assert (
        events_client.put(
            cover, content=PNG, headers={**png, **headers("photographer-a")}
        ).status_code
        == 403
    )
    assert (
        events_client.put(
            f"/v1/organizer/events/{EVENT_A}/branding/banner", content=PNG, headers=png
        ).status_code
        == 422
    )


def test_branding_webp_and_malformed_regression(events_client, tmp_path):
    path = f"/v1/organizer/events/{EVENT_A}/branding/cover"
    webp = {**headers(), "Content-Type": "image/webp"}
    data = synthetic_image("WEBP") + b"synthetic trailing payload"
    response = events_client.put(path, content=data, headers=webp)
    assert response.status_code == 200, response.text
    fetched = events_client.get(path, headers=headers("photographer-a"))
    assert fetched.status_code == 200 and fetched.headers["content-type"] == "image/webp"
    assert b"synthetic trailing payload" not in fetched.content
    with Image.open(BytesIO(fetched.content)) as image:
        assert image.format == "WEBP" and image.size == (4, 4)
    files_before = set(tmp_path.rglob("*.webp"))
    for kind, malformed in (
        ("image/png", b"\x89PNG\r\n\x1a\n" + b"\0" * 64),
        ("image/webp", b"RIFF\0\0\0\0WEBP"),
        ("image/jpeg", b"\xff\xd8\xff\xe0" + b"\0" * 64),
    ):
        response = events_client.put(
            path, content=malformed, headers={**headers(), "Content-Type": kind}
        )
        assert response.status_code == 422
        assert "branding/" not in response.text
    assert set(tmp_path.rglob("*.webp")) == files_before
    assert events_client.get(path, headers=headers()).content == fetched.content


def test_races_and_checkpoints(events_client):
    races = f"/v1/organizer/events/{EVENT_A}/races"
    race = events_client.post(
        races,
        json={"code": "full-42k", "name": "Full marathon", "distanceM": 42195},
        headers=headers(),
    )
    assert race.status_code == 201, race.text
    race_id = race.json()["id"]
    assert (
        events_client.post(
            races, json={"code": "full-42k", "name": "Again"}, headers=headers()
        ).status_code
        == 409
    )
    assert (
        events_client.post(
            races, json={"code": "Full 42K", "name": "Bad"}, headers=headers()
        ).status_code
        == 422
    )
    assert (
        events_client.post(
            races, json={"code": "ten-k", "name": "10K"}, headers=headers("photographer-a")
        ).status_code
        == 403
    )

    checkpoint = events_client.post(
        f"{races}/{race_id}/checkpoints",
        json={"name": "Halfway", "distanceM": 21097},
        headers=headers(),
    )
    assert checkpoint.status_code == 201
    listed = events_client.get(races, headers=headers("photographer-a"))
    assert listed.status_code == 200
    assert listed.json()["items"][0]["checkpoints"][0]["name"] == "Halfway"
    assert events_client.get(races, headers=headers("owner-b")).status_code == 404

    cp_path = f"/v1/organizer/events/{EVENT_A}/checkpoints/{checkpoint.json()['id']}"
    assert (
        events_client.patch(cp_path, json={"name": "Midpoint"}, headers=headers()).json()["name"]
        == "Midpoint"
    )
    assert (
        events_client.patch(
            f"/v1/organizer/events/{EVENT_OTHER}/checkpoints/{checkpoint.json()['id']}",
            json={"name": "x"},
            headers=headers(),
        ).status_code
        == 404
    )

    race_path = f"{races}/{race_id}"
    assert (
        events_client.patch(race_path, json={"code": "renamed"}, headers=headers()).status_code
        == 422
    )
    assert (
        events_client.patch(
            f"/v1/organizer/events/{EVENT_OTHER}/races/{race_id}",
            json={"name": "x"},
            headers=headers(),
        ).status_code
        == 404
    )
    archived = events_client.patch(race_path, json={"status": "archived"}, headers=headers())
    assert archived.status_code == 200 and archived.json()["checkpoints"][0]["name"] == "Midpoint"
    assert (
        events_client.post(
            f"{race_path}/checkpoints", json={"name": "Late"}, headers=headers()
        ).status_code
        == 409
    )
