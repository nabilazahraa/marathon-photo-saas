"""P4-002: the signed-in runner's gallery on real PostgreSQL, restricted LOGINs and RLS.

Photos come from the real upload, preview, OCR, match review and publication paths
(synthetic providers, no live AWS). Signed links use a stubbed S3 client: presigning is
local, so no request leaves the process.
"""

import base64
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_rematching import rematch_case as _rematch_case  # noqa: F401
from test_match_review import match_review_case as _match_review_case  # noqa: F401
from test_match_review import review
from test_photo_publication import mutate
from test_previews import preview_case as _preview_case  # noqa: F401
from test_previews import process
from test_upload_workflow import sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.participant import SyntheticChallengeAdapter
from marathon_api.routers import participant_gallery as gallery
from marathon_api.storage import S3Storage
from marathon_api.worker.preview_storage import PreviewSigner

PHOTOS = "/v1/participant/photos"
REAL_SIGNER = gallery._signer  # captured before any fixture replaces it


def sign_in(w, registration, *, event=None, org=None):
    adapter = SyntheticChallengeAdapter(w["client"].app.state.db, w["settings"])
    token = adapter.consume(adapter.issue(org or w["org"], event or w["event"], registration))
    w["client"].cookies.set("participant_session", token, path="/v1/participant")
    return adapter, token


def set_event(w, status, event=None):
    sql(
        "UPDATE marathon.events SET status=%s, published_at=COALESCE(published_at, now()) "
        "WHERE id=%s",
        (status, event or w["event"]),
    )


@pytest.fixture
def gallery_case(request, settings, monkeypatch):
    w = request.getfixturevalue("_match_review_case")
    w["settings"] = settings
    assert process(w).state == "completed"  # watermarked preview and thumbnail
    signer = PreviewSigner(
        S3Storage(
            "synthetic-originals",
            "synthetic-previews",
            w["org"],
            w["event"],
            client=w["stub"].client,
        )
    )
    w["signed"] = []

    def fake_signer(context, org, event):
        w["signed"].append((org, event))
        return signer

    monkeypatch.setattr(gallery, "_signer", fake_signer)
    set_event(w, "published")
    yield w
    w["client"].cookies.clear()
    for table in ("participant_sessions", "participant_auth_challenges", "photo_deletions"):
        sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["org"],))


def approved_and_published(w):
    assert review(w).status_code == 200
    assert mutate(w, "published").status_code == 204


def test_runner_sees_approved_published_photo_as_watermarked_links_only(gallery_case):
    w = gallery_case
    approved_and_published(w)
    sign_in(w, w["runner"])
    response = w["client"].get(PHOTOS)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totalCount"] == 1 and body["nextCursor"] is None
    assert body["galleryStatus"] == "live"
    (item,) = body["items"]
    assert item.keys() == {
        "photoId",
        "previewUrl",
        "previewExpiresAt",
        "capturedAt",
        "thumbnailUrl",
        "thumbnailExpiresAt",
        "foundByFace",  # P4-011
    }
    assert item["foundByFace"] is False  # a staff-approved match
    assert item["photoId"] == str(w["photo"])
    assert item["previewUrl"].startswith("https://") and item["thumbnailUrl"].startswith("https://")
    assert item["previewUrl"] != item["thumbnailUrl"]
    # Links point at the previews bucket's derivative prefixes only, never an original.
    assert "synthetic-previews" in item["previewUrl"]
    assert "/previews/" in item["previewUrl"] and "/thumbnails/" in item["thumbnailUrl"]
    assert "originals" not in response.text and "synthetic.jpg" not in response.text
    original_key = sql("SELECT original_object_key FROM marathon.photos WHERE id=%s", (w["photo"],))
    assert original_key[0][0] not in response.text
    assert w["signed"] == [(w["org"], w["event"])]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("case", ["candidate", "rejected", "hidden", "review"])
def test_only_approved_published_matches_appear(gallery_case, case):
    w = gallery_case
    if case != "candidate":
        assert review(w).status_code == 200
    if case == "rejected":
        assert review(w, "reject", "approved").status_code == 200
    assert mutate(w, "published").status_code == 204
    if case in {"hidden", "review"}:
        assert mutate(w, case).status_code == 204
    sign_in(w, w["runner"])
    body = w["client"].get(PHOTOS).json()
    assert body == {"items": [], "nextCursor": None, "totalCount": 0, "galleryStatus": "live"}
    assert w["signed"] == []  # nothing to sign, so storage is not touched


def test_browser_supplied_identity_is_ignored_and_other_runners_see_nothing(gallery_case):
    w = gallery_case
    approved_and_published(w)
    # The other runner in the same event has no approved match to this photo.
    sign_in(w, w["target"])
    forged = {"registrationId": str(w["runner"]), "bibNumber": "0001", "eventId": str(w["event"])}
    for params in ({}, forged):
        body = w["client"].get(PHOTOS, params=params).json()
        assert body["items"] == [] and body["totalCount"] == 0
    # The matched runner sees the photo whatever the query says.
    sign_in(w, w["runner"])
    other = {"registrationId": str(w["target"]), "bibNumber": "0002"}
    assert w["client"].get(PHOTOS, params=other).json()["totalCount"] == 1


def test_session_from_another_event_or_tenant_is_refused(gallery_case):
    w = gallery_case
    approved_and_published(w)
    adapter, token = sign_in(w, w["runner"])
    locator = adapter.credentials.verify(token)
    for org, event in (
        (w["org"], w["other"]),
        (w["foreign"], w["foreign_event"]),
        (uuid4(), w["event"]),
    ):
        forged, _ = adapter.credentials.issue(org, event, locator.record_id)
        w["client"].cookies.set("participant_session", forged, path="/v1/participant")
        assert w["client"].get(PHOTOS).status_code == 401
    w["client"].cookies.clear()
    assert w["client"].get(PHOTOS).status_code == 401


@pytest.mark.parametrize("status", ["review", "archived"])
def test_unpublishing_the_event_ends_the_session(gallery_case, status):
    w = gallery_case
    approved_and_published(w)
    sign_in(w, w["runner"])
    assert w["client"].get(PHOTOS).status_code == 200
    set_event(w, status)
    assert w["client"].get(PHOTOS).status_code == 401
    assert w["client"].get("/v1/participant/me").status_code == 401
    # Publishing again does not need a new sign-in while the session itself is live.
    set_event(w, "published")
    assert w["client"].get(PHOTOS).status_code == 200


def test_cursor_and_limits(gallery_case):
    w = gallery_case
    approved_and_published(w)
    sign_in(w, w["runner"])
    created = sql("SELECT created_at FROM marathon.photos WHERE id=%s", (w["photo"],))[0][0]
    after = gallery._encode_cursor(created, w["photo"])
    assert gallery._decode_cursor(after) == (created, w["photo"])
    # Past the only photo: an empty page, the total unchanged.
    body = w["client"].get(PHOTOS, params={"cursor": after}).json()
    assert body["items"] == [] and body["totalCount"] == 1 and body["nextCursor"] is None
    before = gallery._encode_cursor(datetime(2100, 1, 1, tzinfo=UTC), uuid4())
    assert w["client"].get(PHOTOS, params={"cursor": before}).json()["totalCount"] == 1
    naive = base64.urlsafe_b64encode(json.dumps(["2026-01-01T00:00:00", str(uuid4())]).encode())
    for bad in ("x", "!!!", naive.decode(), "a" * 201, base64.urlsafe_b64encode(b"[1]").decode()):
        assert w["client"].get(PHOTOS, params={"cursor": bad}).status_code == 422
    for limit in (0, 49, -1):
        assert w["client"].get(PHOTOS, params={"limit": limit}).status_code == 422
    assert w["client"].get(PHOTOS, params={"limit": 1}).json()["nextCursor"] is None


def test_no_preview_storage_is_a_generic_503(gallery_case, monkeypatch):
    w = gallery_case
    approved_and_published(w)
    sign_in(w, w["runner"])
    monkeypatch.setattr(gallery, "_signer", REAL_SIGNER)
    monkeypatch.setattr(gallery, "create_storage", lambda *args, **kwargs: None)
    response = w["client"].get(PHOTOS)
    assert response.status_code == 503
    assert "synthetic" not in response.text and "previews/" not in response.text


def test_sign_out_while_unpublished_still_revokes(gallery_case):
    w = gallery_case
    approved_and_published(w)
    _, token = sign_in(w, w["runner"])
    set_event(w, "review")
    origin = {"Origin": w["settings"].allowed_origin}
    assert w["client"].post("/v1/participant/auth/logout", headers=origin).status_code == 204
    set_event(w, "published")
    # The captured token does not come back with the event.
    w["client"].cookies.set("participant_session", token, path="/v1/participant")
    assert w["client"].get(PHOTOS).status_code == 401
    assert w["client"].get("/v1/participant/me").status_code == 401


def test_deleted_photo_leaves_the_gallery(gallery_case):
    w = gallery_case
    approved_and_published(w)
    sign_in(w, w["runner"])
    assert w["client"].get(PHOTOS).json()["totalCount"] == 1
    sql(
        "INSERT INTO marathon.photo_deletions(organization_id,event_id,photo_id,source,"
        "deleted_by_user_id) VALUES (%s,%s,%s,'organizer',%s)",
        (w["org"], w["event"], w["photo"], w["users"]["owner"]),
    )
    w["signed"].clear()
    body = w["client"].get(PHOTOS).json()
    assert body["items"] == [] and body["totalCount"] == 0 and w["signed"] == []


def test_derivatives_from_an_old_watermark_are_neither_shown_nor_counted(gallery_case):
    w = gallery_case
    approved_and_published(w)
    sign_in(w, w["runner"])
    sql(
        "UPDATE marathon.photo_variants SET watermark_version=watermark_version+1 "
        "WHERE photo_id=%s AND variant_kind='thumbnail'",
        (w["photo"],),
    )
    body = w["client"].get(PHOTOS).json()
    assert body["items"] == [] and body["totalCount"] == 0
