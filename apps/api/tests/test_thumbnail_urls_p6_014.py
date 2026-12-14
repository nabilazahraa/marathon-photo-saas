"""P6-014 batched thumbnail URLs: synthetic JPEGs and S3 transport, real PostgreSQL/RLS.

One request signs the thumbnails of a dashboard page with the checks of the single-photo route
(tests/test_previews.py), holding one staff admission slot instead of one per photo.
"""

from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
import yaml
from openapi_schema_validator import OAS30Validator
from test_previews import endpoint, jpeg, process, rows
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import previews as routes
from marathon_api.storage import Namespace, StorageError, generate_key
from marathon_api.worker.acceptance import CompletedOriginal, accept_original
from marathon_api.worker.preview_storage import PREVIEW_URL_SECONDS
from marathon_api.worker.validation import validate_original

DOCS = Path(__file__).resolve().parents[3] / "docs/api"


@pytest.fixture
def case(request):
    """One processed photo (tests/test_previews.py preview_case)."""
    return request.getfixturevalue("_preview_case")


def batch(w, photo_ids, actor="owner", **kwargs):
    body = {"photoIds": [str(photo) for photo in photo_ids]}
    return call(w, "POST", "photos/thumbnail-urls", actor=actor, body=body, **kwargs)


def second_photo(w):
    """A second processed photo in the same event, from a different synthetic image."""
    upload_batch = uuid4()
    sql(
        """INSERT INTO marathon.photo_upload_batches
        (id,organization_id,event_id,uploader_membership_id) VALUES (%s,%s,%s,%s)""",
        (upload_batch, w["org"], w["event"], w["members"]["photo"]),
    )
    source = jpeg((800, 1200))
    key = generate_key(w["org"], w["event"], Namespace.ORIGINALS)
    with w["db"].tenant(w["org"]) as session:
        accepted = accept_original(
            session,
            CompletedOriginal(
                w["org"], w["event"], upload_batch, w["members"]["photo"], key, "second.jpg"
            ),
            validate_original(source, event_timezone=ZoneInfo("UTC")),
        )
    w["sdk"].objects[("synthetic-originals", key)] = source
    assert w["worker"].process(accepted.jobs[0]).state == "completed"
    return accepted.photo_id


def keys(w, kind):
    return [key for variant, key, *_ in rows(w) if variant == kind]


def test_ready_thumbnails_are_signed_in_order_once_and_the_rest_left_out(case):
    w = case
    assert batch(w, [w["photo"]]).json() == {"items": []}  # preview not generated yet
    assert process(w).state == "completed"
    second = second_photo(w)
    response = batch(w, [second, uuid4(), w["photo"], second])
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["photoId"] for item in items] == [str(second), str(w["photo"])]
    assert {item["variantKind"] for item in items} == {"thumbnail"}
    single = endpoint(w, "thumbnail").json()
    for field in ("widthPx", "heightPx", "watermarkVersion"):
        assert items[1][field] == single[field]
    for item in items:
        url = urlparse(item["url"])
        query = parse_qs(url.query)
        assert query["X-Amz-Expires"] == [str(PREVIEW_URL_SECONDS)]
        assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
        assert query["response-cache-control"] == ["no-store"]
        assert "synthetic-previews" in url.hostname
    assert urlparse(items[1]["url"]).path.endswith(keys(w, "thumbnail")[0])
    # Thumbnails only: never the watermarked preview, the original or its bucket.
    assert keys(w, "watermarked_preview")[0] not in response.text
    assert w["key"] not in response.text and "synthetic-originals" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_admin_may_use_the_batch(case):
    w = case
    assert process(w).state == "completed"
    response = batch(w, [w["photo"]], actor="admin")
    assert response.status_code == 200, response.text
    assert [item["photoId"] for item in response.json()["items"]] == [str(w["photo"])]


@pytest.mark.parametrize("actor", ["photo", "second", "billing", "viewer", "foreign"])
def test_batch_is_owner_admin_review_only(case, actor):
    w = case
    assert process(w).state == "completed"
    response = batch(w, [w["photo"]], actor=actor)
    assert response.status_code in {403, 404}
    assert "X-Amz-Signature" not in response.text


def test_photos_of_another_event_or_tenant_are_never_signed(case):
    w = case
    assert process(w).state == "completed"
    other = batch(w, [w["photo"]], event=w["other"])
    assert other.status_code == 200 and other.json() == {"items": []}
    assert batch(w, [w["photo"]], event=w["foreign_event"]).status_code == 404
    assert (
        w["client"]
        .post(
            f"/v1/organizer/events/{w['event']}/photos/thumbnail-urls",
            json={"photoIds": [str(w["photo"])]},
        )
        .status_code
        == 401
    )


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"photoIds": []},
        {"photoIds": [str(uuid4()) for _ in range(routes.THUMBNAIL_BATCH_LIMIT + 1)]},
        {"photoIds": ["not-a-photo-id"]},
        {"photoIds": [str(uuid4())], "variantKind": "watermarked_preview"},
    ],
)
def test_invalid_requests_are_refused(case, body):
    w = case
    response = call(w, "POST", "photos/thumbnail-urls", actor="owner", body=body)
    assert response.status_code == 422


def test_the_limit_is_accepted(case):
    w = case
    assert process(w).state == "completed"
    photos = [uuid4() for _ in range(routes.THUMBNAIL_BATCH_LIMIT - 1)] + [w["photo"]]
    response = batch(w, photos)
    assert response.status_code == 200, response.text
    assert [item["photoId"] for item in response.json()["items"]] == [str(w["photo"])]


@pytest.mark.parametrize(
    "table,field,value",
    [
        ("organizations", "status", "suspended"),
        ("organization_memberships", "status", "revoked"),
        ("app_users", "status", "disabled"),
    ],
)
def test_live_revocation_denies_new_urls(case, table, field, value):
    w = case
    assert process(w).state == "completed"
    identifier = (
        w["org"]
        if table == "organizations"
        else w["members"]["owner"]
        if table == "organization_memberships"
        else w["users"]["owner"]
    )
    sql(f"UPDATE marathon.{table} SET {field}=%s WHERE id=%s", (value, identifier))
    response = batch(w, [w["photo"]])
    assert response.status_code in {401, 403, 404}
    assert "X-Amz-Signature" not in response.text


def test_deleted_photo_is_left_out(case):
    w = case
    assert process(w).state == "completed"
    assert len(batch(w, [w["photo"]]).json()["items"]) == 1
    try:
        assert call(w, "DELETE", f"photos/{w['photo']}", actor="owner").status_code == 204
        response = batch(w, [w["photo"]])
        assert response.status_code == 200 and response.json() == {"items": []}
        assert endpoint(w, "thumbnail").status_code == 404  # the single-photo route agrees
    finally:
        # The shared fixtures leave deletion rows alone (test_photo_deletion.py cleans its own).
        for table in ("platform_audit_events", "photo_deletions"):
            sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["org"],))


def test_thumbnail_without_a_completed_preview_job_is_left_out(case):
    """A thumbnail row alone is not enough: its photo's preview job must have completed."""
    w = case
    key = generate_key(w["org"], w["event"], Namespace.THUMBNAILS)
    sql(
        """INSERT INTO marathon.photo_variants (organization_id,event_id,photo_id,variant_kind,
        private_object_key,width_px,height_px,watermark_version)
        VALUES (%s,%s,%s,'thumbnail',%s,500,333,1)""",
        (w["org"], w["event"], w["photo"], key),
    )
    assert not sql(
        "SELECT 1 FROM marathon.photo_processing_jobs WHERE photo_id=%s AND job_kind='preview' "
        "AND status='completed'",
        (w["photo"],),
    )
    response = batch(w, [w["photo"]])
    assert response.status_code == 200 and response.json() == {"items": []}
    assert key not in response.text
    assert endpoint(w, "thumbnail").status_code == 404  # the single-photo route agrees


@pytest.mark.parametrize("bad_key", ["original", "foreign", "wrong_kind"])
def test_malformed_or_original_variant_reference_is_never_signed(case, bad_key):
    w = case
    assert process(w).state == "completed"
    key = (
        w["key"]
        if bad_key == "original"
        else generate_key(
            w["foreign"] if bad_key == "foreign" else w["org"],
            w["event"],
            Namespace.THUMBNAILS if bad_key != "wrong_kind" else Namespace.PREVIEWS,
        )
    )
    sql(
        "UPDATE marathon.photo_variants SET private_object_key=%s "
        "WHERE photo_id=%s AND variant_kind='thumbnail'",
        (key, w["photo"]),
    )
    response = batch(w, [w["photo"]])
    assert response.status_code == 200 and response.json() == {"items": []}
    assert key not in response.text
    assert endpoint(w, "thumbnail").status_code == 404


def test_signing_failures_are_generic(case, monkeypatch):
    w = case
    assert process(w).state == "completed"

    def fail(*args, **kwargs):
        raise StorageError()

    class FailingSigner:
        sign = staticmethod(fail)

    for signer in (fail, lambda context, org, event: FailingSigner()):
        monkeypatch.setattr(routes, "_signer", signer)
        response = batch(w, [w["photo"]])
        assert response.status_code == 503
        assert "synthetic-originals" not in response.text and w["key"] not in response.text
        assert keys(w, "thumbnail")[0] not in response.text


def test_one_admission_slot_for_the_whole_batch(case, monkeypatch):
    w = case
    assert process(w).state == "completed"
    second = second_photo(w)
    opened = []
    real = routes.staff_transaction

    def counting(*args, **kwargs):
        opened.append(args[2])
        return real(*args, **kwargs)

    monkeypatch.setattr(routes, "staff_transaction", counting)
    response = batch(w, [w["photo"], second])
    assert len(response.json()["items"]) == 2
    assert opened == [w["org"]]


def test_contract_documents_the_new_routes_and_keeps_the_old_ones():
    spec = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_37.yaml").read_text())
    previous = yaml.safe_load((DOCS / "marathon_photo_openapi_v0_36.yaml").read_text())
    OAS30Validator.check_schema(spec)
    assert all(spec["paths"][path] == value for path, value in previous["paths"].items())
    assert set(spec["paths"]) - set(previous["paths"]) == {
        "/organizer/viewer",
        "/organizer/events/{eventId}/photos/thumbnail-urls",
    }
    schemas = spec["components"]["schemas"]
    for model in (routes.ThumbnailURLRequest, routes.ThumbnailURLList):
        live = model.model_json_schema(ref_template="#/components/schemas/{model}")
        live.pop("$defs", None)
        assert schemas[model.__name__] == live
    request = schemas["ThumbnailURLRequest"]["properties"]["photoIds"]
    assert request["minItems"] == 1 and request["maxItems"] == routes.THUMBNAIL_BATCH_LIMIT
    operation = spec["paths"]["/organizer/events/{eventId}/photos/thumbnail-urls"]["post"]
    assert operation["security"] == [{"StaffJwt": []}]
    assert operation["x-required-roles"] == {"organization": ["owner", "admin"]}
    viewer = spec["paths"]["/organizer/viewer"]["get"]
    assert viewer["security"] == [{"StaffJwt": []}]
    assert schemas["StaffViewer"]["properties"]["organizations"]["items"] == {
        "$ref": "#/components/schemas/OrganizationMembership"
    }
