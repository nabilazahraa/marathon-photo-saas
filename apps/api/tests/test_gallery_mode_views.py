"""P5-006: event views show the derived gallery mode; the event PATCH cannot set it.

Real PostgreSQL with RLS, restricted LOGINs and the upload workflow's staff fixture. The
gallery-mode endpoint (P5-001) is the only writer of free, prepaid or paid.
"""

import pytest
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401


@pytest.fixture
def modes(request):
    w = request.getfixturevalue("_workflow")
    yield w
    # The workflow fixture deletes events; drop the P5-001 settings rows first.
    sql(
        "DELETE FROM marathon.event_gallery_settings WHERE organization_id = ANY(%s::uuid[])",
        ([w["org"], w["foreign"]],),
    )


def auth(actor):
    return {"Authorization": f"Bearer {actor}"}


def patch(w, body, actor="owner", event=None):
    return w["client"].patch(
        f"/v1/organizer/events/{event or w['event']}", json=body, headers=auth(actor)
    )


def view(w, actor="owner", event=None):
    return w["client"].get(f"/v1/organizer/events/{event or w['event']}", headers=auth(actor))


def listed(w, actor="owner", org=None):
    return w["client"].get(
        "/v1/organizer/events", params={"organizationId": str(org or w["org"])}, headers=auth(actor)
    )


def set_mode(w, mode):
    response = call(w, "PUT", "gallery-mode", actor="owner", body={"mode": mode})
    assert response.status_code == 200, response.text
    return response


def stored(w):
    return sql("SELECT gallery_mode FROM marathon.events WHERE id=%s", (w["event"],))[0][0]


def test_event_patch_refuses_gallery_mode(modes):
    w = modes
    for value in ("free", "paid", "prepaid", None):
        assert patch(w, {"galleryMode": value}).status_code == 422
        assert patch(w, {"name": "Renamed", "galleryMode": value}).status_code == 422
    assert stored(w) == "paid"
    renamed = patch(w, {"name": "Renamed"})
    assert renamed.status_code == 200 and renamed.json()["galleryMode"] == "paid"
    assert stored(w) == "paid"


def test_staff_event_views_show_the_derived_mode(modes):
    w = modes
    assert view(w).json()["galleryMode"] == "paid"
    set_mode(w, "prepaid")
    # Stored as paid plus the prepaid flag; every staff view says prepaid.
    assert stored(w) == "paid"
    assert view(w).json()["galleryMode"] == "prepaid"
    assert patch(w, {"name": "Prepaid event"}).json()["galleryMode"] == "prepaid"
    status = w["client"].post(
        f"/v1/organizer/events/{w['event']}/status", json={"status": "draft"}, headers=auth("owner")
    )
    assert status.status_code == 200 and status.json()["galleryMode"] == "prepaid"
    items = {item["id"]: item["galleryMode"] for item in listed(w).json()["items"]}
    assert items == {str(w["event"]): "prepaid", str(w["other"]): "paid"}
    # Assigned staff see the same derived mode through the event lookup.
    assert view(w, actor="photo").json()["galleryMode"] == "prepaid"
    set_mode(w, "free")
    assert stored(w) == "free"
    assert view(w).json()["galleryMode"] == "free"
    assert {i["id"]: i["galleryMode"] for i in listed(w).json()["items"]}[str(w["event"])] == "free"
    set_mode(w, "paid")
    assert view(w).json()["galleryMode"] == "paid"


def test_event_views_and_patch_keep_tenant_and_role_checks(modes):
    w = modes
    set_mode(w, "prepaid")
    # Another organization's staff and another organization's event.
    assert view(w, actor="foreign").status_code == 404
    assert patch(w, {"name": "x"}, actor="foreign").status_code == 404
    assert listed(w, actor="foreign").status_code in {403, 404}
    assert view(w, event=w["foreign_event"]).status_code == 404
    assert patch(w, {"name": "x"}, event=w["foreign_event"]).status_code == 404
    # Roles without event management cannot edit, with or without a gallery mode.
    for actor in ("viewer", "photo", "billing"):
        assert patch(w, {"name": "x"}, actor=actor).status_code in {403, 404}
        assert patch(w, {"galleryMode": "free"}, actor=actor).status_code in {403, 404, 422}
    # A photographer sees only assigned events, still with the derived mode.
    items = {i["id"]: i["galleryMode"] for i in listed(w, actor="photo").json()["items"]}
    assert items == {str(w["event"]): "prepaid"}
    assert stored(w) == "paid"
