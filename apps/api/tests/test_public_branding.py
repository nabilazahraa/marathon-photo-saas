"""Event branding for runners (migration 0035): the public event view says whether a
published event has a logo or cover, and an unauthenticated route streams them. Drafts,
archived events, unknown kinds and missing images all answer the same 404, and no
response carries the object key."""

import hashlib
import json
import os
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_B, TestVerifier, approve_events
from fastapi.testclient import TestClient
from test_events import JPEG, PNG, headers

from marathon_api.main import create_app
from marathon_api.routers import events as events_router
from marathon_api.routers.public import ImageCache, servable_extension

SEEDED = [EVENT_A, EVENT_B, EVENT_OTHER]


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def app_client(settings, seeded, tmp_path):
    app = create_app(
        settings.model_copy(update={"branding_storage_dir": str(tmp_path)}),
        verifier=TestVerifier(),
    )
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    created = "SELECT id FROM marathon.events WHERE id <> ALL(%s)"
    sql(f"DELETE FROM marathon.audit_events WHERE event_id IN ({created})", (SEEDED,))
    sql("DELETE FROM marathon.events WHERE id <> ALL(%s)", (SEEDED,))
    sql("UPDATE marathon.events SET logo_object_key=NULL, cover_object_key=NULL")


def new_event(client, *, token="owner-a", org=None, status="published"):
    body = {
        "id": str(uuid4()),
        "name": "Branded Run",
        "slug": f"brand-{uuid4().hex[:8]}",
        "startsAt": "2026-12-01T04:00:00Z",
    }
    if org is not None:
        body["organizationId"] = str(org)
    else:
        body["organizationId"] = sql(
            "SELECT organization_id::text FROM marathon.events WHERE id = %s", (EVENT_A,)
        )[0][0]
    assert client.post("/v1/organizer/events", json=body, headers=headers(token)).status_code == 201
    path = f"/v1/organizer/events/{body['id']}/status"
    for step in {"draft": [], "published": ["published"], "archived": ["published", "archived"]}[
        status
    ]:
        assert client.post(path, json={"status": step}, headers=headers(token)).status_code == 200
        approve_events()
    return body["id"]


def upload(client, event_id, kind, data=PNG, content_type="image/png", token="owner-a"):
    response = client.put(
        f"/v1/organizer/events/{event_id}/branding/{kind}",
        content=data,
        headers={**headers(token), "Content-Type": content_type},
    )
    assert response.status_code == 200, response.text
    approve_events()


def keys(event_id):
    return sql(
        "SELECT logo_object_key, cover_object_key FROM marathon.events WHERE id = %s",
        (event_id,),
    )[0]


def assert_no_key(response, event_id):
    for key in keys(event_id):
        if key:
            assert key not in response.text
            assert key.rsplit("/", 1)[-1] not in response.text
    assert "branding/" not in response.text
    assert "objectKey" not in response.text


def test_published_event_view_says_which_images_exist(app_client):
    event_id = new_event(app_client)
    view = app_client.get(f"/v1/events/{event_id}").json()
    assert (view["hasLogo"], view["hasCover"]) == (False, False)
    assert (view["logoVersion"], view["coverVersion"]) == (None, None)

    upload(app_client, event_id, "logo")
    upload(app_client, event_id, "cover", JPEG, "image/jpeg")
    response = app_client.get(f"/v1/events/{event_id}")
    view = response.json()
    assert (view["hasLogo"], view["hasCover"]) == (True, True)
    logo_key, cover_key = keys(event_id)
    assert view["logoVersion"] == hashlib.md5(logo_key.encode()).hexdigest()[:16]
    assert view["coverVersion"] == hashlib.md5(cover_key.encode()).hexdigest()[:16]
    assert_no_key(response, event_id)

    listing = app_client.get("/v1/events")
    item = next(i for i in listing.json()["items"] if i["id"] == event_id)
    assert (item["hasLogo"], item["hasCover"]) == (True, True)
    assert item["logoVersion"] == view["logoVersion"]
    assert_no_key(listing, event_id)

    # A new upload changes the version; the old one is gone.
    upload(app_client, event_id, "logo")
    assert app_client.get(f"/v1/events/{event_id}").json()["logoVersion"] != view["logoVersion"]


def test_published_images_stream_without_authentication(app_client):
    event_id = new_event(app_client)
    upload(app_client, event_id, "logo")
    upload(app_client, event_id, "cover", JPEG, "image/jpeg")
    version = app_client.get(f"/v1/events/{event_id}").json()["logoVersion"]

    logo = app_client.get(f"/v1/events/{event_id}/branding/logo", params={"v": version})
    assert logo.status_code == 200
    assert logo.headers["content-type"] == "image/png"
    assert logo.headers["x-content-type-options"] == "nosniff"
    # A browser keeps it a year; shared caches a day, so a removed image leaves the CDN.
    assert logo.headers["cache-control"] == "public, max-age=31536000, s-maxage=86400, immutable"
    assert logo.content.startswith(b"\x89PNG")
    assert_no_key(logo, event_id)
    for name, value in logo.headers.items():
        assert "branding/" not in value, name

    # Without the current version the answer may change at the next upload: cached briefly.
    for params in ({}, {"v": "0" * 16}):
        stale = app_client.get(f"/v1/events/{event_id}/branding/logo", params=params)
        assert stale.status_code == 200
        assert stale.headers["cache-control"] == "public, max-age=300"

    cover = app_client.get(f"/v1/events/{event_id}/branding/cover")
    assert cover.status_code == 200 and cover.headers["content-type"] == "image/jpeg"


def test_unpublished_missing_and_unknown_all_answer_the_same_404(app_client):
    draft = new_event(app_client, status="draft")
    archived = new_event(app_client, status="archived")
    published = new_event(app_client)
    for event_id in (draft, archived):
        # Staff upload works for any status; the public route still refuses.
        upload(app_client, event_id, "logo")
    upload(app_client, published, "logo")

    refused = [
        f"/v1/events/{draft}/branding/logo",
        f"/v1/events/{archived}/branding/logo",
        f"/v1/events/{uuid4()}/branding/logo",
        f"/v1/events/{published}/branding/cover",  # no cover uploaded
        f"/v1/events/{published}/branding/banner",
        f"/v1/events/{published}/branding/LOGO",
    ]
    bodies = set()
    for path in refused:
        response = app_client.get(path)
        assert response.status_code == 404, path
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
        body.pop("requestId")
        bodies.add(json.dumps(body, sort_keys=True))
    assert len(bodies) == 1  # nothing tells a draft from a missing event
    for event_id in (draft, archived):
        assert app_client.get(f"/v1/events/{event_id}").status_code == 404


def test_only_this_events_image_of_this_kind_is_ever_served(app_client, tmp_path):
    """Whatever the row holds, the public route streams only a branding file of the requested
    kind under this event: a preview key, another kind's file or another event's file is the
    same 404, even when the file exists."""
    event_id = new_event(app_client)
    other = new_event(app_client)
    upload(app_client, event_id, "logo")
    upload(app_client, event_id, "cover", JPEG, "image/jpeg")
    upload(app_client, other, "logo")
    logo_key, cover_key = keys(event_id)
    org = logo_key.split("/")[1]
    preview = f"previews/{org}/{event_id}/{uuid4().hex}.jpg"
    (tmp_path / preview).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / preview).write_bytes(JPEG)
    expected = app_client.get(f"/v1/events/{uuid4()}/branding/logo").json()
    expected.pop("requestId")
    for stored in (
        preview,
        cover_key,
        keys(other)[0],
        f"branding/{org}/{event_id}/logo-x.gif",
        f"branding/{org}/{event_id}/logo-x/y.png",
        # Passes the route's own check but not storage's key format: still the same 404.
        f"branding/{org}/{event_id}/logo-x.png",
    ):
        sql("UPDATE marathon.events SET logo_object_key = %s WHERE id = %s", (stored, event_id))
        approve_events()
        response = app_client.get(f"/v1/events/{event_id}/branding/logo")
        assert response.status_code == 404, stored
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
        body.pop("requestId")
        assert body == expected
    sql("UPDATE marathon.events SET logo_object_key = %s WHERE id = %s", (logo_key, event_id))
    approve_events()
    assert app_client.get(f"/v1/events/{event_id}/branding/logo").status_code == 200


def test_servable_extension_accepts_only_this_events_file_of_this_kind():
    org, event, other = uuid4(), uuid4(), uuid4()
    name = uuid4().hex
    folder = f"branding/{org}/{event}/"
    assert servable_extension(f"{folder}logo-{name}.png", org, event, "logo") == "png"
    assert servable_extension(f"{folder}cover-{name}.jpg", org, event, "cover") == "jpg"
    for key, kind in (
        (f"{folder}cover-{name}.jpg", "logo"),  # another kind
        (f"{folder}logo-x/{name}.png", "logo"),  # deeper in the tree
        (f"{folder}logo-x/../logo-{name}.png", "logo"),
        (f"{folder}logo-{name}.gif", "logo"),  # unknown extension
        (f"{folder}logo-{name}", "logo"),  # no extension
        (f"previews/{org}/{event}/{name}.jpg", "logo"),
        (f"branding/{org}/{other}/logo-{name}.png", "logo"),  # another event
        (f"branding/{other}/{event}/logo-{name}.png", "logo"),  # another organization
        (f"x/{folder}logo-{name}.png", "logo"),
    ):
        assert servable_extension(key, org, event, kind) is None, key


def test_public_image_cache_is_bounded_and_keyed_by_object():
    cache = ImageCache(10)
    cache.put("a", b"12345")
    cache.put("b", b"12345")
    assert cache.get("a") == b"12345"  # a is now most recent
    cache.put("c", b"12345")  # evicts b, the least recently used
    assert (cache.get("a"), cache.get("b"), cache.get("c")) == (b"12345", None, b"12345")
    cache.put("big", b"x" * 11)  # larger than the whole cache: never kept
    assert cache.get("big") is None
    assert cache.get("a") == b"12345"


def test_a_removed_image_is_refused_even_when_cached(app_client, tmp_path):
    """The cache saves a storage read, never the database check."""
    event_id = new_event(app_client)
    upload(app_client, event_id, "logo")
    assert app_client.get(f"/v1/events/{event_id}/branding/logo").status_code == 200
    for path in tmp_path.rglob("logo-*"):
        path.unlink()  # a second read is served from the cache, not storage
    assert app_client.get(f"/v1/events/{event_id}/branding/logo").status_code == 200
    path = f"/v1/organizer/events/{event_id}/branding/logo"
    assert app_client.delete(path, headers=headers()).status_code == 200
    assert app_client.get(f"/v1/events/{event_id}/branding/logo").status_code == 404
    new_status = f"/v1/organizer/events/{event_id}/status"
    upload(app_client, event_id, "logo")
    assert app_client.get(f"/v1/events/{event_id}/branding/logo").status_code == 200
    assert (
        app_client.post(new_status, json={"status": "archived"}, headers=headers()).status_code
        == 200
    )
    assert app_client.get(f"/v1/events/{event_id}/branding/logo").status_code == 404


def test_an_assigned_photographer_cannot_change_branding(app_client):
    upload(app_client, EVENT_A, "logo")
    before = keys(EVENT_A)
    path = f"/v1/organizer/events/{EVENT_A}/branding/logo"
    assert app_client.delete(path, headers=headers("photographer-a")).status_code == 403
    replaced = app_client.put(
        path, content=PNG, headers={**headers("photographer-a"), "Content-Type": "image/png"}
    )
    assert replaced.status_code == 403
    assert keys(EVENT_A) == before


def test_other_organizations_published_event_is_served_by_its_own_id(app_client):
    """Org scoping comes from the event: Org B's published image is public too, and Org A's
    id never yields Org B's image."""
    org_b = new_event(app_client, token="owner-b", org=ORG_B)
    upload(app_client, org_b, "logo", token="owner-b")
    assert app_client.get(f"/v1/events/{org_b}/branding/logo").status_code == 200
    a = new_event(app_client)
    assert app_client.get(f"/v1/events/{a}/branding/logo").status_code == 404


def test_removing_an_image_hides_it_and_is_audited(app_client):
    event_id = new_event(app_client)
    upload(app_client, event_id, "cover", JPEG, "image/jpeg")
    path = f"/v1/organizer/events/{event_id}/branding/cover"
    assert app_client.delete(path, headers=headers("photographer-a")).status_code in {403, 404}
    assert app_client.delete(path).status_code == 401

    removed = app_client.delete(path, headers=headers())
    assert removed.status_code == 200, removed.text
    assert removed.json()["hasCover"] is False
    assert keys(event_id)[1] is None
    assert app_client.get(f"/v1/events/{event_id}/branding/cover").status_code == 404
    assert app_client.get(f"/v1/events/{event_id}").json()["hasCover"] is False
    actions = sql(
        "SELECT action FROM marathon.audit_events WHERE event_id = %s ORDER BY occurred_at",
        (event_id,),
    )
    assert ("event.branding_removed",) in actions

    # Removing again changes nothing and writes no second audit row.
    assert app_client.delete(path, headers=headers()).status_code == 200
    again = sql(
        "SELECT count(*) FROM marathon.audit_events WHERE event_id = %s AND action = %s",
        (event_id, "event.branding_removed"),
    )
    assert again == [(1,)]
    assert (
        app_client.delete(
            f"/v1/organizer/events/{event_id}/branding/banner", headers=headers()
        ).status_code
        == 422
    )


def test_replaced_and_removed_files_are_deleted_locally(app_client, tmp_path):
    event_id = new_event(app_client)
    files = lambda: sorted(p.name for p in tmp_path.rglob("*") if p.is_file())  # noqa: E731
    upload(app_client, event_id, "logo")
    upload(app_client, event_id, "cover", JPEG, "image/jpeg")
    first_logo = keys(event_id)[0].rsplit("/", 1)[-1]
    assert len(files()) == 2
    # Uploaded without the helper's approval: the approved logo stays until the new one is
    # approved, and an unapproved one that is replaced goes at once.
    path = f"/v1/organizer/events/{event_id}/branding/logo"
    for _ in range(2):
        replaced = app_client.put(
            path, content=PNG, headers={**headers(), "Content-Type": "image/png"}
        )
        assert replaced.status_code == 200
        assert first_logo in files() and len(files()) == 3
    assert (
        app_client.delete(
            f"/v1/organizer/events/{event_id}/branding/logo", headers=headers()
        ).status_code
        == 200
    )
    assert [name.split("-")[0] for name in files()] == ["cover"]


def test_a_failed_save_deletes_the_new_upload(app_client, tmp_path, monkeypatch):
    """If saving the new key fails after the file is stored, nothing points at the file,
    so it is deleted before the error is raised."""
    event_id = new_event(app_client)

    def failing(*args, **kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(events_router, "_save_branding", failing)
    failed = app_client.put(
        f"/v1/organizer/events/{event_id}/branding/logo",
        content=PNG,
        headers={**headers(), "Content-Type": "image/png"},
    )
    assert failed.status_code == 500
    assert "branding/" not in failed.text
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
