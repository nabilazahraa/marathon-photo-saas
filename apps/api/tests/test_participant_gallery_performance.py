"""P4-002: gallery response time against NFR-PER-01 (p95 bib gallery API under 3 s).

A full synthetic event is seeded straight into PostgreSQL: 10,000 registrations, 20,000
published photos with watermarked derivatives and completed preview jobs, and about
40,000 approved current matches, 120 of them to the measured runner. Seeding bypasses the
triggers (session_replication_role, available to the disposable database's bootstrap
role) only to make the rows quickly; the requests go through the real API, restricted
LOGIN, tenant context and RLS. Signing uses a real S3 client with fake credentials and
no network: presigning is local.

This is a pilot-scale local measurement, not the P6-004 load test.
"""

import os
import secrets
import statistics
import time
from uuid import uuid4

import boto3
import psycopg
import pytest
from botocore.config import Config
from conftest import TestVerifier
from fastapi.testclient import TestClient

from marathon_api.main import create_app
from marathon_api.participant import SyntheticChallengeAdapter
from marathon_api.routers import participant_gallery as gallery
from marathon_api.storage import S3Storage
from marathon_api.worker.preview_storage import PreviewSigner
from marathon_api.worker.previews import WATERMARK_VERSION

REGISTRATIONS = 10_000
PHOTOS = 20_000
RUNNER_PHOTOS = 120
REQUESTS = 60
P95_TARGET_SECONDS = 3.0

SEED = """
INSERT INTO marathon.organizations(id,name,slug) VALUES (%(org)s,'Perf','perf-' || %(tag)s);
INSERT INTO marathon.app_users(id,auth_subject,email_normalized)
  VALUES (%(user)s,'perf-' || %(tag)s,'perf-' || %(tag)s || '@example.invalid');
INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status)
  VALUES (%(member)s,%(org)s,%(user)s,'owner','active');
INSERT INTO marathon.events(id,organization_id,name,slug,status,published_at)
  VALUES (%(event)s,%(org)s,'Perf event','perf-event','published',now());
INSERT INTO marathon.bib_rematch_state(organization_id,event_id) VALUES (%(org)s,%(event)s);
INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,email_normalized)
  SELECT CASE WHEN n=1 THEN %(runner)s ELSE gen_random_uuid() END,%(org)s,%(event)s,
    lpad(n::text,5,'0'),'r' || n || '@example.invalid'
  FROM generate_series(1,%(registrations)s) n;
INSERT INTO marathon.photo_upload_batches(id,organization_id,event_id,uploader_membership_id)
  VALUES (%(batch)s,%(org)s,%(event)s,%(member)s);
CREATE TEMP TABLE perf_others ON COMMIT DROP AS
  SELECT id, (row_number() OVER (ORDER BY bib_number) - 1) AS k FROM marathon.registrations
  WHERE organization_id=%(org)s AND event_id=%(event)s AND id<>%(runner)s;
CREATE INDEX ON perf_others(k);
CREATE TEMP TABLE perf_photos ON COMMIT DROP AS
  SELECT gen_random_uuid() AS id, n FROM generate_series(1,%(photos)s) n;
INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,original_object_key,
    original_sha256,byte_size,mime_type,width_px,height_px,publication_status,published_at,
    created_at)
  SELECT id,%(org)s,%(event)s,%(batch)s,
    'originals/' || %(org)s || '/' || %(event)s || '/' || md5(id::text) || '.bin',
    sha256(convert_to(id::text,'UTF8')),1000000,'image/jpeg',6000,4000,'published',now(),
    now() - n * interval '1 second'
  FROM perf_photos;
INSERT INTO marathon.photo_processing_jobs(organization_id,event_id,photo_id,job_kind,status,
    started_at,finished_at)
  SELECT %(org)s,%(event)s,id,'preview','completed',now(),now() FROM perf_photos;
INSERT INTO marathon.photo_variants(organization_id,event_id,photo_id,variant_kind,
    private_object_key,width_px,height_px,watermark_version)
  SELECT %(org)s,%(event)s,id,k.kind,
    k.prefix || '/' || %(org)s || '/' || %(event)s || '/' || md5(k.kind || id::text) || '.jpg',
    k.width,k.height,%(watermark)s
  FROM perf_photos CROSS JOIN (VALUES ('thumbnail','thumbnails',500,333),
    ('watermarked_preview','previews',960,640)) AS k(kind,prefix,width,height);
INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,
    registration_id,source_kind,decision,reviewed_by_membership_id,reviewed_at,is_active,
    evaluated_revision,validity_reason)
  SELECT %(org)s,%(event)s,p.id,r.id,'manual','approved',%(member)s,now(),true,0,
    'evidence_valid'
  FROM perf_photos p
  JOIN perf_others r ON r.k IN ((p.n * 7) %% (%(registrations)s - 1),
    (p.n * 7 + 1) %% (%(registrations)s - 1));
INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,
    registration_id,source_kind,decision,reviewed_by_membership_id,reviewed_at,is_active,
    evaluated_revision,validity_reason)
  SELECT %(org)s,%(event)s,id,%(runner)s,'manual','approved',%(member)s,now(),true,0,
    'evidence_valid'
  FROM perf_photos WHERE n %% (%(photos)s / %(runner_photos)s) = 0;
ANALYZE marathon.photos, marathon.photo_variants, marathon.photo_processing_jobs,
  marathon.photo_registration_matches, marathon.registrations;
"""

CLEANUP_TABLES = (
    "participant_sessions",
    "participant_auth_challenges",
    "photo_registration_matches",
    "photo_variants",
    "photo_processing_jobs",
    "photos",
    "photo_upload_batches",
    "registrations",
    "bib_rematch_state",
    "events",
    "organization_memberships",
)


@pytest.fixture
def perf_event(settings, seeded, monkeypatch):
    ids = {
        "org": uuid4(),
        "user": uuid4(),
        "member": uuid4(),
        "event": uuid4(),
        "runner": uuid4(),
        "batch": uuid4(),
        "tag": secrets.token_hex(4),
    }
    params = {
        **ids,
        "registrations": REGISTRATIONS,
        "photos": PHOTOS,
        "runner_photos": RUNNER_PHOTOS,
        "watermark": WATERMARK_VERSION,
    }
    dsn = os.environ["MARATHON_TEST_DSN"]
    started = time.perf_counter()
    with psycopg.connect(dsn) as conn:
        conn.execute("SET LOCAL session_replication_role = replica")
        for statement in SEED.split(";\n"):
            if statement.strip():
                # One statement per call: psycopg prepares each with its parameters.
                conn.execute(statement, params)
    seeded_in = time.perf_counter() - started

    def no_http(*args, **kwargs):
        raise AssertionError("Live AWS transport forbidden")

    monkeypatch.setattr("botocore.httpsession.URLLib3Session.send", no_http)
    s3 = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id=secrets.token_hex(10),
        aws_secret_access_key=secrets.token_hex(20),
        config=Config(signature_version="s3v4", ignore_configured_endpoint_urls=True),
    )
    monkeypatch.setattr(
        gallery,
        "_signer",
        lambda context, org, event: PreviewSigner(
            S3Storage("synthetic-originals", "synthetic-previews", org, event, client=s3)
        ),
    )
    yield ids, seeded_in
    with psycopg.connect(dsn) as conn:
        conn.execute("SET LOCAL session_replication_role = replica")
        for table in CLEANUP_TABLES:
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id=%s",  # noqa: S608
                (ids["org"],),
            )
        conn.execute("DELETE FROM marathon.organizations WHERE id=%s", (ids["org"],))
        conn.execute("DELETE FROM marathon.app_users WHERE id=%s", (ids["user"],))


def test_gallery_p95_is_within_nfr_per_01(settings, perf_event, capsys):
    ids, seeded_in = perf_event
    with TestClient(
        create_app(settings, verifier=TestVerifier()), base_url="https://testserver"
    ) as client:
        adapter = SyntheticChallengeAdapter(client.app.state.db, settings)
        token = adapter.consume(adapter.issue(ids["org"], ids["event"], ids["runner"]))
        client.cookies.set("participant_session", token, path="/v1/participant")
        timings: list[float] = []
        seen: list[str] = []
        cursor = None
        for _ in range(REQUESTS):
            params = {"cursor": cursor} if cursor else {}
            started = time.perf_counter()
            response = client.get("/v1/participant/photos", params=params)
            timings.append(time.perf_counter() - started)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["totalCount"] == RUNNER_PHOTOS
            seen.extend(item["photoId"] for item in body["items"])
            cursor = body["nextCursor"]  # walk the pages, then start again
    # Paging returns every one of the runner's photos once per walk.
    walk = RUNNER_PHOTOS // gallery.PAGE_SIZE
    assert len(set(seen[: walk * gallery.PAGE_SIZE])) == RUNNER_PHOTOS
    p95 = statistics.quantiles(timings, n=20)[18]
    report = (
        f"NFR-PER-01 gallery: {REQUESTS} requests, {REGISTRATIONS} registrations, "
        f"{PHOTOS} photos, {RUNNER_PHOTOS} runner photos, page {gallery.PAGE_SIZE}; "
        f"p50 {statistics.median(timings) * 1000:.0f} ms, p95 {p95 * 1000:.0f} ms, "
        f"max {max(timings) * 1000:.0f} ms (seeded in {seeded_in:.1f} s)"
    )
    with capsys.disabled():
        print("\n" + report)
    assert p95 < P95_TARGET_SECONDS, report
