"""Synthetic DetectText and real restricted PostgreSQL; normal tests forbid AWS HTTP."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from uuid import uuid4

import boto3
import pytest
from botocore.config import Config
from botocore.stub import Stubber
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_previews import jpeg
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import expire
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.worker.bib_ocr import (
    BibOCRProcessor,
    BibRules,
    recognition_image,
    rematch_photo,
)
from marathon_api.worker.contracts import Job
from marathon_api.worker.lambda_handler import batch_handler
from marathon_api.worker.originals import S3OriginalStore
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.queue import LocalQueue
from marathon_api.worker.recognition import (
    RecognitionError,
    RekognitionRecognition,
    parse_detections,
)
from marathon_api.worker.runtime import Worker, enqueue_job


@pytest.fixture(autouse=True)
def no_live_aws(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("AWS HTTP forbidden in synthetic OCR tests")

    monkeypatch.setattr("botocore.httpsession.URLLib3Session.send", deny)


def detection(value="0001", identifier=1, kind="WORD", confidence=98.765):
    return dict(
        DetectedText=value,
        Type=kind,
        Id=identifier,
        Confidence=confidence,
        Geometry=dict(
            BoundingBox=dict(Left=0.1, Top=0.2, Width=0.3, Height=0.1), Polygon=[dict(X=0.1, Y=0.2)]
        ),
    )


class SyntheticRekognition:
    def __init__(self, values=None):
        self.response = dict(TextDetections=values or [], TextModelVersion="synthetic-v1")
        self.calls = []
        self.lock = Lock()
        self.failure = False

    def detect_text(self, **params):
        with self.lock:
            self.calls.append(params)
        if self.failure:
            raise RuntimeError("synthetic-private-provider-diagnostics")
        return copy.deepcopy(self.response)


@pytest.mark.parametrize(
    "bib,valid",
    [
        ("0001", True),
        ("0", True),
        ("123456", True),
        ("1234567", False),
        ("", False),
        ("SPONSOR", False),
        ("A01", False),
        (" 01", False),
        ("01 ", False),
        ("1-2", False),
        ("\uff11\uff12", False),
        ("\u0661\u0662", False),
        ("1\n", False),
    ],
)
def test_default_rules_are_literal_text(bib, valid):
    assert BibRules().accepts(bib) is valid


@pytest.mark.parametrize(
    "bib,valid",
    [
        ("A01", True),
        ("A1", False),
        ("A001", True),
        ("B001", False),
        ("a001", False),
        ("A0001", False),
        ("A-1", True),
    ],
)
def test_event_alphabet_prefix_and_full_length(bib, valid):
    assert BibRules("A0123456789-", 3, 4, "A").accepts(bib) is valid


def test_regex_metacharacters_are_literal():
    rules = BibRules("A-Z[]", 1, 3)
    assert rules.accepts("A-Z") and rules.accepts("[]") and not rules.accepts("B")


def test_adapter_uses_only_detect_text_and_defensive_immutable_snapshot():
    sdk = SyntheticRekognition([detection()])
    snapshot = RekognitionRecognition(sdk).detect(b"synthetic-image")
    assert sdk.calls == [{"Image": {"Bytes": b"synthetic-image"}}]
    sdk.response["TextDetections"][0]["DetectedText"] = "changed"
    assert snapshot[0].text == "0001" and str(snapshot[0].confidence) == "98.77"
    snapshot[0].raw["DetectedText"] = "changed"
    assert snapshot[0].text == "0001"
    assert "DetectedText" not in repr(snapshot)


def test_botocore_contract_offline():
    sdk = boto3.client(
        "rekognition",
        region_name="us-east-1",
        aws_access_key_id="synthetic",
        aws_secret_access_key="synthetic",
        config=Config(ignore_configured_endpoint_urls=True),
    )
    with Stubber(sdk) as stub:
        stub.add_response(
            "detect_text", {"TextDetections": [detection()]}, {"Image": {"Bytes": b"synthetic"}}
        )
        assert RekognitionRecognition(sdk).detect(b"synthetic")[0].text == "0001"
        stub.assert_no_pending_responses()


@pytest.mark.parametrize(
    "change",
    [
        {"DetectedText": ""},
        {"DetectedText": "a\x00b"},
        {"DetectedText": "x" * 4097},
        {"Type": "FACE"},
        {"Id": True},
        {"Confidence": float("nan")},
        {"Confidence": 101},
        {"Confidence": -1},
        {"Geometry": {}},
        {"Geometry": {"BoundingBox": {"Left": 0, "Top": 0, "Width": -1, "Height": 1}}},
    ],
)
def test_malformed_provider_output_fails_without_private_diagnostics(change):
    item = detection()
    item.update(change)
    with pytest.raises(RecognitionError, match="^recognition_unavailable$"):
        parse_detections({"TextDetections": [item]})


@pytest.mark.parametrize(
    "response", [{}, None, {"TextDetections": {}}, {"TextDetections": [detection()] * 201}]
)
def test_missing_or_unbounded_output_is_not_a_successful_empty_snapshot(response):
    with pytest.raises(RecognitionError):
        parse_detections(response)


def test_sdk_failure_and_size_checks_are_sanitized(caplog):
    sdk = SyntheticRekognition()
    sdk.failure = True
    for image in [b"", b"x" * (5 * 1024 * 1024 + 1), b"synthetic"]:
        with pytest.raises(RecognitionError) as caught:
            RekognitionRecognition(sdk).detect(image)
        assert caught.value.__context__ is None
        assert str(caught.value) == "recognition_unavailable"
    assert len(sdk.calls) == 1 and "synthetic-private" not in caplog.text


def test_recognition_image_is_bounded_clean_and_oriented():
    from io import BytesIO

    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "synthetic-private"
    image = recognition_image(jpeg((6000, 4000), exif=exif))
    assert len(image) <= 5 * 1024 * 1024
    with Image.open(BytesIO(image)) as result:
        assert max(result.size) <= 4096 and result.height > result.width
        assert not result.getexif() and "icc_profile" not in result.info
    assert b"synthetic-private" not in image


@pytest.fixture
def ocr_case(request):
    w = request.getfixturevalue("_preview_case")
    sdk = SyntheticRekognition([detection()])
    processor = BibOCRProcessor(
        w["db"],
        lambda org, event: S3OriginalStore(w["sdk"], "synthetic-originals", org, event),
        RekognitionRecognition(sdk),
    )
    with w["db"].tenant(w["org"]) as session:
        message = enqueue_job(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            job_kind="bib_ocr",
        )
    w.update(
        ocr_sdk=sdk,
        ocr=processor,
        ocr_message=message,
        ocr_worker=Worker(w["db"], {"bib_ocr": processor}),
    )
    yield w
    for table in (
        "photo_match_reviews",
        "photo_registration_matches",
        "detected_bibs",
        "job_publications",
        "registration_import_rows",
        "registrations",
        "registration_import_batches",
    ):
        sql(
            f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])",
            ([w["org"], w["foreign"]],),
        )


def runner(w, bib="0001", *, event=None, org=None, status="active"):
    identifier = uuid4()
    sql(
        """INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,
        email_normalized,status) VALUES (%s,%s,%s,%s,%s,%s)""",
        (
            identifier,
            org or w["org"],
            event or w["event"],
            bib,
            uuid4().hex + "@example.invalid",
            status,
        ),
    )
    return identifier


def results(w):
    return sql(
        """SELECT id,registration_id,decision,detected_bib_id,confidence
        FROM marathon.photo_registration_matches WHERE photo_id=%s ORDER BY id""",
        (w["photo"],),
    )


def evidence(w):
    return sql(
        """SELECT id,raw_ocr_text,bib_candidate,bounding_box,detection_confidence
        FROM marathon.detected_bibs WHERE photo_id=%s ORDER BY id""",
        (w["photo"],),
    )


def process(w, message=None):
    return w["ocr_worker"].process(message or w["ocr_message"])


def rematch(w, version):
    with w["db"].tenant(w["org"]) as session:
        return rematch_photo(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            processing_version=version,
        )


def test_roster_validation_raw_evidence_leading_zero_and_duplicate_words(ocr_case):
    w = ocr_case
    correct = runner(w)
    runner(w, "1")
    runner(w, "0042", event=w["other"])
    runner(w, "0043", event=w["foreign_event"], org=w["foreign"])
    runner(w, "0044", status="withdrawn")
    values = ["0001", "0001", "SPONSOR", "9999", "0042", "0043", "0044", "A01", " 0001 "]
    w["ocr_sdk"].response["TextDetections"] = [
        detection(v, i, "LINE" if i == 0 else "WORD") for i, v in enumerate(values)
    ]
    assert process(w).state == "completed"
    before = evidence(w)
    assert len(before) == len(values) and {r[1] for r in before} == set(values)
    assert all("detection" in r[3] for r in before)
    matches = results(w)
    assert len(matches) == 1 and matches[0][1:3] == (correct, "candidate")
    assert process(w).state == "completed" and evidence(w) == before and results(w) == matches
    assert len(w["ocr_sdk"].calls) == 1
    assert sql(
        "SELECT publication_status,processing_status FROM marathon.photos WHERE id=%s",
        (w["photo"],),
    ) == [("hidden", "pending")]
    assert sql(
        "SELECT to_decision FROM marathon.photo_match_reviews WHERE match_id=%s", (matches[0][0],)
    ) == [("candidate",)]


def test_event_rules_and_actual_p2_010_import_rematch(ocr_case):
    w = ocr_case
    w["ocr_sdk"].response["TextDetections"] = [detection("A001")]
    sql(
        "UPDATE marathon.event_bib_rules SET allowed_characters='A0123456789', "
        "min_length=4,max_length=4,prefix='A' WHERE event_id=%s",
        (w["event"],),
    )
    assert process(w).state == "completed" and results(w) == []
    before = evidence(w)
    response = w["client"].post(
        f"/v1/organizer/events/{w['event']}/registrations/imports",
        headers={"Authorization": "Bearer owner", "Content-Type": "text/csv"},
        content=b"bib,email,status\nA001,synthetic@example.invalid,active\n",
    )
    assert response.status_code == 201, response.text
    committed = w["client"].post(
        f"/v1/organizer/events/{w['event']}/registrations/imports/{response.json()['id']}/commit",
        headers={"Authorization": "Bearer owner"},
    )
    assert committed.status_code == 200, committed.text
    message = rematch(w, 2)
    assert rematch(w, 2) == message
    assert process(w, message).state == "completed"
    matches = results(w)
    assert len(matches) == 1 and matches[0][2] == "candidate"
    assert process(w, rematch(w, 3)).state == "completed" and results(w) == matches
    assert len(w["ocr_sdk"].calls) == 1 and evidence(w) == before
    assert sql(
        "SELECT count(*) FROM marathon.job_publications WHERE processing_job_id=%s",
        (message.job_id,),
    ) == [(1,)]


def test_live_roster_and_rules_are_loaded_at_apply_not_prepare(ocr_case):
    w = ocr_case
    job = w["ocr_worker"].claim(w["ocr_message"])
    apply = w["ocr"].prepare(job)
    runner(w)
    sql("UPDATE marathon.event_bib_rules SET min_length=5 WHERE event_id=%s", (w["event"],))
    assert w["ocr_worker"].complete(job, apply).state == "completed" and results(w) == []
    sql("UPDATE marathon.event_bib_rules SET min_length=1 WHERE event_id=%s", (w["event"],))
    assert process(w, rematch(w, 2)).state == "completed" and len(results(w)) == 1


def test_correction_rematches_without_changing_raw_evidence(ocr_case):
    w = ocr_case
    runner(w, "0002")
    assert process(w).state == "completed" and results(w) == []
    before = evidence(w)
    sql(
        """UPDATE marathon.detected_bibs SET corrected_bib_number='0002',
        corrected_by_membership_id=%s,corrected_at=now(),
            correction_reason='Synthetic correction'
        WHERE photo_id=%s""",
        (w["members"]["owner"], w["photo"]),
    )
    assert process(w, rematch(w, 2)).state == "completed" and len(results(w)) == 1
    assert evidence(w) == before


@pytest.mark.parametrize("change", ["withdrawn", "bib", "rule", "correction"])
def test_stale_candidate_is_deactivated_without_changing_review_or_evidence(ocr_case, change):
    w = ocr_case
    registration = runner(w)
    assert process(w).state == "completed"
    before = results(w)
    if change == "withdrawn":
        sql("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (registration,))
    elif change == "bib":
        sql("UPDATE marathon.registrations SET bib_number='0002' WHERE id=%s", (registration,))
    elif change == "rule":
        sql("UPDATE marathon.event_bib_rules SET min_length=5 WHERE event_id=%s", (w["event"],))
    else:
        sql(
            """UPDATE marathon.detected_bibs SET corrected_bib_number='0002',
            corrected_by_membership_id=%s,corrected_at=now(),
            correction_reason='Synthetic correction'
            WHERE photo_id=%s""",
            (w["members"]["owner"], w["photo"]),
        )
    message = rematch(w, 2)
    raw = evidence(w)
    assert process(w, message).state == "completed"
    assert results(w) == before and evidence(w) == raw
    assert sql(
        "SELECT is_active,decision FROM marathon.photo_registration_matches WHERE photo_id=%s",
        (w["photo"],),
    ) == [(False, "candidate")]
    assert sql(
        "SELECT count(*) FROM marathon.current_photo_registration_matches WHERE photo_id=%s",
        (w["photo"],),
    ) == [(0,)]


def test_empty_result_is_reused_without_repeat_aws(ocr_case):
    w = ocr_case
    w["ocr_sdk"].response["TextDetections"] = []
    assert process(w).state == "completed"
    assert process(w, rematch(w, 2)).state == "completed"
    assert len(w["ocr_sdk"].calls) == 1 and not results(w) and not evidence(w)


def test_crash_expired_lease_and_stale_result_are_fenced(ocr_case):
    w = ocr_case
    runner(w)
    job = w["ocr_worker"].claim(w["ocr_message"])
    assert isinstance(job, Job)
    apply = w["ocr"].prepare(job)
    assert not evidence(w) and not results(w)
    expire(w["ocr_message"])
    assert w["ocr_worker"].complete(job, apply).state == "retry"
    assert process(w).state == "completed"
    before = (evidence(w), results(w))
    assert w["ocr_worker"].complete(job, apply).state == "retry"
    assert (evidence(w), results(w)) == before


def test_duplicate_sqs_delivery_while_detection_is_blocked(ocr_case):
    w = ocr_case
    runner(w)
    entered, release = Event(), Event()
    real = w["ocr_sdk"].detect_text

    def blocking(**kwargs):
        entered.set()
        assert release.wait(20)
        return real(**kwargs)

    w["ocr_sdk"].detect_text = blocking
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(process, w)
        try:
            assert entered.wait(10)
            assert process(w).state == "retry"
        finally:
            release.set()
        assert first.result(timeout=20).state == "completed"
    assert len(results(w)) == 1 and len(evidence(w)) == 1 and len(w["ocr_sdk"].calls) == 1


def test_concurrent_versions_share_one_raw_snapshot_and_one_match(ocr_case):
    w = ocr_case
    runner(w)
    with w["db"].tenant(w["org"]) as session:
        other = enqueue_job(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            job_kind="bib_ocr",
            processing_version=2,
        )
    jobs = [w["ocr_worker"].claim(m) for m in [w["ocr_message"], other]]
    applies = [w["ocr"].prepare(j) for j in jobs]
    # Different model response for one competing version must not append evidence.
    w["ocr_sdk"].response["TextDetections"] = [detection("9999")]
    applies[1] = w["ocr"].prepare(jobs[1])
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(
            pool.map(lambda pair: w["ocr_worker"].complete(*pair), zip(jobs, applies, strict=True))
        )
    assert all(o.state == "completed" for o in outcomes)
    assert len(evidence(w)) == 1 and len(results(w)) <= 1
    assert {r[1] for r in evidence(w)} in ({"0001"}, {"9999"})


def test_failure_retry_deadletter_has_no_partial_output_or_diagnostics(ocr_case, caplog):
    w = ocr_case
    w["ocr_sdk"].failure = True
    w["ocr_worker"] = Worker(w["db"], {"bib_ocr": w["ocr"]}, max_attempts=2)
    assert process(w).state == "retry"
    assert not evidence(w) and not results(w)
    expire(w["ocr_message"], due=True)
    assert process(w).state == "dead_letter"
    assert "synthetic-private" not in caplog.text and w["key"] not in caplog.text


def test_failure_after_insert_rolls_back_evidence_and_matches(ocr_case):
    w = ocr_case
    runner(w)
    real = w["ocr"]

    class Broken:
        def prepare(self, job):
            apply = real.prepare(job)

            def fail(session):
                apply(session)
                raise RuntimeError("synthetic-private-apply-failure")

            return fail

    w["ocr_worker"] = Worker(w["db"], {"bib_ocr": Broken()})
    assert process(w).state == "retry" and not evidence(w) and not results(w)
    expire(w["ocr_message"], due=True)
    w["ocr_worker"] = Worker(w["db"], {"bib_ocr": real})
    assert process(w).state == "completed" and len(results(w)) == 1


def test_expiry_during_apply_rolls_back_all_ocr_outputs(ocr_case):
    w = ocr_case
    runner(w)
    job = w["ocr_worker"].claim(w["ocr_message"])
    apply = w["ocr"].prepare(job)

    def expire_in_apply(session):
        apply(session)
        session.execute(
            text("""UPDATE marathon.photo_processing_jobs
            SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=:id"""),
            {"id": job.message.job_id},
        )

    with pytest.raises(RuntimeError, match="lease_lost"):
        w["ocr_worker"].complete(job, expire_in_apply)
    assert not evidence(w) and not results(w)


@pytest.mark.parametrize("field", ["organization_id", "event_id", "job_id"])
def test_forged_message_never_reaches_recognition(ocr_case, field):
    w = ocr_case
    message = w["ocr_message"].model_copy(update={field: uuid4()})
    assert process(w, message).state == "retry" and not w["ocr_sdk"].calls
    assert not evidence(w) and not results(w)


@pytest.mark.parametrize("column", ["email_normalized", "display_name", "organization_id", "*"])
def test_worker_cannot_read_roster_pii_or_broaden_projection(ocr_case, column):
    w = ocr_case
    runner(w)
    with pytest.raises(DBAPIError), w["db"].tenant(w["org"]) as session:
        session.execute(text(f"SELECT {column} FROM marathon.registrations"))


def test_missing_context_cross_tenant_evidence_and_immutable_raw(ocr_case):
    w = ocr_case
    runner(w)
    assert process(w).state == "completed"
    before = evidence(w)
    with w["db"].tenant(w["foreign"]) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.detected_bibs WHERE photo_id=:p"),
                {"p": w["photo"]},
            )
            == 0
        )
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.registrations WHERE event_id=:e"),
                {"e": w["event"]},
            )
            == 0
        )
    with w["db"].worker.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM marathon.detected_bibs")) == 0
    for column, value in [
        ("raw_ocr_text", "changed"),
        ("bib_candidate", "changed"),
        ("bounding_box", "{}"),
        ("detection_confidence", "1"),
    ]:
        with pytest.raises(DBAPIError), w["db"].tenant(w["org"]) as session:
            session.execute(
                text(f"UPDATE marathon.detected_bibs SET {column}=:v WHERE photo_id=:p"),
                {"v": value, "p": w["photo"]},
            )
    assert evidence(w) == before


def test_existing_review_decision_is_never_overwritten(ocr_case):
    w = ocr_case
    runner(w)
    assert process(w).state == "completed"
    sql(
        "UPDATE marathon.photo_registration_matches SET decision='rejected' WHERE photo_id=%s",
        (w["photo"],),
    )
    before = results(w)
    assert process(w, rematch(w, 2)).state == "completed" and results(w) == before


def test_blocker_worker_cannot_delete_matches_or_lock_roster(ocr_case):
    w = ocr_case
    runner(w)
    assert process(w).state == "completed"
    for statement in [
        "DELETE FROM marathon.photo_registration_matches WHERE photo_id=:p",
        "SELECT id FROM marathon.registrations WHERE event_id=:e FOR SHARE",
    ]:
        with pytest.raises(DBAPIError), w["db"].tenant(w["org"]) as session:
            session.execute(text(statement), {"p": w["photo"], "e": w["event"]})
    with w["db"].tenant(w["org"]) as session:
        states = (
            session.execute(
                text("""SELECT pg_get_constraintdef(oid) FROM pg_constraint
            WHERE conrelid='marathon.photo_registration_matches'::regclass
            AND contype='c'""")
            )
            .scalars()
            .all()
        )
        assert any("candidate" in s and "rejected" in s and "approved" in s for s in states)
        assert not any("superseded" in s for s in states)


def test_pipeline_and_sqs_partial_batch_install_real_ocr_processor(ocr_case):
    w = ocr_case
    runner(w)
    queue = LocalQueue(environment="test")
    worker = PipelineWorker(
        w["db"],
        {"bib_ocr": w["ocr"]},
        queue,
        lambda org, event: S3OriginalStore(w["sdk"], "synthetic-originals", org, event),
    )
    arn = "arn:aws:sqs:us-east-1:000000000000:synthetic"
    records = [
        dict(
            messageId="one",
            eventSource="aws:sqs",
            eventSourceARN=arn,
            body=w["ocr_message"].model_dump_json(),
            receiptHandle="synthetic-one",
        ),
        dict(
            messageId="two",
            eventSource="aws:sqs",
            eventSourceARN=arn,
            body=json.dumps({"invalid": "synthetic"}),
            receiptHandle="synthetic-two",
        ),
    ]
    assert batch_handler({"Records": records}, worker, queue, source_arn=arn) == {
        "batchItemFailures": [{"itemIdentifier": "two"}]
    }
    assert len(results(w)) == 1


def test_existing_other_source_match_does_not_gain_a_second_bib_row(ocr_case):
    w = ocr_case
    registration = runner(w)
    sql(
        """INSERT INTO marathon.photo_registration_matches
        (organization_id,event_id,photo_id,registration_id,source_kind,decision,
         reviewed_by_membership_id,reviewed_at)
        VALUES (%s,%s,%s,%s,'manual','candidate',%s,now())""",
        (w["org"], w["event"], w["photo"], registration, w["members"]["owner"]),
    )
    before = results(w)
    assert process(w).state == "completed" and results(w) == before


def test_worker_sdk_debug_diagnostics_are_redacted(caplog):
    import logging

    RekognitionRecognition(SyntheticRekognition())
    with caplog.at_level(logging.DEBUG):
        for name in ("boto3", "botocore.endpoint", "urllib3.connectionpool"):
            logging.getLogger(name).debug("synthetic-private-ocr-payload")
    assert "synthetic-private-ocr-payload" not in caplog.text


@pytest.mark.parametrize("left,top", [(-0.1, 0.2), (0.1, 1.1)])
def test_aws_edge_coordinates_and_null_line_parent_are_preserved(left, top):
    item = detection(kind="LINE")
    item["ParentId"] = None
    item["Geometry"]["BoundingBox"].update(Left=left, Top=top)
    result = parse_detections({"TextDetections": [item]})
    assert result[0].raw == item
