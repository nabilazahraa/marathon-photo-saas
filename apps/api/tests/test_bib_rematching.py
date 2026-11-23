"""Current-head 0012: real RLS/concurrency, bounded asynchronous re-matching, no AWS."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import evidence, process, results, runner, sql
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import expire
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.worker.bib_rematch import verify_matching
from marathon_api.worker.contracts import ProcessingMessage
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.publication import Publisher
from marathon_api.worker.queue import LocalQueue


@pytest.fixture
def rematch_case(request):
    w = request.getfixturevalue("_ocr_case")
    queue = LocalQueue(environment="test")
    w["client"].app.state.context = replace(w["client"].app.state.context, queue=queue)
    worker = PipelineWorker(w["db"], {"bib_ocr": w["ocr"]}, queue, lambda org, event: None)
    w.update(sweeper=worker, queue=queue)
    yield w
    for table in (
        "download_events",
        "download_entitlements",
        "photo_match_reviews",
        "photo_registration_matches",
        "face_enrollments",
        "participant_consent_events",
        "detected_faces",
    ):
        sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["org"],))


def page_messages(w):
    return [
        ProcessingMessage(organization_id=w["org"], event_id=w["event"], job_id=row[0])
        for row in sql(
            """SELECT id FROM marathon.bib_rematch_pages WHERE organization_id=%s
            AND event_id=%s AND status='queued'""",
            (w["org"], w["event"]),
        )
    ]


def drain(w):
    for _ in range(20):
        pages = page_messages(w)
        if not pages:
            break
        for page in pages:
            assert w["sweeper"].process(page).state == "completed"
    else:
        pytest.fail("Synthetic rematch did not finish bounded pages")
    jobs = sql(
        """SELECT j.id FROM marathon.bib_rematch_jobs r JOIN marathon.photo_processing_jobs j
        ON (j.organization_id,j.event_id,j.id)=(r.organization_id,r.event_id,r.job_id)
        WHERE r.organization_id=%s AND r.event_id=%s AND j.status='queued'""",
        (w["org"], w["event"]),
    )
    for (identifier,) in jobs:
        message = ProcessingMessage(
            organization_id=w["org"], event_id=w["event"], job_id=identifier
        )
        assert w["sweeper"].process(message).state == "completed"


def current(w):
    return sql(
        """SELECT id,registration_id,decision FROM marathon.current_photo_registration_matches
        WHERE organization_id=%s AND event_id=%s AND photo_id=%s ORDER BY id""",
        (w["org"], w["event"], w["photo"]),
    )


def revision(w):
    return sql(
        "SELECT revision FROM marathon.bib_rematch_state WHERE organization_id=%s AND event_id=%s",
        (w["org"], w["event"]),
    )


def import_csv(w, lines):
    response = w["client"].post(
        f"/v1/organizer/events/{w['event']}/registrations/imports",
        headers={"Authorization": "Bearer owner", "Content-Type": "text/csv"},
        content=("bib,email,status\n" + lines).encode(),
    )
    assert response.status_code == 201, response.text
    return response


def test_successful_import_publishes_one_control_message_and_automatically_rematches(rematch_case):
    w = rematch_case
    assert process(w).state == "completed" and not results(w)
    response = import_csv(w, "0001,synthetic@example.invalid,active\n")
    path = f"/v1/organizer/events/{w['event']}/registrations/imports/{response.json()['id']}/commit"
    headers = {"Authorization": "Bearer owner"}
    assert w["client"].post(path, headers=headers).status_code == 200
    assert len(w["queue"].messages) == 1 and len(page_messages(w)) == 1
    assert not results(w)  # HTTP does not perform OCR or per-photo scheduling.
    before = revision(w)
    assert w["client"].post(path, headers=headers).status_code == 409
    assert revision(w) == before and len(w["queue"].messages) == 1
    drain(w)
    assert len(current(w)) == 1 and current(w)[0][2] == "candidate"
    assert len(w["ocr_sdk"].calls) == 1
    count = sql(
        "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
    )
    drain(w)
    assert (
        sql("SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],))
        == count
    )


def test_invalid_and_rolled_back_roster_changes_create_no_work(rematch_case):
    w = rematch_case
    response = import_csv(
        w, "0001,synthetic@example.invalid,active\n0001,other@example.invalid,active\n"
    )
    assert response.json()["status"] == "failed" and not page_messages(w)
    with pytest.raises(RuntimeError), psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            """INSERT INTO marathon.registrations
            (organization_id,event_id,bib_number,email_normalized)
            VALUES (%s,%s,'0001','rollback@example.invalid')""",
            (w["org"], w["event"]),
        )
        raise RuntimeError("synthetic rollback")
    assert not page_messages(w) and not w["queue"].messages and revision(w) == []


@pytest.mark.parametrize("change", ["withdrawal", "bib", "rule", "ocr_correction"])
def test_candidates_deactivate_and_reactivate_without_deleting_or_changing_review(
    rematch_case, change
):
    w = rematch_case
    registration = runner(w)
    assert process(w).state == "completed"
    drain(w)
    before = results(w)
    raw = evidence(w)
    if change == "withdrawal":
        statement = "UPDATE marathon.registrations SET status=%s WHERE id=%s"
        values = ("withdrawn", "active", registration)
    elif change == "bib":
        statement = "UPDATE marathon.registrations SET bib_number=%s WHERE id=%s"
        values = ("0002", "0001", registration)
    elif change == "rule":
        statement = "UPDATE marathon.event_bib_rules SET min_length=%s WHERE event_id=%s"
        values = (5, 1, w["event"])
    else:
        statement = (
            """UPDATE marathon.detected_bibs SET corrected_bib_number=%s,
            corrected_by_membership_id='"""
            + str(w["members"]["owner"])
            + """',corrected_at=now(),
            correction_reason='Synthetic correction' WHERE photo_id=%s"""
        )
        values = ("0002", "0001", w["photo"])
    sql(statement, (values[0], values[2]))
    assert not current(w)  # Revision gate hides stale associations immediately.
    drain(w)
    assert not current(w) and results(w) == before and evidence(w) == raw
    assert sql(
        "SELECT is_active,decision FROM marathon.photo_registration_matches WHERE photo_id=%s",
        (w["photo"],),
    ) == [(False, "candidate")]
    sql(statement, (values[1], values[2]))
    drain(w)
    assert len(current(w)) == 1 and results(w) == before and evidence(w) == raw
    audit = sql(
        "SELECT to_active FROM marathon.photo_match_validity_events "
        "WHERE match_id=%s ORDER BY occurred_at,id",
        (before[0][0],),
    )
    assert any(not r[0] for r in audit) and audit[-1] == (True,)
    assert sql(
        "SELECT to_decision FROM marathon.photo_match_reviews WHERE match_id=%s", (before[0][0],)
    ) == [("candidate",)]


def test_bib_reassignment_retains_old_association_and_creates_new_runner_candidate(rematch_case):
    w = rematch_case
    old = runner(w)
    assert process(w).state == "completed"
    drain(w)
    old_match = results(w)[0][0]
    raw = evidence(w)
    sql("UPDATE marathon.registrations SET bib_number='0002' WHERE id=%s", (old,))
    new = runner(w)
    drain(w)
    assert len(results(w)) == 2 and current(w)[0][1] == new
    assert sql(
        "SELECT is_active,decision FROM marathon.photo_registration_matches WHERE id=%s",
        (old_match,),
    ) == [(False, "candidate")]
    assert evidence(w) == raw and len(w["ocr_sdk"].calls) == 1


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_human_decisions_and_review_history_survive_revalidation(rematch_case, decision):
    w = rematch_case
    registration = runner(w)
    assert process(w).state == "completed"
    drain(w)
    match = results(w)[0][0]
    sql(
        """UPDATE marathon.photo_registration_matches SET decision=%s,
        reviewed_by_membership_id=%s,reviewed_at=now(),review_reason='Synthetic human decision'
        WHERE id=%s""",
        (decision, w["members"]["owner"], match),
    )
    reviews = sql(
        "SELECT * FROM marathon.photo_match_reviews WHERE match_id=%s ORDER BY id", (match,)
    )
    sql("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (registration,))
    drain(w)
    sql("UPDATE marathon.registrations SET status='active' WHERE id=%s", (registration,))
    drain(w)
    assert results(w)[0][2] == decision
    assert (
        sql("SELECT * FROM marathon.photo_match_reviews WHERE match_id=%s ORDER BY id", (match,))
        == reviews
    )
    if decision == "approved":
        assert not current(w)
        assert sql(
            "SELECT validity_reason FROM marathon.photo_registration_matches WHERE id=%s", (match,)
        ) == [("review_required",)]


def manual_statement(w, registration):
    return (
        """INSERT INTO marathon.photo_registration_matches
        (organization_id,event_id,photo_id,registration_id,source_kind,reviewed_by_membership_id,reviewed_at)
        VALUES (%s,%s,%s,%s,'manual',%s,now()) RETURNING id""",
        (w["org"], w["event"], w["photo"], registration, w["members"]["owner"]),
    )


def test_database_unique_key_rejects_cross_source_duplicates_and_contributions_share_identity(
    rematch_case,
):
    w = rematch_case
    registration = runner(w)
    statement, params = manual_statement(w, registration)
    match = sql(statement, params)[0][0]
    assert process(w).state == "completed" and results(w)[0][0] == match
    assert sql(
        "SELECT source_kind FROM marathon.photo_match_evidence "
        "WHERE match_id=%s ORDER BY source_kind",
        (match,),
    ) == [("bib",), ("manual",)]
    with pytest.raises(psycopg.errors.UniqueViolation):
        sql(statement, params)
    assert len(results(w)) == 1


def test_concurrent_manual_and_ocr_writers_cannot_create_two_logical_rows(rematch_case):
    w = rematch_case
    registration = runner(w)
    statement, params = manual_statement(w, registration)

    def manual():
        try:
            return sql(statement, params)[0][0]
        except psycopg.errors.UniqueViolation:
            return None

    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(manual)
        b = pool.submit(process, w)
        a.result(timeout=20)
        assert b.result(timeout=20).state == "completed"
    assert len(results(w)) == 1
    assert {
        r[0]
        for r in sql(
            "SELECT source_kind FROM marathon.photo_match_evidence WHERE match_id=%s",
            (results(w)[0][0],),
        )
    } >= {"bib"}


def test_publication_interruption_is_recovered_without_losing_roster_work(rematch_case):
    w = rematch_case
    assert process(w).state == "completed"
    runner(w)
    page = page_messages(w)[0]

    class BrokenQueue:
        def send(self, message):
            raise RuntimeError("synthetic transport interruption")

    assert not Publisher(w["db"], BrokenQueue()).publish(page)
    sql(
        "UPDATE marathon.job_publications SET next_attempt_at=clock_timestamp() WHERE id=%s",
        (page.job_id,),
    )
    recovered = Publisher(w["db"], w["queue"]).recover(organization=w["org"], event=w["event"])
    assert recovered.published == 1
    drain(w)
    assert len(current(w)) == 1


def test_page_transaction_rollback_and_duplicate_delivery_do_not_advance_cursor_twice(rematch_case):
    w = rematch_case
    assert process(w).state == "completed"
    runner(w)
    page = page_messages(w)[0]
    with pytest.raises(RuntimeError), w["db"].tenant(w["org"]) as session:
        session.execute(
            text("SELECT * FROM marathon.schedule_bib_rematch_page(:e,:p,100)"),
            {"e": w["event"], "p": page.job_id},
        ).all()
        raise RuntimeError("synthetic interruption before commit")
    assert sql(
        "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
    ) == [(0,)]
    assert w["sweeper"].process(page).state == "completed"
    count = sql(
        "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
    )
    assert w["sweeper"].process(page).state == "completed"
    assert (
        sql("SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],))
        == count
    )
    drain(w)
    assert len(current(w)) == 1


def test_stale_lease_cannot_restore_outdated_candidate_after_roster_edit(rematch_case):
    w = rematch_case
    registration = runner(w)
    assert process(w).state == "completed"
    drain(w)
    sql("UPDATE marathon.event_bib_rules SET min_length=5 WHERE event_id=%s", (w["event"],))
    page = page_messages(w)[0]
    assert w["sweeper"].process(page).state == "completed"
    identifier = sql(
        "SELECT job_id FROM marathon.bib_rematch_jobs "
        "WHERE organization_id=%s ORDER BY revision DESC LIMIT 1",
        (w["org"],),
    )[0][0]
    message = ProcessingMessage(organization_id=w["org"], event_id=w["event"], job_id=identifier)
    stale = w["ocr_worker"].claim(message)
    apply = w["ocr"].prepare(stale)
    expire(message)
    sql("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (registration,))
    assert w["ocr_worker"].complete(stale, apply).state == "retry"
    assert not current(w)
    assert process(w, message).state == "completed" and not current(w)


def test_concurrent_roster_editor_and_worker_observe_transaction_order(rematch_case):
    w = rematch_case
    registration = runner(w)
    assert process(w).state == "completed"
    drain(w)
    entered, release = Event(), Event()

    def edit():
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            conn.execute(
                "UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (registration,)
            )
            entered.set()
            assert release.wait(15)

    with ThreadPoolExecutor(2) as pool:
        edit_future = pool.submit(edit)
        assert entered.wait(10)
        # A new version prepared before the editor commits must still use live state.
        from test_bib_ocr import rematch

        message = rematch(w, 9)
        work = pool.submit(process, w, message)
        release.set()
        edit_future.result(timeout=20)
        assert work.result(timeout=20).state == "completed"
    assert not current(w)


def test_large_event_uses_bounded_pages_and_no_duplicate_photo_revision_jobs(rematch_case):
    w = rematch_case
    assert process(w).state == "completed"
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            """INSERT INTO marathon.photos(organization_id,event_id,upload_batch_id,source_filename,
            original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
            SELECT organization_id,event_id,upload_batch_id,'synthetic-large-rematch',
            'originals/'||organization_id||'/'||event_id||'/'||gen_random_uuid()::text||'.bin',
            decode(md5(i::text)||md5(i::text),'hex'),1,'image/jpeg',1,1
            FROM marathon.photos CROSS JOIN generate_series(1,206) i WHERE id=%s""",
            (w["photo"],),
        )
        conn.execute(
            """INSERT INTO marathon.photo_processing_jobs(organization_id,event_id,photo_id,
            job_kind,status,started_at,finished_at) SELECT organization_id,event_id,id,'bib_ocr',
            'completed',now(),now() FROM marathon.photos WHERE organization_id=%s
            AND source_filename='synthetic-large-rematch'""",
            (w["org"],),
        )
    runner(w)
    pages = 0
    while page_messages(w):
        message = page_messages(w)[0]
        before = sql(
            "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
        )[0][0]
        assert w["sweeper"].process(message).state == "completed"
        after = sql(
            "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
        )[0][0]
        assert 0 <= after - before <= 100
        assert w["sweeper"].process(message).state == "completed"
        pages += 1
        assert pages <= 4
    assert pages == 3
    assert sql(
        "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
    ) == [(207,)]


@pytest.mark.parametrize(
    "table",
    [
        "photo_match_evidence",
        "photo_match_validity_events",
        "photo_bib_snapshots",
        "photo_bib_evaluations",
        "bib_rematch_state",
        "bib_rematch_pages",
        "bib_rematch_jobs",
    ],
)
def test_new_tables_force_missing_context_and_tenant_isolation(rematch_case, table):
    w = rematch_case
    runner(w)
    assert process(w).state == "completed"
    with w["db"].tenant(w["foreign"]) as session:
        assert session.scalar(text(f"SELECT count(*) FROM marathon.{table}")) == 0
    with w["db"].worker.connect() as conn:
        assert conn.scalar(text(f"SELECT count(*) FROM marathon.{table}")) == 0


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE marathon.photo_registration_matches SET is_active=true",
        "UPDATE marathon.photo_match_evidence SET is_active=true",
        "DELETE FROM marathon.photo_match_validity_events",
        "UPDATE marathon.photo_bib_snapshots SET original_sha256=decode(repeat('aa',32),'hex')",
        "UPDATE marathon.bib_rematch_state SET revision=0",
    ],
)
def test_worker_cannot_forge_validity_or_erase_history(rematch_case, statement):
    w = rematch_case
    with pytest.raises(DBAPIError), w["db"].tenant(w["org"]) as session:
        session.execute(text(statement))


@pytest.mark.parametrize(
    "drift,repair",
    [
        (
            "ALTER TABLE marathon.photo_match_evidence NO FORCE ROW LEVEL SECURITY",
            "ALTER TABLE marathon.photo_match_evidence FORCE ROW LEVEL SECURITY",
        ),
        (
            "GRANT UPDATE(is_active) ON marathon.photo_registration_matches "
            "TO marathon_worker_role",
            "REVOKE UPDATE(is_active) ON marathon.photo_registration_matches "
            "FROM marathon_worker_role",
        ),
        (
            "GRANT EXECUTE ON FUNCTION "
            "marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric) TO PUBLIC",
            "REVOKE EXECUTE ON FUNCTION "
            "marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric) "
            "FROM PUBLIC",
        ),
    ],
)
def test_startup_rejects_current_head_security_drift(rematch_case, drift, repair):
    w = rematch_case
    sql(drift)
    try:
        # Since 0016 the worker privacy check also rejects match-table UPDATE grants,
        # so that drift may fail closed on the earlier check.
        with pytest.raises(RuntimeError, match="Bib matching security|Worker privacy migration"):
            verify_matching(w["db"])
    finally:
        sql(repair)
    verify_matching(w["db"])


def synthetic_face_evidence(w, registration):
    # No face image/provider reference or enabled biometric feature: stored evidence only.
    consent, enrollment, face = uuid4(), uuid4(), uuid4()
    sql(
        """INSERT INTO marathon.participant_consent_events(id,organization_id,event_id,
        registration_id,consent_kind,action,policy_version)
        VALUES (%s,%s,%s,%s,'face_enrollment','granted','synthetic-v1')""",
        (consent, w["org"], w["event"], registration),
    )
    sql(
        """INSERT INTO marathon.face_enrollments(id,organization_id,event_id,registration_id,
        consent_event_id,binding_method) VALUES (%s,%s,%s,%s,%s,'staff_verified')""",
        (enrollment, w["org"], w["event"], registration, consent),
    )
    sql(
        "INSERT INTO marathon.detected_faces(id,organization_id,event_id,photo_id) "
        "VALUES (%s,%s,%s,%s)",
        (face, w["org"], w["event"], w["photo"]),
    )
    return face, enrollment


def contribute_face(w, registration, face, enrollment):
    with w["db"].tenant(w["org"]) as session:
        return session.scalar(
            text("""SELECT marathon.contribute_photo_match(:event,:photo,
            :registration,'face',NULL,:face,:enrollment,90)"""),
            {
                "event": w["event"],
                "photo": w["photo"],
                "registration": registration,
                "face": face,
                "enrollment": enrollment,
            },
        )


@pytest.mark.parametrize("concurrent", [False, True])
def test_face_and_bib_contributions_preserve_both_sources_in_one_candidate(
    rematch_case, concurrent
):
    w = rematch_case
    registration = runner(w)
    face, enrollment = synthetic_face_evidence(w, registration)
    if concurrent:
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(contribute_face, w, registration, face, enrollment)
            b = pool.submit(process, w)
            match = a.result(timeout=20)
            assert b.result(timeout=20).state == "completed"
    else:
        assert process(w).state == "completed"
        match = contribute_face(w, registration, face, enrollment)
    assert len(results(w)) == 1 and results(w)[0][0] == match and results(w)[0][2] == "candidate"
    sources = sql(
        "SELECT source_kind,is_active FROM marathon.photo_match_evidence "
        "WHERE match_id=%s ORDER BY source_kind",
        (match,),
    )
    assert sources == [("bib", True), ("face", False)]
    assert contribute_face(w, registration, face, enrollment) == match
    assert sql(
        "SELECT count(*) FROM marathon.photo_match_evidence WHERE match_id=%s", (match,)
    ) == [(2,)]
    assert sql(
        "SELECT count(*) FROM marathon.photo_processing_jobs "
        "WHERE organization_id=%s AND job_kind='face_index'",
        (w["org"],),
    ) == [(0,)]


def test_crash_after_page_commit_before_child_publication_recovers_durable_jobs(
    rematch_case, monkeypatch
):
    w = rematch_case
    assert process(w).state == "completed"
    runner(w)
    page = page_messages(w)[0]
    real = Publisher.publish

    def interrupted(*args, **kwargs):
        raise SystemExit("synthetic interruption after commit")

    monkeypatch.setattr(Publisher, "publish", interrupted)
    with pytest.raises(SystemExit):
        w["sweeper"].process(page)
    monkeypatch.setattr(Publisher, "publish", real)
    assert sql("SELECT status FROM marathon.bib_rematch_pages WHERE id=%s", (page.job_id,)) == [
        ("completed",)
    ]
    assert sql(
        "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
    ) == [(1,)]
    assert w["sweeper"].process(page).state == "completed"
    recovered = Publisher(w["db"], w["queue"]).recover(organization=w["org"], event=w["event"])
    assert recovered.published >= 1
    drain(w)
    assert len(current(w)) == 1 and len(results(w)) == 1


def test_correction_does_not_transfer_a_human_approval_to_another_runner(rematch_case):
    w = rematch_case
    old = runner(w)
    new = runner(w, "0002")
    assert process(w).state == "completed"
    drain(w)
    match = results(w)[0][0]
    sql("UPDATE marathon.photo_registration_matches SET decision='approved' WHERE id=%s", (match,))
    sql(
        """UPDATE marathon.detected_bibs SET corrected_bib_number='0002',
        corrected_by_membership_id=%s,corrected_at=now(),correction_reason='Synthetic correction'
        WHERE photo_id=%s""",
        (w["members"]["owner"], w["photo"]),
    )
    assert not current(w)
    drain(w)
    assert sql(
        "SELECT is_active,decision FROM marathon.photo_registration_matches WHERE id=%s", (match,)
    ) == [(False, "approved")]
    assert len(current(w)) == 1 and current(w)[0][1:] == (new, "candidate")
    assert sql(
        "SELECT registration_id FROM marathon.photo_registration_matches WHERE id=%s", (match,)
    ) == [(old,)]


def test_current_download_guard_denies_stale_approval_before_and_after_sweep(rematch_case):
    w = rematch_case
    registration = runner(w)
    assert process(w).state == "completed"
    drain(w)
    match = results(w)[0][0]
    sql("UPDATE marathon.photo_registration_matches SET decision='approved' WHERE id=%s", (match,))
    sql("UPDATE marathon.events SET gallery_mode='free' WHERE id=%s", (w["event"],))
    sql(
        "UPDATE marathon.photos SET publication_status='published',published_at=now() WHERE id=%s",
        (w["photo"],),
    )
    entitlement = sql(
        """INSERT INTO marathon.download_entitlements(organization_id,event_id,
        registration_id,access_kind,photo_id,grant_reason) VALUES (%s,%s,%s,'photo',%s,'free_event')
        RETURNING id""",
        (w["org"], w["event"], registration, w["photo"]),
    )[0][0]

    def download():
        with w["client"].app.state.context.db.tenant(w["org"]) as session:
            session.execute(
                text("""INSERT INTO marathon.download_events(organization_id,event_id,
                registration_id,photo_id,entitlement_id,signed_url_expires_at)
                VALUES (:org,:event,:reg,:photo,:entitlement,
                  clock_timestamp()+interval '1 minute')"""),
                {
                    "org": w["org"],
                    "event": w["event"],
                    "reg": registration,
                    "photo": w["photo"],
                    "entitlement": entitlement,
                },
            )

    download()
    sql("UPDATE marathon.event_bib_rules SET min_length=5 WHERE event_id=%s", (w["event"],))
    with pytest.raises(DBAPIError):
        download()
    drain(w)
    with pytest.raises(DBAPIError):
        download()
    assert results(w)[0][2] == "approved" and not current(w)


@pytest.mark.parametrize("field", ["organization_id", "event_id", "job_id"])
def test_forged_control_message_cannot_schedule_or_consume_real_page(rematch_case, field):
    w = rematch_case
    assert process(w).state == "completed"
    runner(w)
    page = page_messages(w)[0]
    forged = page.model_copy(update={field: uuid4()})
    assert w["sweeper"].process(forged).state == "retry"
    assert page_messages(w) == [page]
    assert sql(
        "SELECT count(*) FROM marathon.bib_rematch_jobs WHERE organization_id=%s", (w["org"],)
    ) == [(0,)]


def test_manual_only_legacy_rematch_reserves_original_ocr_version_one(rematch_case):
    w = rematch_case
    registration = runner(w)
    statement, params = manual_statement(w, registration)
    match = sql(statement, params)[0][0]
    # Model a legacy photo with manual evidence and no original-stage OCR job.
    sql(
        "DELETE FROM marathon.photo_processing_jobs WHERE organization_id=%s "
        "AND photo_id=%s AND job_kind='bib_ocr'",
        (w["org"], w["photo"]),
    )
    sql("UPDATE marathon.event_bib_rules SET max_length=5 WHERE event_id=%s", (w["event"],))
    drain(w)
    assert not w["ocr_sdk"].calls and not evidence(w)
    assert sql(
        "SELECT count(*) FROM marathon.photo_bib_snapshots WHERE photo_id=%s", (w["photo"],)
    ) == [(0,)]
    assert sql(
        "SELECT processing_version FROM marathon.photo_processing_jobs "
        "WHERE photo_id=%s AND job_kind='bib_ocr'",
        (w["photo"],),
    ) == [(2,)]
    from marathon_api.worker.runtime import enqueue_job

    with w["db"].tenant(w["org"]) as session:
        original = enqueue_job(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            job_kind="bib_ocr",
            processing_version=1,
        )
    assert process(w, original).state == "completed"
    assert len(w["ocr_sdk"].calls) == 1 and evidence(w)
    assert len(results(w)) == 1 and results(w)[0][0] == match
    assert sql(
        "SELECT count(*) FROM marathon.photo_bib_snapshots WHERE photo_id=%s", (w["photo"],)
    ) == [(1,)]
