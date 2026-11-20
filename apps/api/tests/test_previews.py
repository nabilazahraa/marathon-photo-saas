"""Synthetic JPEGs and real PostgreSQL/RLS. No live AWS or participant identities."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event, Lock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from PIL import Image, ImageChops, ImageFile
from sqlalchemy import text
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import consume, stored, upload
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import expire, state
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import previews as routes
from marathon_api.storage import Namespace, S3Storage, StorageError, generate_key
from marathon_api.worker.acceptance import CompletedOriginal, accept_original
from marathon_api.worker.contracts import Job
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.preview_storage import (
    PREVIEW_URL_SECONDS,
    PreviewSigner,
    PreviewWorkerSettings,
)
from marathon_api.worker.previews import PreviewProcessor, render_variants, variant_key
from marathon_api.worker.runtime import Worker, enqueue_job
from marathon_api.worker.validation import InvalidOriginal, validate_original


def jpeg(size=(1200, 800), *, exif=None):
    stream = BytesIO()
    Image.new("RGB", size, (36, 90, 130)).save(stream, "JPEG", exif=exif or b"")
    return stream.getvalue()


@pytest.mark.parametrize("size", [(1200, 800), (800, 1200), (901, 901), (30, 20), (2000, 17)])
def test_dimensions_aspect_watermark_and_source_immutability(size):
    source = jpeg(size)
    before = hashlib.sha256(source).digest()
    result = render_variants(source, "Synthetic Marathon")
    assert [v.kind for v in result] == ["thumbnail", "watermarked_preview"]
    with Image.open(BytesIO(source)) as original:
        for v, edge in zip(result, (500, 960), strict=True):
            assert max(v.width, v.height) == edge
            assert abs(v.width - size[0] * edge / max(size)) <= 0.5
            assert abs(v.height - size[1] * edge / max(size)) <= 0.5
            with Image.open(BytesIO(v.data)) as output:
                assert output.format == "JPEG" and output.size == (v.width, v.height)
                plain = original.resize(output.size, Image.Resampling.LANCZOS)
                assert ImageChops.difference(output, plain).getbbox() is not None
    assert hashlib.sha256(source).digest() == before
    assert result == render_variants(source, "Synthetic Marathon")
    assert result != render_variants(source, "Other Synthetic Event")


def test_exif_gps_xmp_icc_and_orientation_are_removed():
    exif = Image.Exif()
    exif[270] = "synthetic-private-metadata"
    exif[274] = 6
    exif[34853] = {1: "N", 2: (24.0, 0.0, 0.0)}
    stream = BytesIO()
    Image.new("RGB", (1200, 800), "navy").save(
        stream,
        "JPEG",
        exif=exif,
        icc_profile=b"synthetic-icc",
        comment=b"synthetic-comment",
        xmp=b"synthetic-xmp",
    )
    data = stream.getvalue()
    for v in render_variants(data, "Synthetic Marathon"):
        assert v.width < v.height
        with Image.open(BytesIO(v.data)) as image:
            assert not image.getexif()
            assert not image.getxmp()
            assert not any(k in image.info for k in ("exif", "icc_profile", "comment", "xmp"))
        assert b"synthetic-" not in v.data


@pytest.mark.parametrize("data", [b"", b"bad image", jpeg()[:-2], jpeg()[:300]])
def test_corrupt_and_truncated_inputs_fail_closed(data, monkeypatch):
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
    with pytest.raises(InvalidOriginal):
        render_variants(data, "Synthetic Marathon")


@pytest.mark.parametrize("name", ["", " ", "x" * 501, chr(0x10FFFF)])
def test_unrenderable_watermark_never_produces_unmarked_output(name):
    with pytest.raises(ValueError):
        render_variants(jpeg(), name)


def test_watermark_is_tiled_across_preview():
    v = render_variants(jpeg((960, 960)), "Synthetic Marathon")[1]
    with Image.open(BytesIO(v.data)) as image:
        for box in [(0, 0, 480, 480), (480, 0, 960, 480), (0, 480, 480, 960), (480, 480, 960, 960)]:
            assert (
                max(image.crop(box).convert("L").getextrema())
                - min(image.crop(box).convert("L").getextrema())
                > 20
            )


class SyntheticS3:
    """Only transport is synthetic; all DB reads/writes use restricted real LOGINs."""

    def __init__(self):
        self.objects = {}
        self.puts = []
        self.reads = []
        self.failure = None
        self.lock = Lock()

    def get_object(self, *, Bucket, Key):
        with self.lock:
            self.reads.append((Bucket, Key))
            if self.failure == "get":
                raise RuntimeError("synthetic-private-S3-diagnostics")
            data = self.objects.get((Bucket, Key))
        if data is None:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return dict(
            Body=StreamingBody(BytesIO(data), len(data)),
            ContentLength=len(data),
            ETag='"synthetic"',
        )

    def put_object(self, **params):
        with self.lock:
            if self.failure == "put" or (self.failure == "second_put" and len(self.puts) == 1):
                raise RuntimeError("synthetic-private-S3-diagnostics")
            assert params["Bucket"] == "synthetic-previews"
            assert params["ContentType"] == "image/jpeg"
            assert params["ServerSideEncryption"] == "AES256"
            self.puts.append((params["Bucket"], params["Key"]))
            self.objects[(params["Bucket"], params["Key"])] = params["Body"]
        return {}


@pytest.fixture
def preview_case(request, monkeypatch):
    w = request.getfixturevalue("_workflow")
    db = request.getfixturevalue("_worker_database")
    batch = uuid4()
    sql(
        """INSERT INTO marathon.photo_upload_batches
        (id,organization_id,event_id,uploader_membership_id)
        VALUES (%s,%s,%s,%s)""",
        (batch, w["org"], w["event"], w["members"]["photo"]),
    )
    source = jpeg()
    key = generate_key(w["org"], w["event"], Namespace.ORIGINALS)
    with db.tenant(w["org"]) as session:
        accepted = accept_original(
            session,
            CompletedOriginal(
                w["org"], w["event"], batch, w["members"]["photo"], key, "synthetic.jpg"
            ),
            validate_original(source, event_timezone=ZoneInfo("UTC")),
        )
    sdk = SyntheticS3()
    sdk.objects[("synthetic-originals", key)] = source
    processor = PreviewProcessor(
        db,
        lambda org, event: S3OriginalStore(sdk, "synthetic-originals", org, event),
        lambda org, event: S3Storage(
            "synthetic-originals", "synthetic-previews", org, event, client=sdk
        ),
    )
    signer = PreviewSigner(
        S3Storage(
            "synthetic-originals",
            "synthetic-previews",
            w["org"],
            w["event"],
            client=w["stub"].client,
        )
    )
    monkeypatch.setattr(routes, "_signer", lambda context, org, event: signer)
    w.update(
        db=db,
        sdk=sdk,
        processor=processor,
        worker=Worker(db, {"preview": processor}),
        message=accepted.jobs[0],
        photo=accepted.photo_id,
        source=source,
        key=key,
    )
    yield w
    for table in ("photo_variants", "photo_processing_jobs", "photo_usage_events", "photos"):
        sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["org"],))


def rows(w):
    return sql(
        """SELECT variant_kind,private_object_key,width_px,height_px,watermark_version
        FROM marathon.photo_variants WHERE photo_id=%s ORDER BY variant_kind""",
        (w["photo"],),
    )


def process(w):
    return w["worker"].process(w["message"])


def endpoint(w, kind="watermarked_preview", **kwargs):
    return call(
        w,
        "GET",
        f"photos/{w['photo']}/variants/{kind}/url",
        actor=kwargs.pop("actor", "owner"),
        **kwargs,
    )


def test_persistence_replay_and_original_confidentiality(preview_case, caplog):
    w = preview_case
    assert endpoint(w).status_code == 404
    assert process(w).state == "completed"
    initial = rows(w)
    assert len(initial) == 2
    assert {r[0] for r in initial} == {"thumbnail", "watermarked_preview"}
    for kind, key, width, height, version in initial:
        assert key.startswith(("thumbnails/", "previews/")) and version == 1
        assert max(width, height) == (500 if kind == "thumbnail" else 960)
        assert ("synthetic-previews", key) in w["sdk"].objects
        response = endpoint(w, kind)
        assert response.status_code == 200, response.text
        assert w["source"] not in response.content
        assert w["key"] not in response.text and "synthetic-originals" not in response.text
        assert response.headers["cache-control"] == "no-store"
    assert process(w).state == "completed" and rows(w) == initial
    assert len(w["sdk"].puts) == 2
    assert w["sdk"].objects[("synthetic-originals", w["key"])] == w["source"]
    assert w["key"] not in caplog.text and "X-Amz-Signature" not in caplog.text
    assert sql(
        "SELECT processing_status,publication_status FROM marathon.photos WHERE id=%s",
        (w["photo"],),
    ) == [("pending", "hidden")]


@pytest.mark.parametrize("failure", ["get", "put", "second_put"])
def test_s3_failure_retries_reuse_keys_without_partial_rows(preview_case, failure, caplog):
    w = preview_case
    w["sdk"].failure = failure
    assert process(w).state == "retry"
    assert rows(w) == [] and endpoint(w).status_code == 404
    assert state(w["db"], w["message"])["last_error_code"] == "processing_failed"
    assert "synthetic-private" not in caplog.text
    w["sdk"].failure = None
    expire(w["message"], due=True)
    assert process(w).state == "completed"
    assert len(rows(w)) == 2
    assert len({p for p in w["sdk"].puts}) == 2


def test_interruption_after_s3_before_commit_and_expired_lease(preview_case):
    w = preview_case
    stale = w["worker"].claim(w["message"])
    assert isinstance(stale, Job)
    apply = w["processor"].prepare(stale)
    assert len(w["sdk"].puts) == 2 and rows(w) == []
    expire(w["message"])
    assert w["worker"].complete(stale, apply).state == "retry"
    assert rows(w) == []
    assert process(w).state == "completed"
    assert len(rows(w)) == 2 and len(set(w["sdk"].puts)) == 2
    assert w["worker"].complete(stale, apply).state == "retry"


def test_concurrent_delivery_while_prepare_is_blocked(preview_case):
    w = preview_case
    entered, release = Event(), Event()
    real = w["processor"].prepare

    class Blocking:
        def prepare(self, job):
            entered.set()
            assert release.wait(15)
            return real(job)

    worker = Worker(w["db"], {"preview": Blocking()})
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(worker.process, w["message"])
        try:
            assert entered.wait(10)
            assert process(w).state == "retry"
        finally:
            release.set()
        assert first.result(15).state == "completed"
    assert len(rows(w)) == 2 and len(w["sdk"].puts) == 2


def test_different_processing_versions_cannot_duplicate_or_replace_variants(preview_case):
    w = preview_case
    with w["db"].tenant(w["org"]) as session:
        next_job = enqueue_job(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            job_kind="preview",
            processing_version=2,
        )
    claims = [w["worker"].claim(m) for m in (w["message"], next_job)]
    applies = [w["processor"].prepare(j) for j in claims]
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(
            pool.map(lambda pair: w["worker"].complete(*pair), zip(claims, applies, strict=True))
        )
    assert all(o.state == "completed" for o in outcomes)
    assert len(rows(w)) == 2 and len(set(w["sdk"].puts)) == 2


@pytest.mark.parametrize("bad", [b"corrupt synthetic", jpeg()[:-20]])
def test_corrupt_original_exhausts_cleanly(preview_case, bad):
    w = preview_case
    w["sdk"].objects[("synthetic-originals", w["key"])] = bad
    sql(
        "UPDATE marathon.photos SET original_sha256=%s WHERE id=%s",
        (hashlib.sha256(bad).digest(), w["photo"]),
    )
    sql(
        "UPDATE marathon.photo_processing_jobs SET max_attempts=1 WHERE id=%s",
        (w["message"].job_id,),
    )
    assert process(w).state == "dead_letter"
    assert rows(w) == [] and not w["sdk"].puts
    assert state(w["db"], w["message"])["last_error_code"] == "processing_failed"


def test_changed_original_checksum_never_generates_variants(preview_case):
    w = preview_case
    w["sdk"].objects[("synthetic-originals", w["key"])] = jpeg((100, 100))
    assert process(w).state == "retry"
    assert rows(w) == [] and not w["sdk"].puts


def test_missing_original_is_retryable(preview_case):
    w = preview_case
    del w["sdk"].objects[("synthetic-originals", w["key"])]
    assert process(w).state == "retry"
    assert rows(w) == []


def test_missing_photo_cannot_apply_or_sign(preview_case):
    w = preview_case
    claimed = w["worker"].claim(w["message"])
    apply = w["processor"].prepare(claimed)
    sql("DELETE FROM marathon.photo_processing_jobs WHERE photo_id=%s", (w["photo"],))
    sql("DELETE FROM marathon.photo_usage_events WHERE photo_id=%s", (w["photo"],))
    sql("DELETE FROM marathon.photos WHERE id=%s", (w["photo"],))
    assert w["worker"].complete(claimed, apply).state == "retry"
    assert endpoint(w).status_code == 404 and rows(w) == []
    assert process(w).state == "retry"


@pytest.mark.parametrize("scope", ["other", "foreign"])
def test_worker_and_api_reject_forged_event_or_tenant(preview_case, scope):
    w = preview_case
    msg = w["message"].model_copy(
        update={"event_id": w["other"]} if scope == "other" else {"organization_id": w["foreign"]}
    )
    assert w["worker"].process(msg).state == "retry"
    assert not w["sdk"].reads
    assert (
        endpoint(w, event=w["other"] if scope == "other" else w["foreign_event"]).status_code == 404
    )


@pytest.mark.parametrize("actor", ["photo", "second", "billing", "viewer", "foreign"])
def test_preview_is_owner_admin_review_only(preview_case, actor):
    w = preview_case
    assert process(w).state == "completed"
    assert endpoint(w, actor=actor).status_code in {403, 404}


def test_preview_urls_are_sigv4_short_lived_generated_only(preview_case):
    from datetime import UTC, datetime
    from urllib.parse import parse_qs, urlparse

    w = preview_case
    assert process(w).state == "completed"
    before = datetime.now(UTC)
    response = endpoint(w, actor="admin")
    assert response.status_code == 200, response.text
    payload = response.json()
    query = parse_qs(urlparse(payload["url"]).query)
    assert query["X-Amz-Expires"] == [str(PREVIEW_URL_SECONDS)]
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["response-cache-control"] == ["no-store"]
    assert 0 < (datetime.fromisoformat(payload["expiresAt"]) - before).total_seconds() <= 121
    assert "synthetic-previews" in urlparse(payload["url"]).hostname
    assert endpoint(w, "original").status_code == 422
    no_auth = w["client"].get(
        f"/v1/organizer/events/{w['event']}/photos/{w['photo']}/variants/thumbnail/url"
    )
    assert no_auth.status_code == 401


@pytest.mark.parametrize(
    "table,field,value",
    [
        ("organizations", "status", "suspended"),
        ("organization_memberships", "status", "revoked"),
        ("app_users", "status", "disabled"),
    ],
)
def test_live_revocation_denies_new_urls(preview_case, table, field, value):
    w = preview_case
    assert process(w).state == "completed"
    identifier = (
        w["org"]
        if table == "organizations"
        else w["members"]["owner"]
        if table == "organization_memberships"
        else w["users"]["owner"]
    )
    sql(f"UPDATE marathon.{table} SET {field}=%s WHERE id=%s", (value, identifier))
    assert endpoint(w).status_code in {401, 403, 404}


@pytest.mark.parametrize("bad_key", ["original", "foreign", "wrong_kind"])
def test_malformed_or_original_variant_reference_never_signed(preview_case, bad_key):
    w = preview_case
    assert process(w).state == "completed"
    key = (
        w["key"]
        if bad_key == "original"
        else generate_key(
            w["foreign"] if bad_key == "foreign" else w["org"],
            w["event"],
            Namespace.PREVIEWS if bad_key != "wrong_kind" else Namespace.THUMBNAILS,
        )
    )
    sql(
        "UPDATE marathon.photo_variants SET private_object_key=%s "
        "WHERE photo_id=%s AND variant_kind='watermarked_preview'",
        (key, w["photo"]),
    )
    assert endpoint(w).status_code == 404


def test_missing_tenant_context_denies_variants(preview_case):
    w = preview_case
    assert process(w).state == "completed"
    with w["db"].worker.connect() as conn, conn.begin():
        assert conn.scalar(text("SELECT count(*) FROM marathon.photo_variants")) == 0
    with w["db"].tenant(w["foreign"]) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=:p"),
                {"p": w["photo"]},
            )
            == 0
        )


def test_signing_failure_is_generic_and_local_delivery_disabled(preview_case, monkeypatch):
    w = preview_case
    assert process(w).state == "completed"

    def fail(*args, **kwargs):
        raise StorageError()

    monkeypatch.setattr(routes, "_signer", fail)
    response = endpoint(w)
    assert response.status_code == 503
    assert "synthetic-originals" not in response.text and w["key"] not in response.text


def test_source_changes_during_processing_roll_back_results(preview_case):
    w = preview_case
    claimed = w["worker"].claim(w["message"])
    apply = w["processor"].prepare(claimed)
    sql("UPDATE marathon.events SET name='Changed synthetic event' WHERE id=%s", (w["event"],))
    with pytest.raises(ValueError, match="preview_source_changed"):
        w["worker"].complete(claimed, apply)
    assert rows(w) == [] and endpoint(w).status_code == 404


def test_actual_upload_validation_to_preview_pipeline(request):
    w = request.getfixturevalue("_pipeline_case")
    _, uid = upload(w)
    source = jpeg()
    stored(w, uid, source)
    assert consume(w)[0] == {"batchItemFailures": []}
    sdk = SyntheticS3()
    key, photo = sql(
        "SELECT s.object_key,j.photo_id FROM marathon.photo_upload_sessions s "
        "JOIN marathon.photo_validation_jobs j ON j.upload_session_id=s.id WHERE s.id=%s",
        (uid,),
    )[0]
    sdk.objects[("synthetic-originals", key)] = source
    processor = PreviewProcessor(
        w["database"],
        lambda org, event: S3OriginalStore(sdk, "synthetic-originals", org, event),
        lambda org, event: S3Storage(
            "synthetic-originals", "synthetic-previews", org, event, client=sdk
        ),
    )
    w["worker"].processors["preview"] = processor
    try:
        # Durable acceptance publishes both existing downstream jobs. Select preview.
        msg_id = sql(
            "SELECT id FROM marathon.photo_processing_jobs "
            "WHERE photo_id=%s AND job_kind='preview'",
            (photo,),
        )[0][0]
        from marathon_api.worker.contracts import ProcessingMessage

        msg = ProcessingMessage(organization_id=w["org"], event_id=w["event"], job_id=msg_id)
        assert w["worker"].process(msg).state == "completed"
        assert sql("SELECT count(*) FROM marathon.photo_variants WHERE photo_id=%s", (photo,)) == [
            (2,)
        ]
    finally:
        sql("DELETE FROM marathon.photo_variants WHERE photo_id=%s", (photo,))


def test_preview_settings_require_distinct_valid_private_buckets():
    from pydantic import ValidationError

    for buckets in [
        ("", ""),
        ("synthetic-originals", "synthetic-originals"),
        ("synthetic-originals", ""),
    ]:
        with pytest.raises((ValueError, ValidationError)):
            PreviewWorkerSettings(
                _env_file=None,
                worker_dsn="postgresql://synthetic:synthetic@localhost/marathon_photo_test_synthetic",
                originals_bucket=buckets[0],
                previews_bucket=buckets[1],
            )


def test_signer_rejects_original_and_scope_before_sdk(preview_case):
    w = preview_case
    signer = routes._signer(None, w["org"], w["event"])
    for key in [
        w["key"],
        generate_key(w["foreign"], w["event"], Namespace.PREVIEWS),
        generate_key(w["org"], w["other"], Namespace.THUMBNAILS),
    ]:
        with pytest.raises(StorageError):
            signer.sign(key, w["org"], w["event"])


def test_keys_are_scoped_server_content_identifiers():
    org, event, photo = uuid4(), uuid4(), uuid4()
    v = render_variants(jpeg(), "Synthetic Marathon")[1]
    key = variant_key(org, event, photo, v)
    assert key.startswith(f"previews/{org}/{event}/")
    assert key == variant_key(org, event, photo, v)
    assert key != variant_key(org, event, uuid4(), v)


def test_expiry_during_result_application_rolls_back_both_variants(preview_case):
    w = preview_case
    claimed = w["worker"].claim(w["message"])
    prepared = w["processor"].prepare(claimed)

    def expire_during_apply(session):
        prepared(session)
        session.execute(
            text("""UPDATE marathon.photo_processing_jobs
            SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=:id"""),
            {"id": w["message"].job_id},
        )

    with pytest.raises(RuntimeError, match="lease_lost"):
        w["worker"].complete(claimed, expire_during_apply)
    assert rows(w) == []
    assert state(w["db"], w["message"])["status"] == "running"
    expire(w["message"])
    assert process(w).state == "completed"


def test_conflicting_future_variant_is_preserved_and_pair_insert_rolls_back(preview_case):
    w = preview_case
    key = generate_key(w["org"], w["event"], Namespace.THUMBNAILS)
    sql(
        """INSERT INTO marathon.photo_variants (organization_id,event_id,photo_id,
        variant_kind,private_object_key,width_px,height_px,watermark_version)
        VALUES (%s,%s,%s,'thumbnail',%s,500,333,2)""",
        (w["org"], w["event"], w["photo"], key),
    )
    before = rows(w)
    assert process(w).state == "retry"
    assert rows(w) == before
    assert endpoint(w).status_code == 404


def test_lambda_runtime_installs_processor_for_existing_jobs(preview_case, monkeypatch):
    import boto3

    from marathon_api.worker import lambda_handler

    w = preview_case
    monkeypatch.setenv(
        "MARATHON_WORKER_DSN", w["db"].worker.url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("MARATHON_ORIGINALS_BUCKET", "synthetic-originals")
    monkeypatch.setenv("MARATHON_PREVIEWS_BUCKET", "synthetic-previews")
    monkeypatch.setenv(
        "MARATHON_WORKER_QUEUE_URL", "https://sqs.us-east-1.amazonaws.com/000000000000/synthetic"
    )
    monkeypatch.setenv("MARATHON_WORKER_QUEUE_ARN", "arn:aws:sqs:us-east-1:000000000000:synthetic")
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: w["sdk"])
    monkeypatch.setattr(lambda_handler, "WorkerDatabase", lambda config: w["db"])
    lambda_handler._runtime.cache_clear()
    try:
        worker, _, _, _, _ = lambda_handler._runtime()
        assert isinstance(worker.processors["preview"], PreviewProcessor)
        from marathon_api.worker.bib_ocr import BibOCRProcessor

        assert isinstance(worker.processors["bib_ocr"], BibOCRProcessor)
        assert worker.process(w["message"]).state == "completed"
        assert len(rows(w)) == 2
    finally:
        lambda_handler._runtime.cache_clear()
