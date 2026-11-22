"""P3-015: synthetic slots only, real PostgreSQL/restricted LOGIN and offline AWS."""

import inspect
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_original_acceptance import (
    accept,
    acceptance_database,  # noqa: F401
)
from test_original_acceptance import originals as _originals  # noqa: F401
from test_original_validation import image_bytes
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import (
    consume,
    message,
    stored,
    upload,
)
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import expire, state
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.worker.contracts import Job
from marathon_api.worker.face_indexing import (
    SYNTHETIC_PROVIDER,
    collection_reference,
    eligible_photo,
)
from marathon_api.worker.lambda_handler import batch_handler
from marathon_api.worker.publication import Publisher, add_publication
from marathon_api.worker.queue import LocalQueue
from marathon_api.worker.runtime import Worker, enqueue_job
from marathon_api.worker.synthetic_faces import (
    SyntheticEvidence,
    SyntheticFaceError,
    SyntheticFaceTestWorker,
    SyntheticRecognizer,
    lookup_detections,
)

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("AWS transport forbidden")

    monkeypatch.setattr("botocore.httpsession.URLLib3Session.send", deny)


def admin(query, params=(), *, tenant=None):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        if tenant is not None:
            conn.execute("SELECT set_config('marathon.organization_id',%s,true)", (str(tenant),))
        result = conn.execute(query, params)
        return result.fetchall() if result.description else []


def config(e, **changes):
    values = dict(
        provider=SYNTHETIC_PROVIDER,
        face_collection_reference=collection_reference(e.organization, e.event),
        face_indexing_enabled=True,
        face_search_enabled=False,
        face_retention_until=None,
        collection_deletion_requested_at=None,
        collection_deleted_at=None,
    )
    values.update(changes)
    from psycopg import sql

    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            sql.SQL(
                "INSERT INTO marathon.event_ai_configs (organization_id,event_id,{}) "
                "VALUES (%s,%s,{}) ON CONFLICT (organization_id,event_id) DO UPDATE SET {}"
            ).format(
                sql.SQL(",").join(map(sql.Identifier, values)),
                sql.SQL(",").join(sql.Placeholder() for _ in values),
                sql.SQL(",").join(
                    sql.SQL("{}=EXCLUDED.{}").format(sql.Identifier(k), sql.Identifier(k))
                    for k in values
                ),
            ),
            (e.organization, e.event, *values.values()),
        )


@pytest.fixture
def face_case(request):
    db = request.getfixturevalue("acceptance_database")
    originals = request.getfixturevalue("_originals")
    evidence = []
    for original in originals:
        result = accept(db, original)
        e = SyntheticEvidence(
            original.organization_id, original.event_id, result.photo_id, 1, (0, 2)
        )
        evidence.append(e)
        # Privileged synthetic fixture constructs the persisted accepted contract.
        # Separate pipeline tests below exercise its actual guarded transition.
        uid = uuid4()
        admin(
            """INSERT INTO marathon.photo_upload_sessions
            (id,organization_id,event_id,upload_batch_id,object_key,status,expires_at,
             completed_at,source_filename)
            VALUES (%s,%s,%s,%s,%s,'completed',now()+interval '1 hour',now(),%s)""",
            (
                uid,
                e.organization,
                e.event,
                original.upload_batch_id,
                original.object_key,
                original.source_filename,
            ),
        )
        admin(
            """INSERT INTO marathon.photo_validation_jobs
            (organization_id,event_id,upload_session_id,source_filename,status,photo_id,
             validated_sha256)
            SELECT %s,%s,%s,%s,'accepted',id,original_sha256 FROM marathon.photos WHERE id=%s""",
            (e.organization, e.event, uid, original.source_filename, e.photo),
            tenant=e.organization,
        )
        config(e)
    yield db, tuple(evidence)
    orgs = list({e.organization for e in evidence})
    for table in (
        "photo_match_validity_events",
        "photo_match_evidence",
        "photo_match_reviews",
        "photo_registration_matches",
        "face_enrollments",
        "participant_consent_events",
        "registrations",
        "detected_faces",
        "event_ai_configs",
        "photo_validation_jobs",
        "photo_upload_sessions",
    ):
        admin(f"DELETE FROM marathon.{table} WHERE organization_id=ANY(%s::uuid[])", (orgs,))


def schedule(db, e, **options):
    with db.tenant(e.organization) as session:
        msg = enqueue_job(
            session,
            organization_id=e.organization,
            event_id=e.event,
            photo_id=e.photo,
            job_kind="face_index",
            processing_version=e.version,
            **options,
        )
        add_publication(session, msg, "processing")
        return msg


def lookup(db, e, collection=None):
    with db.tenant(e.organization) as session:
        return lookup_detections(
            session, e, collection or collection_reference(e.organization, e.event)
        )


def detections(e):
    return admin("SELECT id FROM marathon.detected_faces WHERE photo_id=%s ORDER BY id", (e.photo,))


def test_synthetic_only_construction_and_normal_runtime_fail_closed(face_case):
    db, (e, *_) = face_case
    msg = schedule(db, e)
    synthetic = SyntheticFaceTestWorker(db, (e,))
    # Accidental registration of the exact synthetic processor still grants nothing.
    assert Worker(db, synthetic.processors).process(msg).state == "dead_letter"
    assert state(db, msg)["last_error_code"] == "biometrics_disabled"
    assert synthetic.process(msg).state == "dead_letter"
    assert not detections(e)
    assert schedule(db, e) == msg and state(db, msg)["attempt_count"] == 0


def test_synthetic_construction_rejects_nondisposable_and_remote_targets(face_case, monkeypatch):
    db, evidence = face_case
    original = db.worker.url
    monkeypatch.setattr(db.worker, "url", original.set(host="untrusted.invalid"))
    with pytest.raises(SyntheticFaceError):
        SyntheticFaceTestWorker(db, evidence)
    monkeypatch.setattr(db.worker, "url", original)
    with pytest.raises(SyntheticFaceError):
        SyntheticFaceTestWorker(db, evidence + evidence)
    # Verify the database name independently of URL claims without another DB.
    source = inspect.getsource(SyntheticFaceTestWorker)
    assert "current_database()" in source and "marathon_photo_test_" in source


@pytest.mark.parametrize(
    "slots", [b"image", [0], (True,), (-1,), (32,), (0, 0), (2, 0), tuple(range(33))]
)
def test_synthetic_rejects_malformed_oversized_inputs(slots):
    with pytest.raises(SyntheticFaceError, match="^synthetic_face_unavailable$"):
        SyntheticEvidence(uuid4(), uuid4(), uuid4(), 1, slots)


@pytest.mark.parametrize("version", [0, -1, True, 1.1, 2147483648])
def test_synthetic_rejects_invalid_versions(version):
    with pytest.raises(SyntheticFaceError):
        SyntheticEvidence(uuid4(), uuid4(), uuid4(), version, ())


def test_synthetic_pure_deterministic_bounded_and_private():
    e = SyntheticEvidence(uuid4(), uuid4(), uuid4(), 1, tuple(range(32)))
    c = collection_reference(e.organization, e.event)
    recognizer = SyntheticRecognizer()
    with ThreadPoolExecutor(4) as pool:
        outputs = list(pool.map(lambda _: recognizer.detect(e, c), range(8)))
    assert all(v == outputs[0] for v in outputs) and len(outputs[0]) == 32
    assert all(d.reference.startswith("synthetic:") for d in outputs[0])
    assert "slot" not in repr(e) + repr(outputs[0])
    assert not recognizer.detect(replace(e, slots=()), c)
    for invalid in ["", "x" * 10000, "arn:aws:synthetic", collection_reference(uuid4(), e.event)]:
        with pytest.raises(SyntheticFaceError):
            recognizer.detect(e, invalid)
    with pytest.raises(SyntheticFaceError):
        recognizer.detect(b"no images accepted", c)


def test_fr_ai_01_event_and_tenant_lookup_and_writes_are_isolated(face_case):
    db, evidence = face_case
    worker = SyntheticFaceTestWorker(db, evidence)
    for e in evidence:
        assert worker.process(schedule(db, e)).state == "completed"
    assert len({collection_reference(e.organization, e.event) for e in evidence}) == 3
    assert len({v[0] for e in evidence for v in detections(e)}) == 6
    for e in evidence:
        assert set(lookup(db, e)) == {r[0] for r in detections(e)}
        for other in evidence:
            if other == e:
                continue
            with pytest.raises(SyntheticFaceError):
                lookup(db, e, collection_reference(other.organization, other.event))
            with pytest.raises(SyntheticFaceError):
                lookup(db, replace(e, photo=other.photo))
            forged = schedule(db, e).model_copy(update={"event_id": other.event})
            assert worker.process(forged).state == "retry"
            forged = schedule(db, e).model_copy(
                update={"organization_id": other.organization, "event_id": other.event}
            )
            assert worker.process(forged).state == "retry"


def test_collections_cannot_be_shared_even_within_or_across_organizations(face_case):
    _, (a, b, c) = face_case
    for other in (b, c):
        with pytest.raises(psycopg.errors.UniqueViolation):
            config(other, face_collection_reference=collection_reference(a.organization, a.event))


@pytest.mark.parametrize(
    "mode",
    [
        "missing",
        "disabled",
        "null",
        "blank",
        "forged",
        "wrong_provider",
        "expired",
        "pending",
        "deleted",
        "no_acceptance",
        "no_usage",
    ],
)
def test_queue_gates_deny_ineligible_persisted_state(face_case, mode):
    from datetime import UTC, datetime, timedelta

    db, (e, *_) = face_case
    if mode == "missing":
        admin("DELETE FROM marathon.event_ai_configs WHERE event_id=%s", (e.event,))
    elif mode == "no_acceptance":
        admin("DELETE FROM marathon.photo_validation_jobs WHERE photo_id=%s", (e.photo,))
    elif mode == "no_usage":
        admin("DELETE FROM marathon.photo_usage_events WHERE photo_id=%s", (e.photo,))
    else:
        changes = {
            "disabled": dict(face_indexing_enabled=False),
            "null": dict(face_indexing_enabled=False, face_collection_reference=None),
            "blank": dict(face_collection_reference=""),
            "forged": dict(face_collection_reference=collection_reference(uuid4(), e.event)),
            "wrong_provider": dict(provider="aws_rekognition"),
            "expired": dict(face_retention_until=datetime.now(UTC) - timedelta(seconds=1)),
            "pending": dict(collection_deletion_requested_at=datetime.now(UTC)),
            "deleted": dict(
                face_indexing_enabled=False,
                collection_deletion_requested_at=datetime.now(UTC),
                collection_deleted_at=datetime.now(UTC),
            ),
        }[mode]
        config(e, **changes)
    with pytest.raises(ValueError, match="^face_index_unavailable$"):
        schedule(db, e)
    assert not admin(
        "SELECT id FROM marathon.photo_processing_jobs WHERE photo_id=%s AND job_kind='face_index'",
        (e.photo,),
    )
    with pytest.raises(SyntheticFaceError):
        lookup(db, e)


def test_queue_and_publication_concurrency_idempotency_and_search_not_required(face_case):
    db, (e, *_) = face_case
    with ThreadPoolExecutor(4) as pool:
        messages = list(pool.map(lambda _: schedule(db, e), range(8)))
    assert len({m.job_id for m in messages}) == 1
    assert admin(
        "SELECT job_kind,count(*) FROM marathon.photo_processing_jobs WHERE photo_id=%s "
        "GROUP BY job_kind ORDER BY job_kind",
        (e.photo,),
    ) == [("bib_ocr", 1), ("face_index", 1), ("preview", 1)]
    queue = LocalQueue(environment="test")
    publisher = Publisher(db, queue)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(publisher.publish, messages[:2]))
    assert len(queue.messages) == 1
    assert publisher.publish(messages[0]) and len(queue.messages) == 1


def test_missing_context_force_rls_privileges_and_worker_identity(face_case):
    db, (e, *_) = face_case
    with Session(db.worker) as session:
        assert eligible_photo(session, e.organization, e.event, e.photo) is None
        with pytest.raises(SyntheticFaceError):
            lookup_detections(session, e, collection_reference(e.organization, e.event))
        for table in ("event_ai_configs", "photos", "detected_faces", "photo_processing_jobs"):
            assert session.scalar(text(f"SELECT count(*) FROM marathon.{table}")) == 0
            assert session.scalar(
                text(
                    "SELECT relrowsecurity AND relforcerowsecurity "
                    "FROM pg_class WHERE oid=CAST(:name AS regclass)"
                ),
                {"name": f"marathon.{table}"},
            )
    db.verify_validation()
    with db.tenant(e.organization) as session:
        assert session.scalar(text("SELECT current_user<> 'marathon_worker_role'"))
        for table in ("event_ai_configs", "detected_faces", "photos"):
            assert not session.scalar(
                text("SELECT has_table_privilege(current_user,:table,'DELETE,TRUNCATE')"),
                {"table": f"marathon.{table}"},
            )
        assert not session.scalar(
            text(
                "SELECT has_any_column_privilege(current_user,"
                "'marathon.event_ai_configs','UPDATE,INSERT')"
            )
        )
    for column in ("email_normalized", "display_name"):
        with db.tenant(e.organization) as session, pytest.raises(DBAPIError):
            session.execute(text(f"SELECT {column} FROM marathon.registrations"))


def test_duplicate_delivery_and_concurrent_claims_are_safe(face_case):
    db, (e, *_) = face_case
    msg = schedule(db, e)
    worker = SyntheticFaceTestWorker(db, (e,))
    with ThreadPoolExecutor(4) as pool:
        claims = list(pool.map(worker.claim, [msg] * 4))
    jobs = [v for v in claims if isinstance(v, Job)]
    assert len(jobs) == 1
    assert (
        worker.complete(jobs[0], worker.processors["face_index"].prepare(jobs[0])).state
        == "completed"
    )
    queue = LocalQueue(environment="test")
    queue.send(msg)
    queue.send(msg)
    assert batch_handler(queue.receive(), worker, queue, source_arn="local:test") == {
        "batchItemFailures": []
    }
    assert state(db, msg)["attempt_count"] == 1 and len(detections(e)) == 2


def test_stolen_lease_and_forged_job_identity_cannot_write(face_case):
    db, (e, other, *_) = face_case
    msg = schedule(db, e)
    worker = SyntheticFaceTestWorker(db, (e, other))
    old = worker.claim(msg)
    apply = worker.processors["face_index"].prepare(old)
    expire(msg)
    assert worker.complete(old, apply).state == "retry" and not detections(e)
    current = worker.claim(msg)
    assert current.lease_owner != old.lease_owner
    assert worker.complete(old, apply).state == "retry"
    for forged in (replace(current, photo_id=other.photo), replace(current, processing_version=2)):
        with pytest.raises(SyntheticFaceError):
            worker.complete(forged, worker.processors["face_index"].prepare(forged))
    assert (
        worker.complete(current, worker.processors["face_index"].prepare(current)).state
        == "completed"
    )
    assert len(detections(e)) == 2 and not detections(other)


def test_rollback_expiry_retry_budget_and_private_errors(face_case, monkeypatch, caplog):
    db, (e, *_) = face_case
    worker = SyntheticFaceTestWorker(db, (e,))
    msg = schedule(db, e, max_attempts=2)
    original_prepare = worker.processors["face_index"].prepare

    def broken(job):
        apply = original_prepare(job)

        def fail(session):
            apply(session)
            raise RuntimeError("synthetic-private-diagnostics")

        return fail

    monkeypatch.setattr(worker.processors["face_index"], "prepare", broken)
    assert worker.process(msg).state == "retry"
    assert not detections(e) and state(db, msg)["last_error_code"] == "processing_failed"
    expire(msg, due=True)
    assert worker.process(msg).state == "dead_letter"
    assert not detections(e) and state(db, msg)["attempt_count"] == 2
    assert schedule(db, e) == msg and worker.process(msg).state == "dead_letter"
    assert "synthetic-private" not in caplog.text


def test_transient_failure_recovers_without_duplicate_results(face_case, monkeypatch):
    db, (e, *_) = face_case
    worker = SyntheticFaceTestWorker(db, (e,))
    msg = schedule(db, e)
    prepare = worker.processors["face_index"].prepare

    def transient(job):
        raise RuntimeError("synthetic transient")

    monkeypatch.setattr(worker.processors["face_index"], "prepare", transient)
    assert worker.process(msg).state == "retry" and not detections(e)
    monkeypatch.setattr(worker.processors["face_index"], "prepare", prepare)
    expire(msg, due=True)
    assert worker.process(msg).state == "completed" and len(detections(e)) == 2
    assert worker.process(msg).state == "completed" and len(detections(e)) == 2


def test_processing_versions_are_fenced_and_isolated(face_case):
    db, (a, *_) = face_case
    b = replace(a, version=2, slots=(1,))
    worker = SyntheticFaceTestWorker(db, (a, b))
    messages = [schedule(db, e) for e in (a, b)]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(worker.process, messages))
    assert all(v.state == "completed" for v in results)
    assert len(lookup(db, a)) == 2 and len(lookup(db, b)) == 1
    assert not set(lookup(db, a)) & set(lookup(db, b))
    assert len(detections(a)) == 3


def test_live_config_recheck_blocks_prepared_results(face_case):
    from datetime import UTC, datetime

    db, (e, *_) = face_case
    worker = SyntheticFaceTestWorker(db, (e,))
    msg = schedule(db, e)
    job = worker.claim(msg)
    apply = worker.processors["face_index"].prepare(job)
    config(e, collection_deletion_requested_at=datetime.now(UTC))
    with pytest.raises(SyntheticFaceError):
        worker.complete(job, apply)
    assert not detections(e) and state(db, msg)["status"] == "running"


def test_pipeline_acceptance_commits_face_intent_and_replay_once(request, monkeypatch):
    w = request.getfixturevalue("_pipeline_case")
    # Predetermine scope only; collection is derived from canonical persisted event.
    e = SyntheticEvidence(w["org"], w["event"], uuid4(), 1, ())
    config(e)
    try:
        _, uid = upload(w)
        original_send = w["queue"].send

        def committed_send(msg):
            assert admin(
                "SELECT status FROM marathon.photo_validation_jobs WHERE upload_session_id=%s",
                (uid,),
            ) == [("accepted",)]
            assert admin("SELECT id FROM marathon.job_publications WHERE id=%s", (msg.job_id,))
            original_send(msg)

        monkeypatch.setattr(w["queue"], "send", committed_send)
        stored(w, uid, image_bytes())
        assert consume(w)[0] == {"batchItemFailures": []}
        rows = admin(
            "SELECT job_kind FROM marathon.photo_processing_jobs "
            "WHERE event_id=%s ORDER BY job_kind",
            (e.event,),
        )
        assert rows == [("bib_ocr",), ("face_index",), ("preview",)]
        assert len(w["queue"].messages) == 3
        assert w["worker"].process(message(w, uid)).state == "completed"
        assert len(w["queue"].messages) == 3
        face = admin(
            "SELECT id FROM marathon.photo_processing_jobs "
            "WHERE event_id=%s AND job_kind='face_index'",
            (e.event,),
        )[0][0]
        assert admin("SELECT status FROM marathon.job_publications WHERE id=%s", (face,)) == [
            ("published",)
        ]
    finally:
        admin("DELETE FROM marathon.event_ai_configs WHERE event_id=%s", (e.event,))


def test_face_scheduling_failure_rolls_back_acceptance_and_all_intents(request, monkeypatch):
    import marathon_api.worker.pipeline as pipeline

    w = request.getfixturevalue("_pipeline_case")
    e = SyntheticEvidence(w["org"], w["event"], uuid4(), 1, ())
    config(e)
    try:
        _, uid = upload(w)
        stored(w, uid, image_bytes())

        def interrupted(*args, **kwargs):
            raise RuntimeError("synthetic-private-interruption")

        monkeypatch.setattr(pipeline, "enqueue_job", interrupted)
        assert w["worker"].process(message(w, uid)).state == "retry"
        assert admin(
            "SELECT status,attempt_count FROM marathon.photo_validation_jobs "
            "WHERE upload_session_id=%s",
            (uid,),
        ) == [("queued", 1)]
        for table in ("photos", "photo_usage_events", "photo_processing_jobs"):
            assert admin(
                f"SELECT count(*) FROM marathon.{table} WHERE event_id=%s", (e.event,)
            ) == [(0,)]
        assert admin(
            "SELECT count(*) FROM marathon.job_publications "
            "WHERE event_id=%s AND purpose='processing'",
            (e.event,),
        ) == [(0,)]
    finally:
        admin("DELETE FROM marathon.event_ai_configs WHERE event_id=%s", (e.event,))


def test_indexing_creates_no_participant_association_or_visibility(face_case):
    db, (e, *_) = face_case
    before = {
        t: admin(f"SELECT count(*) FROM marathon.{t} WHERE organization_id=%s", (e.organization,))
        for t in (
            "photo_registration_matches",
            "photo_match_reviews",
            "participant_sessions",
            "face_enrollments",
            "participant_consent_events",
            "face_search_requests",
            "download_entitlements",
        )
    }
    assert SyntheticFaceTestWorker(db, (e,)).process(schedule(db, e)).state == "completed"
    for table, count in before.items():
        assert (
            admin(
                f"SELECT count(*) FROM marathon.{table} WHERE organization_id=%s", (e.organization,)
            )
            == count
        )
    assert admin(
        "SELECT publication_status,processing_status FROM marathon.photos WHERE id=%s", (e.photo,)
    ) == [("hidden", "pending")]


def test_late_lease_expiry_rolls_back_all_synthetic_evidence(face_case):
    db, (e, *_) = face_case
    worker = SyntheticFaceTestWorker(db, (e,))
    worker.lease_seconds = 1
    msg = schedule(db, e)
    job = worker.claim(msg)
    apply = worker.processors["face_index"].prepare(job)

    def expire_during_apply(session):
        apply(session)
        session.execute(text("SELECT pg_sleep(1.1)"))

    with pytest.raises(RuntimeError, match="^lease_lost$"):
        worker.complete(job, expire_during_apply)
    assert not detections(e)
    assert state(db, msg)["status"] == "running"
    assert worker.process(msg).state == "completed"
    assert len(detections(e)) == 2


def test_unregistered_manifest_and_replaced_processor_cannot_claim(face_case):
    db, (e, *_) = face_case
    msg = schedule(db, e)
    assert SyntheticFaceTestWorker(db, ()).process(msg).state == "dead_letter"
    assert state(db, msg)["last_error_code"] == "biometrics_disabled"
    other = replace(e, version=2)
    msg = schedule(db, other)
    worker = SyntheticFaceTestWorker(db, (other,))
    worker.processors["face_index"] = object()
    assert worker.process(msg).state == "dead_letter"
    assert not detections(e)


def test_face_candidate_history_consent_and_event_constraints_are_preserved(face_case):
    db, (e, other, *_) = face_case
    assert SyntheticFaceTestWorker(db, (e,)).process(schedule(db, e)).state == "completed"
    registration, consent, enrollment = uuid4(), uuid4(), uuid4()
    admin(
        """INSERT INTO marathon.registrations
        (id,organization_id,event_id,bib_number,email_normalized)
        VALUES (%s,%s,%s,'synthetic-slot','synthetic-slot@example.invalid')""",
        (registration, e.organization, e.event),
    )
    admin(
        """INSERT INTO marathon.participant_consent_events
        (id,organization_id,event_id,registration_id,consent_kind,action,policy_version)
        VALUES (%s,%s,%s,%s,'face_enrollment','granted','synthetic-only')""",
        (consent, e.organization, e.event, registration),
        tenant=e.organization,
    )
    admin(
        """INSERT INTO marathon.face_enrollments
        (id,organization_id,event_id,registration_id,consent_event_id,binding_method)
        VALUES (%s,%s,%s,%s,%s,'staff_verified')""",
        (enrollment, e.organization, e.event, registration, consent),
        tenant=e.organization,
    )
    face = detections(e)[0][0]

    def contribute(event, photo):
        with db.tenant(e.organization) as session:
            return session.scalar(
                text("""SELECT marathon.contribute_photo_match(
                :event,:photo,:registration,'face',NULL,:face,:enrollment, NULL)"""),
                dict(
                    event=event,
                    photo=photo,
                    registration=registration,
                    face=face,
                    enrollment=enrollment,
                ),
            )

    match = contribute(e.event, e.photo)
    assert contribute(e.event, e.photo) == match
    assert admin(
        "SELECT decision,is_active FROM marathon.photo_registration_matches WHERE id=%s", (match,)
    ) == [("candidate", False)]
    assert admin(
        "SELECT to_decision FROM marathon.photo_match_reviews WHERE match_id=%s", (match,)
    ) == [("candidate",)]
    with db.tenant(e.organization) as session, pytest.raises(DBAPIError):
        session.execute(
            text("UPDATE marathon.photo_registration_matches SET decision='approved' WHERE id=:id"),
            {"id": match},
        )
    with pytest.raises(DBAPIError):
        contribute(other.event, other.photo)
    assert not admin(
        "SELECT id FROM marathon.current_photo_registration_matches "
        "WHERE id=%s AND decision='approved'",
        (match,),
    )
    assert admin(
        "SELECT decision FROM marathon.photo_registration_matches WHERE id=%s", (match,)
    ) == [("candidate",)]


def test_lambda_routes_settings_and_provider_guardrails():
    import marathon_api.worker.lambda_handler as entrypoint
    import marathon_api.worker.synthetic_faces as module

    source = inspect.getsource(entrypoint)
    assert "synthetic_faces" not in source and '"face_index":' not in source
    assert "SyntheticFaceTestWorker" not in source
    forbidden = [
        "index_faces",
        "search_faces",
        "search_faces_by_image",
        "detect_faces",
        "compare_faces",
        "create_collection",
    ]
    assert all(name not in inspect.getsource(module) for name in forbidden)
    assert all(
        name not in inspect.getsource(SyntheticRecognizer)
        for name in ("boto3", "Image", "OriginalStore")
    )
    paths = [
        ROOT / "apps/api/src/marathon_api/settings.py",
        *(ROOT / "apps/api/src/marathon_api/routers").glob("*.py"),
    ]
    import re

    for path in paths:
        assert not re.search(r"face_(indexing|search)_enabled\s*=\s*True", path.read_text())
