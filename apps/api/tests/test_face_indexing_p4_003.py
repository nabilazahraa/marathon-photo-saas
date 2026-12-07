"""P4-003 step 1: attested event photo face indexing and event face-data retention.

Real PostgreSQL through the restricted worker LOGIN; the face provider is an in-memory
fake and AWS transport is refused. Images are synthetic blank JPEGs: no real faces.
"""

import logging
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import boto3
import psycopg
import pytest
from botocore.stub import Stubber
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_original_acceptance import accept, acceptance_database  # noqa: F401
from test_original_acceptance import originals as _originals  # noqa: F401
from test_original_validation import image_bytes
from test_worker_runtime import expire, state
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.worker.contracts import ProcessingFailure
from marathon_api.worker.face_index import FaceIndexProcessor, FaceIndexWorker
from marathon_api.worker.face_indexing import REKOGNITION_PROVIDER as PROVIDER
from marathon_api.worker.face_indexing import face_index_eligible, indexing_config
from marathon_api.worker.face_provider import (
    FaceProviderError,
    IndexedFace,
    RekognitionFaceProvider,
    collection_id,
    parse_indexed_faces,
)
from marathon_api.worker.face_retention import sweep_event, sweep_face_retention
from marathon_api.worker.runtime import Worker, enqueue_job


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


class FakeProvider:
    """In-memory collections. Hooks let tests close the gate during a call."""

    def __init__(self, faces_per_photo=2):
        self.faces_per_photo = faces_per_photo
        self.collections: dict[str, set[str]] = {}
        self.calls: list[tuple[str, str]] = []
        self.during_index = None
        self.fail_delete = False
        self.confirm_limit: int | None = None

    def ensure_collection(self, collection):
        self.calls.append(("ensure", collection))
        self.collections.setdefault(collection, set())

    def index_faces(self, collection, image, external_image_id):
        self.calls.append(("index", collection))
        assert isinstance(image, bytes) and len(external_image_id) == 32
        faces = tuple(
            IndexedFace(str(uuid4()), (0.1, 0.2, 0.3, 0.4), Decimal("99.5"))
            for _ in range(self.faces_per_photo)
        )
        self.collections[collection].update(f.face_id for f in faces)
        if self.during_index:
            self.during_index()
        return faces

    def delete_faces(self, collection, face_ids):
        self.calls.append(("delete_faces", collection))
        if self.fail_delete:
            raise FaceProviderError()
        chosen = face_ids[: self.confirm_limit] if self.confirm_limit is not None else face_ids
        self.collections.get(collection, set()).difference_update(chosen)
        return frozenset(chosen)

    def delete_collection(self, collection):
        self.calls.append(("delete_collection", collection))
        if self.fail_delete:
            raise FaceProviderError()
        self.collections.pop(collection, None)


class Originals:
    def read(self, key, *, etag=None):
        return image_bytes(), '"etag"'


def config(org, event, **changes):
    values = dict(
        provider=PROVIDER,
        face_collection_reference=collection_id(org, event),
        face_indexing_enabled=True,
        face_search_enabled=False,
        face_retention_until=None,
        collection_deletion_requested_at=None,
        collection_deleted_at=None,
    )
    values.update(changes)
    admin(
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
        (org, event, *values.values()),
    )


class Case:
    def __init__(self, organization: UUID, event: UUID, photo: UUID):
        self.organization, self.event, self.photo = organization, event, photo

    @property
    def collection(self):
        return collection_id(self.organization, self.event)


@pytest.fixture
def face_case(request):
    db = request.getfixturevalue("acceptance_database")
    originals = request.getfixturevalue("_originals")
    user = uuid4()
    admin(
        "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES (%s,%s,%s)",
        (user, str(user), uuid4().hex + "@example.invalid"),
    )
    cases = []
    for original in originals:
        result = accept(db, original)
        c = Case(original.organization_id, original.event_id, result.photo_id)
        cases.append(c)
        uid = uuid4()
        admin(
            """INSERT INTO marathon.photo_upload_sessions
            (id,organization_id,event_id,upload_batch_id,object_key,status,expires_at,
             completed_at,source_filename)
            VALUES (%s,%s,%s,%s,%s,'completed',now()+interval '1 hour',now(),%s)""",
            (
                uid,
                c.organization,
                c.event,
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
            (c.organization, c.event, uid, original.source_filename, c.photo),
            tenant=c.organization,
        )
        config(c.organization, c.event)
        attest(c, user)
    yield db, tuple(cases), user
    orgs = list({c.organization for c in cases})
    for table in (
        "event_face_attestations",
        "detected_faces",
        "event_ai_configs",
        "photo_validation_jobs",
        "photo_upload_sessions",
    ):
        admin(f"DELETE FROM marathon.{table} WHERE organization_id=ANY(%s::uuid[])", (orgs,))
    admin("DELETE FROM marathon.app_users WHERE id=%s", (user,))


def attest(c, user):
    admin(
        """INSERT INTO marathon.event_face_attestations
        (organization_id,event_id,attested_by_user_id,attestation_version)
        VALUES (%s,%s,%s,'organizer-2026-12-07')""",
        (c.organization, c.event, user),
    )


def revoke(c, user):
    admin(
        """UPDATE marathon.event_face_attestations SET revoked_at=clock_timestamp(),
        revoked_by_user_id=%s WHERE organization_id=%s AND event_id=%s AND revoked_at IS NULL""",
        (user, c.organization, c.event),
    )


def schedule(db, c):
    with db.tenant(c.organization) as session:
        return enqueue_job(
            session,
            organization_id=c.organization,
            event_id=c.event,
            photo_id=c.photo,
            job_kind="face_index",
        )


def worker(db, provider):
    return FaceIndexWorker(db, lambda org, event: Originals(), provider)


def faces(c):
    return admin(
        """SELECT provider_face_reference,retention_until,provider_deletion_requested_at,
        provider_deleted_at FROM marathon.detected_faces WHERE photo_id=%s""",
        (c.photo,),
    )


def ai(c):
    return admin(
        """SELECT face_indexing_enabled,face_search_enabled,collection_deletion_requested_at,
        collection_deleted_at FROM marathon.event_ai_configs
        WHERE organization_id=%s AND event_id=%s""",
        (c.organization, c.event),
    )[0]


# --- Indexing gate --------------------------------------------------------------------


def test_attested_event_indexes_into_its_own_collection_with_deadline(face_case):
    db, (c, *_), _ = face_case
    provider = FakeProvider()
    assert worker(db, provider).process(schedule(db, c)).state == "completed"
    rows = faces(c)
    assert len(rows) == 2 and {r[0] for r in rows} == provider.collections[c.collection]
    assert {kind for kind, _ in provider.calls} == {"ensure", "index"}
    assert {col for _, col in provider.calls} == {c.collection}
    attested = admin(
        "SELECT attested_at FROM marathon.event_face_attestations WHERE event_id=%s", (c.event,)
    )[0][0]
    # No event start time: 90 days after the first attestation.
    assert all(r[1] == attested + timedelta(days=90) for r in rows)


def test_deadline_uses_event_start_and_earlier_configured_retention(face_case):
    db, (c, *_), _ = face_case
    admin("UPDATE marathon.events SET starts_at=now() WHERE id=%s", (c.event,))
    starts = admin("SELECT starts_at FROM marathon.events WHERE id=%s", (c.event,))[0][0]
    with db.tenant(c.organization) as session:
        row = indexing_config(session, c.organization, c.event, c.photo)
    assert row is not None and row["delete_after"] == starts + timedelta(days=90)
    earlier = starts + timedelta(days=10)
    config(c.organization, c.event, face_retention_until=earlier)
    with db.tenant(c.organization) as session:
        assert indexing_config(session, c.organization, c.event, c.photo)["delete_after"] == earlier


@pytest.mark.parametrize(
    "closing",
    [
        "no_attestation",
        "revoked",
        "disabled",
        "deletion_requested",
        "archived",
        "past_deadline",
        "synthetic_provider",
        "foreign_collection",
        "photo_deleted",
        "retention_passed",
        "attested_over_90_days_ago",
    ],
)
def test_closed_gate_refuses_scheduling_and_claim_without_provider_calls(face_case, closing):
    db, (c, *_), user = face_case
    msg = schedule(db, c)
    if closing == "no_attestation":
        admin("DELETE FROM marathon.event_face_attestations WHERE event_id=%s", (c.event,))
    elif closing == "revoked":
        revoke(c, user)
    elif closing == "disabled":
        config(c.organization, c.event, face_indexing_enabled=False)
    elif closing == "deletion_requested":
        # Indexing left enabled so only the deletion-request clause closes the gate.
        config(c.organization, c.event, collection_deletion_requested_at=datetime.now(UTC))
    elif closing == "archived":
        admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    elif closing == "past_deadline":
        admin(
            "UPDATE marathon.events SET starts_at=now()-interval '91 days' WHERE id=%s",
            (c.event,),
        )
    elif closing == "synthetic_provider":
        config(c.organization, c.event, provider="synthetic_p3_015")
    elif closing == "foreign_collection":
        config(c.organization, c.event, face_collection_reference=collection_id(uuid4(), uuid4()))
    elif closing == "retention_passed":
        admin(
            "UPDATE marathon.event_ai_configs SET face_retention_until=now()-interval '1 second' "
            "WHERE event_id=%s",
            (c.event,),
        )
    elif closing == "attested_over_90_days_ago":
        # No event start time: the deadline is the first attestation + 90 days.
        admin("DELETE FROM marathon.event_face_attestations WHERE event_id=%s", (c.event,))
        admin(
            """INSERT INTO marathon.event_face_attestations
            (organization_id,event_id,attested_by_user_id,attestation_version,attested_at)
            VALUES (%s,%s,%s,'organizer-2026-12-07',now()-interval '91 days')""",
            (c.organization, c.event, user),
        )
    elif closing == "photo_deleted":
        admin(
            """INSERT INTO marathon.photo_deletions
            (organization_id,event_id,photo_id,source,deleted_by_user_id)
            VALUES (%s,%s,%s,'organizer',%s)""",
            (c.organization, c.event, c.photo, user),
            tenant=c.organization,
        )
    with pytest.raises(ValueError, match="^face_index_unavailable$"):
        schedule(db, c)
    with db.tenant(c.organization) as session:
        assert not face_index_eligible(session, c.organization, c.event, c.photo)
    provider = FakeProvider()
    assert worker(db, provider).process(msg).state == "dead_letter"
    assert state(db, msg)["last_error_code"] == "biometrics_disabled"
    assert not provider.calls and not faces(c)
    if closing == "photo_deleted":
        admin("DELETE FROM marathon.photo_deletions WHERE photo_id=%s", (c.photo,))


def test_runtimes_without_the_face_claim_still_deny(face_case):
    db, (c, *_), _ = face_case
    msg = schedule(db, c)
    provider = FakeProvider()
    processor = FaceIndexProcessor(db, lambda org, event: Originals(), provider)
    # Registering the real processor on a plain Worker grants nothing.
    assert Worker(db, {"face_index": processor}).process(msg).state == "dead_letter"
    assert state(db, msg)["last_error_code"] == "biometrics_disabled"
    assert not provider.calls and not faces(c)
    with pytest.raises(ValueError):
        FaceIndexWorker(db, lambda o, e: Originals(), provider, {"face_index": processor})


def test_forged_tenant_or_event_messages_write_nothing(face_case):
    db, cases, _ = face_case
    provider = FakeProvider()
    w = worker(db, provider)
    for c in cases:
        for other in cases:
            if other is c:
                continue
            msg = schedule(db, c)
            assert w.process(msg.model_copy(update={"event_id": other.event})).state == "retry"
            forged = msg.model_copy(
                update={"organization_id": other.organization, "event_id": other.event}
            )
            assert w.process(forged).state == "retry"
    assert not provider.calls and all(not faces(c) for c in cases)
    for c in cases:
        assert w.process(schedule(db, c)).state == "completed"
    assert len({col for _, col in provider.calls}) == 3
    assert all(len(faces(c)) == 2 for c in cases)


def test_gate_closing_during_provider_call_deletes_new_faces(face_case):
    db, (c, *_), user = face_case
    provider = FakeProvider()
    provider.during_index = lambda: revoke(c, user)
    msg = schedule(db, c)
    assert worker(db, provider).process(msg).state == "retry"
    assert state(db, msg)["last_error_code"] == "biometrics_disabled"
    assert ("delete_faces", c.collection) in provider.calls
    assert provider.collections[c.collection] == set() and not faces(c)


def test_gate_closing_before_apply_rolls_back(face_case):
    db, (c, *_), user = face_case
    provider = FakeProvider()
    w = worker(db, provider)
    job = w.claim(schedule(db, c))
    apply = w.processors["face_index"].prepare(job)
    assert len(provider.collections[c.collection]) == 2
    revoke(c, user)
    with pytest.raises(ProcessingFailure):
        w.complete(job, apply)
    assert not faces(c)
    # Not recorded, so removed from the provider at once (review F2).
    assert provider.collections[c.collection] == set()


def test_lost_lease_after_indexing_removes_unrecorded_faces(face_case):
    db, (c, *_), _ = face_case
    provider = FakeProvider()
    w = worker(db, provider)
    msg = schedule(db, c)
    job = w.claim(msg)
    apply = w.processors["face_index"].prepare(job)
    expire(msg)
    assert w.complete(job, apply).state == "retry"
    assert not faces(c) and provider.collections[c.collection] == set()


def test_gate_closing_before_provider_call_makes_no_call(face_case):
    db, (c, *_), user = face_case
    provider = FakeProvider()

    class Revoking(Originals):
        def read(self, key, *, etag=None):
            revoke(c, user)
            return super().read(key, etag=etag)

    w = FaceIndexWorker(db, lambda org, event: Revoking(), provider)
    msg = schedule(db, c)
    assert w.process(msg).state == "retry"
    assert state(db, msg)["last_error_code"] == "biometrics_disabled"
    assert not provider.calls and not faces(c)


def test_deletion_request_waits_for_in_flight_provider_call(face_case):
    db, (c, *_), _ = face_case
    provider = FakeProvider()
    blocked = []

    def request_during_call():
        admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
        try:
            with db.tenant(c.organization) as session:
                session.execute(text("SET LOCAL lock_timeout='300ms'"))
                session.execute(
                    text("SELECT marathon.request_face_data_deletion(:e)"), {"e": c.event}
                )
        except DBAPIError as error:
            blocked.append(isinstance(error.orig, psycopg.errors.LockNotAvailable))

    provider.during_index = request_during_call
    msg = schedule(db, c)
    assert worker(db, provider).process(msg).state == "retry"
    # The request could not interleave with the call (review F3); the gate then
    # closed after the call and the new faces were removed.
    assert blocked == [True]
    assert provider.collections[c.collection] == set() and not faces(c)
    assert ai(c)[2] is None
    assert sweep_event(db, provider, c.organization, c.event).collections_deleted == 1


def test_provider_failure_logs_and_errors_carry_no_identifiers(face_case, caplog):
    db, (c, *_), _ = face_case

    class Failing(FakeProvider):
        def index_faces(self, collection, image, external_image_id):
            raise FaceProviderError()

    caplog.set_level(logging.DEBUG)
    msg = schedule(db, c)
    assert worker(db, Failing()).process(msg).state == "retry"
    assert state(db, msg)["last_error_code"] == "processing_failed"
    for secret in (c.collection, c.photo.hex, str(c.photo)):
        assert secret not in caplog.text


# --- Database rights ------------------------------------------------------------------


def test_attestations_are_tenant_isolated_and_not_writable_by_services(face_case):
    db, cases, user = face_case
    a, b = cases[0], cases[2]
    with db.tenant(a.organization) as session:
        seen = set(session.scalars(text("SELECT event_id FROM marathon.event_face_attestations")))
    assert a.event in seen and b.event not in seen
    with db.worker.connect() as conn:
        assert not conn.scalar(text("SELECT count(*) FROM marathon.event_face_attestations"))
    for dsn in (str(db.worker.url.render_as_string(hide_password=False)), None):
        target = dsn or os.environ["MARATHON_APP_DSN"]
        with psycopg.connect(target.replace("+psycopg", "")) as conn:
            conn.execute(
                "SELECT set_config('marathon.organization_id',%s,false)", (str(a.organization),)
            )
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(
                    """INSERT INTO marathon.event_face_attestations
                    (organization_id,event_id,attested_by_user_id,attestation_version)
                    VALUES (%s,%s,%s,'x')""",
                    (a.organization, a.event, user),
                )


def test_attestation_is_immutable_and_revoked_once(face_case):
    _, (c, *_), user = face_case
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        admin(
            "UPDATE marathon.event_face_attestations SET attestation_version='v2' "
            "WHERE event_id=%s",
            (c.event,),
        )
    revoke(c, user)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        admin(
            "UPDATE marathon.event_face_attestations SET revoked_at=NULL,revoked_by_user_id=NULL "
            "WHERE event_id=%s",
            (c.event,),
        )
    attest(c, user)  # a fresh attestation is a new row
    with pytest.raises(psycopg.errors.UniqueViolation):
        attest(c, user)


@pytest.mark.parametrize(
    "assignment",
    [
        "face_indexing_enabled=false",
        "face_search_enabled=true",
        "collection_deletion_requested_at=now()",
        "face_collection_reference='marathon-other'",
    ],
)
def test_worker_has_no_write_right_on_event_face_config(face_case, assignment):
    db, (c, *_), _ = face_case
    with pytest.raises(DBAPIError) as error, db.tenant(c.organization) as session:
        session.execute(
            text(f"UPDATE marathon.event_ai_configs SET {assignment} WHERE event_id=:e"),
            {"e": c.event},
        )
    assert isinstance(error.value.orig, psycopg.errors.InsufficientPrivilege)


def test_deletion_functions_scope_to_own_tenant_and_due_events(face_case):
    db, (c, other, foreign), _ = face_case
    for function in ("request_face_data_deletion", "confirm_face_collection_deleted"):
        with pytest.raises(DBAPIError), db.worker.begin() as conn:
            conn.execute(text(f"SELECT marathon.{function}(:e)"), {"e": c.event})
    with db.tenant(c.organization) as session:
        # Not due: nothing changes; nothing pending to confirm.
        assert (
            session.scalar(text("SELECT marathon.request_face_data_deletion(:e)"), {"e": c.event})
            is False
        )
        assert (
            session.scalar(
                text("SELECT marathon.confirm_face_collection_deleted(:e)"), {"e": c.event}
            )
            is None
        )
    admin(
        "UPDATE marathon.events SET status='archived' WHERE id=ANY(%s)", ([c.event, foreign.event],)
    )
    with db.tenant(c.organization) as session:
        # Another tenant's due event is invisible from this organization's context.
        assert (
            session.scalar(
                text("SELECT marathon.request_face_data_deletion(:e)"), {"e": foreign.event}
            )
            is False
        )
        assert (
            session.scalar(text("SELECT marathon.request_face_data_deletion(:e)"), {"e": c.event})
            is True
        )
    assert ai(c)[2] is not None and ai(foreign)[2] is None and ai(other)[2] is None
    assert ai(c)[0] is False and ai(other)[0] is True


def test_worker_cannot_rewind_face_deletion(face_case):
    db, (c, *_), _ = face_case
    assert worker(db, FakeProvider()).process(schedule(db, c)).state == "completed"
    admin(
        "UPDATE marathon.detected_faces SET provider_deletion_requested_at=now() WHERE photo_id=%s",
        (c.photo,),
    )
    for column in ("provider_deletion_requested_at", "provider_deleted_at"):
        if column == "provider_deleted_at":
            admin(
                "UPDATE marathon.detected_faces SET provider_deleted_at=now() WHERE photo_id=%s",
                (c.photo,),
            )
        with pytest.raises(DBAPIError) as error, db.tenant(c.organization) as session:
            session.execute(
                text(f"UPDATE marathon.detected_faces SET {column}=NULL WHERE photo_id=:p"),
                {"p": c.photo},
            )
        assert isinstance(error.value.orig, psycopg.errors.InsufficientPrivilege)


def test_database_refuses_starting_a_face_job_for_unattested_events(face_case):
    db, (c, *_), user = face_case
    msg = schedule(db, c)
    revoke(c, user)
    # Bypassing the Python claim still cannot move the job to running (delta N2).
    with pytest.raises(DBAPIError) as error, db.tenant(c.organization) as session:
        session.execute(
            text("""UPDATE marathon.photo_processing_jobs SET status='running',
            attempt_count=attempt_count+1,lease_owner='synthetic-lease',
            lease_expires_at=clock_timestamp()+interval '60 seconds',
            started_at=clock_timestamp() WHERE id=:job"""),
            {"job": msg.job_id},
        )
    assert isinstance(error.value.orig, psycopg.errors.InsufficientPrivilege)


def test_post_call_failure_removes_new_faces(face_case, monkeypatch):
    db, (c, *_), _ = face_case
    provider = FakeProvider()
    w = worker(db, provider)
    job = w.claim(schedule(db, c))
    calls = []
    real = indexing_config

    def failing(session, *args, **kwargs):
        calls.append(1)
        if len(calls) == 3:  # the re-check right after the provider call
            raise RuntimeError("synthetic database failure")
        return real(session, *args, **kwargs)

    monkeypatch.setattr("marathon_api.worker.face_index.indexing_config", failing)
    with pytest.raises(RuntimeError):
        w.processors["face_index"].prepare(job)
    assert provider.collections[c.collection] == set() and not faces(c)


def test_database_refuses_face_records_for_unattested_events(face_case):
    db, (c, *_), user = face_case
    revoke(c, user)
    # A worker bug or compromise still cannot record a face (review F1).
    with pytest.raises(DBAPIError) as error, db.tenant(c.organization) as session:
        session.execute(
            text("""INSERT INTO marathon.detected_faces
            (organization_id,event_id,photo_id,provider_face_reference)
            VALUES (:o,:e,:p,:r)"""),
            {"o": c.organization, "e": c.event, "p": c.photo, "r": str(uuid4())},
        )
    assert isinstance(error.value.orig, psycopg.errors.InsufficientPrivilege)
    # The API principal has no write right on detected faces at all (review F6).
    with psycopg.connect(os.environ["MARATHON_APP_DSN"].replace("+psycopg", "")) as conn:
        conn.execute(
            "SELECT set_config('marathon.organization_id',%s,false)", (str(c.organization),)
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "UPDATE marathon.detected_faces SET provider_deleted_at=NULL WHERE photo_id=%s",
                (c.photo,),
            )


def test_retention_listing_returns_only_identifiers(face_case):
    db, (c, *_), _ = face_case
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    with db.tenant(uuid4()) as session:
        rows = session.execute(text("SELECT * FROM marathon.list_face_retention_scopes(100)")).all()
    assert (c.organization, c.event) in [tuple(r) for r in rows]
    assert all(len(r) == 2 for r in rows)
    with pytest.raises(DBAPIError), db.tenant(uuid4()) as session:
        session.execute(text("SELECT * FROM marathon.list_face_retention_scopes(101)"))
    # Without the definer, the worker sees no other tenant's configuration.
    with db.tenant(uuid4()) as session:
        assert not session.scalar(text("SELECT count(*) FROM marathon.event_ai_configs"))


# --- Retention sweep ------------------------------------------------------------------


def index_all(db, cases, provider):
    w = worker(db, provider)
    for c in cases:
        assert w.process(schedule(db, c)).state == "completed"


@pytest.mark.parametrize("trigger", ["archived", "past_deadline", "revoked"])
def test_due_event_collection_deleted_and_confirmed(face_case, trigger):
    db, (c, other, foreign), user = face_case
    provider = FakeProvider()
    index_all(db, (c, other, foreign), provider)
    if trigger == "archived":
        admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    elif trigger == "past_deadline":
        admin(
            "UPDATE marathon.events SET starts_at=now()-interval '91 days' WHERE id=%s",
            (c.event,),
        )
    else:
        revoke(c, user)
    provider.calls.clear()
    result = sweep_face_retention(db, provider, session_organization=uuid4(), scope_limit=100)
    assert result.collections_deleted >= 1
    assert provider.calls == [("delete_collection", c.collection)]
    assert c.collection not in provider.collections
    enabled, search, requested, deleted = ai(c)
    assert not enabled and not search and requested is not None and deleted is not None
    assert all(r[2] is not None and r[3] is not None for r in faces(c))
    # Other event and other tenant untouched.
    for o in (other, foreign):
        assert ai(o)[0] and all(r[3] is None for r in faces(o))
        assert provider.collections[o.collection]
    provider.calls.clear()
    sweep_face_retention(db, provider, session_organization=uuid4(), scope_limit=100)
    assert not provider.calls


def test_provider_failure_keeps_deletion_pending_until_confirmed(face_case, caplog):
    db, (c, *_), _ = face_case
    provider = FakeProvider()
    index_all(db, (c,), provider)
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    provider.fail_delete = True
    caplog.set_level(logging.DEBUG)
    assert sweep_event(db, provider, c.organization, c.event).pending == 1
    enabled, _, requested, deleted = ai(c)
    assert not enabled and requested is not None and deleted is None
    assert all(r[2] is not None and r[3] is None for r in faces(c))
    for secret in [c.collection, *[r[0] for r in faces(c)]]:
        assert secret not in caplog.text
    provider.fail_delete = False
    assert sweep_event(db, provider, c.organization, c.event).collections_deleted == 1
    assert ai(c)[3] is not None and all(r[3] is not None for r in faces(c))


def test_sweep_waits_for_live_face_job_lease(face_case):
    db, (c, *_), _ = face_case
    provider = FakeProvider()
    w = worker(db, provider)
    job = w.claim(schedule(db, c))
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    assert sweep_event(db, provider, c.organization, c.event).pending == 1
    assert ("delete_collection", c.collection) not in provider.calls
    # The in-flight job now finds the gate closed and writes nothing.
    with pytest.raises(ProcessingFailure):
        w.processors["face_index"].prepare(job)
    admin(
        "UPDATE marathon.photo_processing_jobs SET lease_expires_at=clock_timestamp() "
        "WHERE photo_id=%s AND job_kind='face_index'",
        (c.photo,),
    )
    assert sweep_event(db, provider, c.organization, c.event).collections_deleted == 1


def test_individually_marked_faces_deleted_only_when_confirmed(face_case):
    db, (c, *_), _ = face_case
    provider = FakeProvider(faces_per_photo=3)
    index_all(db, (c,), provider)
    admin(
        "UPDATE marathon.detected_faces SET provider_deletion_requested_at=now() WHERE photo_id=%s",
        (c.photo,),
    )
    provider.confirm_limit = 1
    result = sweep_event(db, provider, c.organization, c.event)
    assert result.faces_deleted == 1 and result.pending == 1
    assert ai(c)[0] and ai(c)[3] is None  # event stays enabled; collection kept
    provider.confirm_limit = None
    assert sweep_event(db, provider, c.organization, c.event).faces_deleted == 2
    assert all(r[3] is not None for r in faces(c))


def test_sweep_never_acts_on_a_foreign_collection_reference(face_case):
    db, (c, *_), _ = face_case
    config(c.organization, c.event, face_collection_reference=collection_id(uuid4(), uuid4()))
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    provider = FakeProvider()
    assert sweep_event(db, provider, c.organization, c.event).scope_errors == 1
    assert not provider.calls and ai(c)[2] is None
    # Never listed, so it cannot crowd out other due events (review F4).
    with db.tenant(uuid4()) as session:
        rows = session.execute(text("SELECT * FROM marathon.list_face_retention_scopes(100)")).all()
    assert (c.organization, c.event) not in [tuple(r) for r in rows]


def test_confirm_deletion_cannot_reach_another_tenant(face_case):
    db, (c, _, foreign), _ = face_case
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (foreign.event,))
    with db.tenant(foreign.organization) as session:
        assert session.scalar(
            text("SELECT marathon.request_face_data_deletion(:e)"), {"e": foreign.event}
        )
    with db.tenant(c.organization) as session:
        assert (
            session.scalar(
                text("SELECT marathon.confirm_face_collection_deleted(:e)"), {"e": foreign.event}
            )
            is None
        )
    assert ai(foreign)[2] is not None and ai(foreign)[3] is None


# --- Rekognition adapter (stubbed SDK, no transport) ----------------------------------


def rekognition():
    client = boto3.client(
        "rekognition",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    return client, Stubber(client)


COLLECTION = collection_id(UUID(int=1), UUID(int=2))
FACE = "11111111-2222-3333-4444-555555555555"


def face_record(face_id=FACE, confidence=99.9):
    return {
        "Face": {
            "FaceId": face_id,
            "BoundingBox": {"Left": 0.1, "Top": 0.1, "Width": 0.2, "Height": 0.3},
            "Confidence": confidence,
        }
    }


def test_rekognition_index_parses_and_bounds_output():
    client, stub = rekognition()
    stub.add_response(
        "index_faces",
        {"FaceRecords": [face_record()]},
        {
            "CollectionId": COLLECTION,
            "Image": {"Bytes": b"jpeg"},
            "ExternalImageId": "a" * 32,
            "DetectionAttributes": ["DEFAULT"],
            "MaxFaces": 100,
            "QualityFilter": "AUTO",
        },
    )
    with stub:
        (face,) = RekognitionFaceProvider(client).index_faces(COLLECTION, b"jpeg", "a" * 32)
    assert face.face_id == FACE and str(face.confidence) == "99.90"
    assert FACE not in repr(face)


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"FaceRecords": [face_record("not-a-face-id")]},
        {"FaceRecords": [face_record(confidence=101)]},
        {"FaceRecords": [face_record(), face_record()]},
        {"FaceRecords": [face_record(str(uuid4())) for _ in range(101)]},
    ],
)
def test_malformed_provider_output_rejected_without_echo(response):
    with pytest.raises(FaceProviderError) as error:
        parse_indexed_faces(response)
    assert str(error.value) == "face_provider_unavailable" and error.value.__cause__ is None


def test_rekognition_errors_are_fixed_codes_and_absence_confirms_deletion():
    client, stub = rekognition()
    provider = RekognitionFaceProvider(client)
    stub.add_client_error("create_collection", "ResourceAlreadyExistsException")
    stub.add_client_error("index_faces", "AccessDeniedException", COLLECTION)
    stub.add_client_error("delete_faces", "ResourceNotFoundException")
    stub.add_response("delete_faces", {"DeletedFaces": [str(uuid4())]})
    stub.add_client_error("delete_collection", "ResourceNotFoundException")
    stub.add_client_error("delete_collection", "ThrottlingException")
    with stub:
        provider.ensure_collection(COLLECTION)
        with pytest.raises(FaceProviderError) as error:
            provider.index_faces(COLLECTION, b"jpeg", "a" * 32)
        assert COLLECTION not in str(error.value) and error.value.__context__ is None
        assert provider.delete_faces(COLLECTION, (FACE,)) == {FACE}
        assert provider.delete_faces(COLLECTION, (FACE,)) == frozenset()
        provider.delete_collection(COLLECTION)
        with pytest.raises(FaceProviderError):
            provider.delete_collection(COLLECTION)


@pytest.mark.parametrize(
    "call",
    [
        lambda p: p.ensure_collection("other-collection"),
        lambda p: p.index_faces(COLLECTION, b"", "a" * 32),
        lambda p: p.index_faces(COLLECTION, b"x" * (5 * 1024 * 1024 + 1), "a" * 32),
        lambda p: p.index_faces(COLLECTION, b"jpeg", "../key"),
        lambda p: p.delete_faces(COLLECTION, ()),
        lambda p: p.delete_faces(COLLECTION, ("bad",)),
        lambda p: p.delete_collection("marathon-" + "0" * 10),
    ],
)
def test_rekognition_rejects_invalid_inputs_before_any_call(call):
    client, stub = rekognition()
    with stub, pytest.raises(FaceProviderError):
        call(RekognitionFaceProvider(client))


# --- Hosted wiring --------------------------------------------------------------------


def test_lambda_runtime_installs_face_claim_and_still_refuses_unattested(face_case, monkeypatch):
    from unittest.mock import MagicMock

    from marathon_api.worker import lambda_handler
    from marathon_api.worker.face_index import FacePipelineWorker

    db, (c, *_), user = face_case
    sdk = MagicMock()
    monkeypatch.setenv("MARATHON_WORKER_DSN", db.worker.url.render_as_string(hide_password=False))
    monkeypatch.setenv("MARATHON_ORIGINALS_BUCKET", "synthetic-originals")
    monkeypatch.setenv("MARATHON_PREVIEWS_BUCKET", "synthetic-previews")
    monkeypatch.setenv(
        "MARATHON_WORKER_QUEUE_URL", "https://sqs.us-east-1.amazonaws.com/000000000000/synthetic"
    )
    monkeypatch.setenv("MARATHON_WORKER_QUEUE_ARN", "arn:aws:sqs:us-east-1:000000000000:synthetic")
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: sdk)
    monkeypatch.setattr(lambda_handler, "WorkerDatabase", lambda config: db)
    lambda_handler._runtime.cache_clear()
    try:
        worker, _, _, _, _ = lambda_handler._runtime()
        assert isinstance(worker, FacePipelineWorker)
        assert isinstance(worker.face_provider, RekognitionFaceProvider)
        msg = schedule(db, c)
        revoke(c, user)
        assert worker.process(msg).state == "dead_letter"
        assert state(db, msg)["last_error_code"] == "biometrics_disabled"
        assert not sdk.index_faces.called and not sdk.create_collection.called
    finally:
        lambda_handler._runtime.cache_clear()


def test_recovery_flag_runs_face_retention_sweep(face_case, monkeypatch):
    from marathon_api.worker import lambda_handler
    from marathon_api.worker.face_index import FacePipelineWorker
    from marathon_api.worker.queue import LocalQueue
    from marathon_api.worker.reconcile import recovery_handler

    db, (c, *_), _ = face_case
    provider = FakeProvider()
    index_all(db, (c,), provider)
    queue = LocalQueue(environment="test")
    worker = FacePipelineWorker(db, {}, queue, lambda org, event: Originals(), provider)
    monkeypatch.setattr(lambda_handler, "_runtime", lambda: (worker, queue, "local:test", None, ""))
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    scope = {"organization_id": str(c.organization), "event_id": str(c.event)}
    assert "face_retention" not in recovery_handler(scope)
    assert ai(c)[3] is None
    outcome = recovery_handler({**scope, "purge_face_data": True})
    assert outcome["face_retention"]["collections_deleted"] >= 1
    assert ai(c)[3] is not None and c.collection not in provider.collections


def test_rekognition_face_not_found_confirms_but_other_failures_stay_pending():
    client, stub = rekognition()
    other = str(uuid4())
    stub.add_response(
        "delete_faces",
        {
            "UnsuccessfulFaceDeletions": [
                {"FaceId": FACE, "Reasons": ["FACE_NOT_FOUND"]},
                {"FaceId": other, "Reasons": ["ASSOCIATED_TO_AN_EXISTING_USER"]},
            ]
        },
    )
    with stub:
        assert RekognitionFaceProvider(client).delete_faces(COLLECTION, (FACE, other)) == {FACE}
