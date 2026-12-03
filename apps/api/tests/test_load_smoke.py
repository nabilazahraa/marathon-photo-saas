"""P3-020 load smoke: the real upload completion and worker pipeline on restricted
PostgreSQL LOGINs, with synthetic S3/DetectText and injected failures. AWS HTTP is
forbidden (the workflow fixture blocks it). Scale with MARATHON_LOAD_PHOTOS (default
24) and MARATHON_LOAD_IMAGE_SIZE (default 800x533); MARATHON_LOAD_REPORT writes the
aggregate report.
"""

import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

import psycopg
import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from test_bib_ocr import detection
from test_upload_workflow import batch, location, sql, window
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import upload
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.storage import S3Storage
from marathon_api.worker.bib_ocr import BibOCRProcessor
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.previews import PreviewProcessor
from marathon_api.worker.queue import LocalQueue
from marathon_api.worker.recognition import RekognitionRecognition

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "throughput_benchmark.py"
_spec = importlib.util.spec_from_file_location("throughput_benchmark", _SCRIPT)
assert _spec and _spec.loader
bench = importlib.util.module_from_spec(_spec)
sys.modules["throughput_benchmark"] = bench
_spec.loader.exec_module(bench)

PHOTOS = int(os.environ.get("MARATHON_LOAD_PHOTOS", "24"))
SIZE = tuple(int(n) for n in os.environ.get("MARATHON_LOAD_IMAGE_SIZE", "800x533").split("x"))
ORIGINALS, PREVIEWS = "synthetic-originals", "synthetic-previews"


class LoadS3:
    """Synthetic object store with one-shot read failures for chosen keys."""

    def __init__(self):
        self.objects, self.fail_once, self.reads, self.lock = {}, set(), 0, Lock()

    def _etag(self, data):
        return '"' + hashlib.md5(data, usedforsecurity=False).hexdigest() + '"'

    def get_object(self, *, Bucket, Key, IfMatch=None):
        with self.lock:
            self.reads += 1
            if (Bucket, Key) in self.fail_once:
                self.fail_once.discard((Bucket, Key))
                raise RuntimeError("synthetic-private-S3-diagnostics")
            data = self.objects.get((Bucket, Key))
        if data is None or (IfMatch is not None and IfMatch != self._etag(data)):
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return dict(
            Body=StreamingBody(BytesIO(data), len(data)),
            ContentLength=len(data),
            ETag=self._etag(data),
        )

    def head_object(self, *, Bucket, Key):
        data = self.objects.get((Bucket, Key))
        if data is None:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return dict(ContentLength=len(data), ETag=self._etag(data))

    def delete_object(self, *, Bucket, Key, IfMatch):
        with self.lock:
            data = self.objects.get((Bucket, Key))
            if data is not None and IfMatch == self._etag(data):
                del self.objects[(Bucket, Key)]
        return {}

    def put_object(self, **params):
        assert params["Bucket"] == PREVIEWS and params["ServerSideEncryption"] == "AES256"
        with self.lock:
            self.objects[(params["Bucket"], params["Key"])] = params["Body"]
        return {}


class LoadRekognition:
    """Synthetic DetectText: bib 1001 everywhere; chosen calls fail once; the poison
    image always fails."""

    def __init__(self, fail_calls):
        self.calls, self.fail_calls, self.lock = 0, set(fail_calls), Lock()

    def detect_text(self, *, Image):
        with self.lock:
            self.calls += 1
            call = self.calls
        if bench.is_poison(Image["Bytes"]) or call in self.fail_calls:
            raise RuntimeError("synthetic-private-provider-diagnostics")
        return dict(TextDetections=[detection("1001")], TextModelVersion="synthetic-v1")


@pytest.fixture
def load_case(request):
    w = request.getfixturevalue("_workflow")
    db = request.getfixturevalue("_worker_database")
    # maxReceiveCount matches infra (messaging-stack.ts); the worker budget runs out first.
    queue = LocalQueue(environment="test", visibility_seconds=30, max_receives=20)
    sent = []
    send = queue.send
    queue.send = lambda message: (sent.append(message), send(message))[1]
    app = w["client"].app
    app.state.context = replace(app.state.context, queue=queue)
    s3 = LoadS3()
    rekognition = LoadRekognition({2, 5})

    def originals(org, event):
        return S3OriginalStore(s3, ORIGINALS, org, event)

    processors = {
        "preview": PreviewProcessor(
            db, originals, lambda org, event: S3Storage(ORIGINALS, PREVIEWS, org, event, client=s3)
        ),
        "bib_ocr": BibOCRProcessor(db, originals, RekognitionRecognition(rekognition)),
    }
    worker = PipelineWorker(
        db,
        bench.timed_processors(processors),
        queue,
        originals,
        max_attempts=3,
        backoff_seconds=1,
        backoff_cap_seconds=2,
    )
    sql(
        """INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,
        email_normalized,status) VALUES (%s,%s,%s,'1001',%s,'active')""",
        (uuid4(), w["org"], w["event"], uuid4().hex + "@example.invalid"),
    )
    window(w)
    w.update(queue=queue, worker=worker, s3=s3, rekognition=rekognition, sent=sent)
    yield w
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        for table in (
            "photo_match_reviews",
            "photo_registration_matches",
            "detected_bibs",
            "photo_variants",
            "photo_validation_jobs",
            "photo_processing_jobs",
            "job_publications",
            "photo_usage_events",
            "photos",
            "registrations",
        ):
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id=ANY(%s::uuid[])",
                ([w["org"], w["foreign"]],),
            )


def counts(w):
    org = w["org"]

    def one(statement):
        return dict(sql(statement, (org,)))

    return dict(
        validation=one(
            "SELECT status,count(*) FROM marathon.photo_validation_jobs "
            "WHERE organization_id=%s GROUP BY status"
        ),
        jobs=one(
            "SELECT job_kind||':'||status,count(*) FROM marathon.photo_processing_jobs "
            "WHERE organization_id=%s GROUP BY 1"
        ),
        photos=sql("SELECT count(*) FROM marathon.photos WHERE organization_id=%s", (org,))[0][0],
        usage=sql(
            "SELECT count(*) FROM marathon.photo_usage_events WHERE organization_id=%s", (org,)
        )[0][0],
        variants=sql(
            "SELECT count(*) FROM marathon.photo_variants WHERE organization_id=%s", (org,)
        )[0][0],
        candidates=sql(
            "SELECT count(*) FROM marathon.photo_registration_matches "
            "WHERE organization_id=%s AND decision='candidate'",
            (org,),
        )[0][0],
    )


def test_load_smoke_pipeline_throughput_failures_and_recovery(load_case):
    w = load_case
    width, height = SIZE
    images = [bench.synthetic_jpeg(i, width=width, height=height) for i in range(PHOTOS)]
    poison = bench.synthetic_jpeg(PHOTOS, width=width, height=height, poison=True)
    corrupt = b"\xff\xd8\xff\xe0synthetic-corrupt-jpeg"
    payloads = [*images, poison, corrupt, images[0]]  # the last one is a duplicate

    started = monotonic()
    keys = []
    for index, data in enumerate(payloads):
        if index % 2000 == 0:
            bid = batch(w)
        _, uid = upload(w, bid=bid)
        key = (ORIGINALS, location(uid)["Key"])
        w["s3"].objects[key] = data
        keys.append(key)
    upload_seconds = monotonic() - started
    w["s3"].fail_once.add(keys[1])  # transient S3 read during validation

    recorder = bench.Recorder()
    bench.drain(w["queue"], w["worker"], recorder, source_arn="local:test", max_seconds=7200)
    accepted = PHOTOS + 1
    after = counts(w)
    assert after["validation"] == {"accepted": accepted, "rejected": 1, "duplicate": 1}
    assert after["photos"] == after["usage"] == accepted  # duplicate and corrupt not billed
    assert after["variants"] == 2 * accepted
    assert after["jobs"] == {
        "preview:completed": accepted,
        "bib_ocr:completed": PHOTOS,
        "bib_ocr:dead_letter": 1,
    }
    assert after["candidates"] == PHOTOS  # never auto-approved
    assert keys[-1] not in w["s3"].objects  # rejected duplicate original cleaned up
    assert recorder.dead_letter_deliveries >= 1
    assert sum(c["retry"] for c in recorder.outcomes.values()) >= 4

    # Replayed SQS deliveries are idempotent and make no new provider calls.
    assert recorder.dead_letter_reconcile_failures == 0
    calls = w["rekognition"].calls
    replayed = list(w["sent"])
    for message in replayed:
        w["queue"].send(ProcessingMessage.model_validate_json(message.model_dump_json()))
    replay = bench.Recorder()
    bench.drain(w["queue"], w["worker"], replay, source_arn="local:test", max_seconds=600)
    assert counts(w) == after
    assert w["rekognition"].calls == calls

    foreign = sql("SELECT count(*) FROM marathon.photos WHERE organization_id=%s", (w["foreign"],))[
        0
    ][0]
    assert foreign == 0

    report = bench.summarize(
        recorder,
        photos_submitted=len(payloads),
        outcomes=dict(
            accepted=accepted,
            rejected_invalid=1,
            duplicate=1,
            fully_processed=PHOTOS,
            ocr_dead_lettered=1,
            replayed_messages=len(replayed),
            replay_extra_provider_calls=0,
        ),
        image_size=(width, height),
        upload_seconds=upload_seconds,
        injected=dict(
            corrupt_image=1,
            duplicate_image=1,
            transient_s3_read=1,
            transient_detect_text=2,
            permanent_detect_text=1,
        ),
        environment=(
            "local: FastAPI TestClient upload completion, LocalQueue, single sequential "
            "consumer, PostgreSQL 17, synthetic S3 and DetectText"
        ),
    )
    text = json.dumps(report)
    assert report["work_throughput_photos_per_minute"] > report["wall_throughput_photos_per_minute"]
    assert report["peak_dead_letter_depth"] >= 1
    assert report["stages"]["preview"]["count"] >= accepted
    assert report["peak_queue_depth"] >= len(payloads)
    assert not any(key[1] in text for key in keys)
    assert str(w["org"]) not in text and str(w["event"]) not in text
    if os.environ.get("MARATHON_LOAD_REPORT"):
        Path(os.environ["MARATHON_LOAD_REPORT"]).write_text(json.dumps(report, indent=2) + "\n")


def test_load_smoke_projection_model():
    stages = dict(validation=0.4, preview=0.8, bib_ocr=0.2)
    result = bench.project(
        stages, lambda_concurrency=20, detect_text_tps=50, detect_text_latency_seconds=0.6
    )
    # 2.0 s per photo at 20 concurrency = 10 photos/s -> 50,000 in 1.39 h
    assert result["seconds_per_photo"] == 2.0
    assert result["throughput_photos_per_second"] == 10.0
    assert result["projected_hours"] == 1.39 and result["meets_target"] is True
    assert result["bottleneck"] == "worker_concurrency"
    assert result["required_concurrency_for_target"] == 5
    assert result["required_detect_text_tps_for_target"] == 2.315
    assert result["basis"] == "extrapolated"
    throttled = bench.project(
        stages, lambda_concurrency=200, detect_text_tps=2, detect_text_latency_seconds=0.6
    )
    assert throttled["bottleneck"] == "detect_text_tps" and throttled["meets_target"] is False
    capped = bench.project(
        stages,
        lambda_concurrency=50,
        detect_text_tps=50,
        detect_text_latency_seconds=0.6,
        db_connections=1,
        retry_overhead=0.25,
    )
    assert capped["bottleneck"] == "database_connections"
    assert capped["seconds_per_photo"] == 2.5 and capped["meets_target"] is False
    with pytest.raises(ValueError, match="missing stage"):
        bench.project(
            {"preview": 1}, lambda_concurrency=1, detect_text_tps=1, detect_text_latency_seconds=0
        )
    with pytest.raises(ValueError, match="positive"):
        bench.project(
            stages, lambda_concurrency=0, detect_text_tps=1, detect_text_latency_seconds=0
        )
    with pytest.raises(ValueError, match="non-negative"):
        bench.project(
            {**stages, "preview": -5.0},
            lambda_concurrency=1,
            detect_text_tps=1,
            detect_text_latency_seconds=0,
        )
    with pytest.raises(ValueError, match="must be positive"):
        bench.project(
            dict(validation=0, preview=0, bib_ocr=0),
            lambda_concurrency=1,
            detect_text_tps=1,
            detect_text_latency_seconds=0,
        )


def test_load_smoke_cli_projects_observed_report(tmp_path, capsys):
    observed = dict(
        schema=bench.SCHEMA,
        basis="observed",
        retry_overhead=0.1,
        stages={s: dict(count=3, mean_seconds=0.5) for s in bench.STAGES},
    )
    path = tmp_path / "observed.json"
    path.write_text(json.dumps(observed))
    out = tmp_path / "projection.json"
    argv = ["project", "--observed", str(path), "--lambda-concurrency", "10"]
    argv += ["--detect-text-tps", "50", "--detect-text-latency-seconds", "0.5"]
    argv += ["--stage-seconds", "preview=1.0", "--output", str(out)]
    assert bench.main(argv) == 0
    result = json.loads(out.read_text())
    assert result["assumptions"]["stage_seconds"] == dict(validation=0.5, preview=1.0, bib_ocr=0.5)
    assert result["seconds_per_photo"] == 2.5  # retry overhead is opt-in
    assert bench.main(argv + ["--use-observed-retry-overhead"]) == 0
    assert json.loads(out.read_text())["seconds_per_photo"] == 2.75  # (2.0 + 0.5) * 1.1
    for bad, message in (
        (["--stage-seconds", "preview"], "STAGE=SECONDS"),
        (["--stage-seconds", "preview=fast"], "must be a number"),
        (["--stage-seconds", "preview=-1"], "non-negative"),
        (["--stage-seconds", "preview=inf"], "non-negative"),
    ):
        with pytest.raises(SystemExit, match=message):
            bench.main(argv + bad)
    missing = ["project", "--observed", str(tmp_path / "absent.json")] + argv[3:]
    with pytest.raises(SystemExit, match="could not be read"):
        bench.main(missing)
    path.write_text(json.dumps({"schema": bench.SCHEMA, "basis": "observed"}))
    with pytest.raises(SystemExit, match="could not be read"):
        bench.main(argv)
    path.write_text(json.dumps({**observed, "basis": "extrapolated"}))
    with pytest.raises(SystemExit, match="not an observed"):
        bench.main(argv)


def test_load_smoke_synthetic_images_are_unique_and_poison_survives_reencoding():
    from marathon_api.worker.bib_ocr import recognition_image

    first, second = (
        bench.synthetic_jpeg(1, width=320, height=200),
        bench.synthetic_jpeg(2, width=320, height=200),
    )
    assert hashlib.sha256(first).digest() != hashlib.sha256(second).digest()
    poison = bench.synthetic_jpeg(3, width=320, height=200, poison=True)
    assert bench.is_poison(recognition_image(poison))
    assert not bench.is_poison(recognition_image(first))
