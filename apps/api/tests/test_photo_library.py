"""P3-017 organizer photo library: real PostgreSQL, restricted LOGINs, no live AWS."""

from uuid import uuid4

import pytest
from test_photo_publication import clone
from test_photo_publication import publication_case as _publication_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401


@pytest.fixture
def case(request):
    return request.getfixturevalue("_publication_case")


FORBIDDEN_FIELDS = {"originalObjectKey", "sourceFilename", "privateObjectKey", "objectKey"}


def library(w, query="", *, actor="owner", event=None):
    return call(w, "GET", f"photos{query}", actor=actor, event=event)


def test_owner_and_admin_list_metadata_only(case):
    w = case
    for actor in ("owner", "admin"):
        result = library(w, actor=actor)
        assert result.status_code == 200, result.text
        items = result.json()["items"]
        assert str(w["photo"]) in {item["id"] for item in items}
        item = next(i for i in items if i["id"] == str(w["photo"]))
        assert not FORBIDDEN_FIELDS & set(item)
        assert len(item["checksumSha256"]) == 64
        assert item["photographerMembershipId"] == str(w["members"]["photo"])
        assert item["processingStatus"] in {"pending", "running", "completed", "failed"}
        assert "originals/" not in result.text and "example.invalid" not in result.text


@pytest.mark.parametrize("actor", ["photo", "second", "billing", "viewer", "foreign"])
def test_non_organizers_are_refused(case, actor):
    assert library(case, actor=actor).status_code in {403, 404}


def test_cross_event_and_cross_tenant_photos_never_leak(case):
    w = case
    other = clone(w, scope="other")
    foreign = clone(w, scope="foreign")
    ids = {item["id"] for item in library(w).json()["items"]}
    assert str(other) not in ids and str(foreign) not in ids
    assert library(w, event=w["foreign_event"]).status_code in {403, 404}
    other_ids = {item["id"] for item in library(w, event=w["other"]).json()["items"]}
    assert str(other) in other_ids and str(w["photo"]) not in other_ids


def test_keyset_pagination_and_filters(case):
    w = case
    created = sorted([str(clone(w)) for _ in range(3)] + [str(w["photo"])])
    first = library(w, "?limit=2").json()
    assert [i["id"] for i in first["items"]] == created[:2]
    assert first["nextCursor"] == created[1]
    rest = library(w, f"?limit=2&after={first['nextCursor']}").json()
    assert [i["id"] for i in rest["items"]] == created[2:4]
    sql(
        "UPDATE marathon.photos SET publication_status='review' WHERE id=%s",
        (created[0],),
    )
    review = library(w, "?publicationStatus=review").json()["items"]
    assert [i["id"] for i in review] == [created[0]]
    assert library(w, "?publicationStatus=deleted").status_code == 422
    assert library(w, "?limit=101").status_code == 422
    assert library(w, f"?after={uuid4()}x").status_code == 422


def test_revoked_owner_gets_no_rows(case):
    w = case
    sql(
        "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
        (w["members"]["admin"],),
    )
    assert library(w, actor="admin").status_code in {401, 403, 404}


def test_roster_exact_bib_filter_keeps_leading_zeros_and_scope(case):
    w = case
    rows = {}
    for bib in ("0042", "42", "420"):
        rows[bib] = uuid4()
        sql(
            "INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,"
            "email_normalized) VALUES (%s,%s,%s,%s,%s)",
            (rows[bib], w["org"], w["event"], bib, f"runner-{bib}@example.invalid"),
        )
    try:
        _assert_exact_bib_filter(w, rows)
    finally:
        # The shared workflow teardown does not know about registrations.
        sql("DELETE FROM marathon.registrations WHERE organization_id=%s", (w["org"],))


def _assert_exact_bib_filter(w, rows):
    result = call(w, "GET", "registrations?bibNumber=0042", actor="owner")
    assert result.status_code == 200, result.text
    assert [i["id"] for i in result.json()["items"]] == [str(rows["0042"])]
    assert call(w, "GET", "registrations?bibNumber=4%25", actor="owner").status_code == 422
    assert call(w, "GET", "registrations?bibNumber=-1", actor="owner").status_code == 422
    assert call(w, "GET", "registrations?bibNumber=0042", actor="photo").status_code in {403, 404}
    foreign = call(
        w, "GET", "registrations?bibNumber=0042", actor="owner", event=w["foreign_event"]
    )
    assert foreign.status_code in {403, 404}
