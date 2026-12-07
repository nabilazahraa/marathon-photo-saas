"""P3-011 through restricted LOGINs, real RLS, preserved OCR and synthetic providers."""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import detection, evidence, process, results, runner, sql
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_rematching import current, drain
from test_bib_rematching import rematch_case as _rematch_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.auth import resolve_staff
from marathon_api.routers import matches


@pytest.fixture
def match_review_case(request):
    w = request.getfixturevalue("_rematch_case")
    w["runner"] = runner(w)
    w["target"] = runner(w, "0002")
    assert process(w).state == "completed"
    w["match"], _, _, w["bib"], _ = results(w)[0]
    return w


def review(w, action="approve", decision="candidate", actor="owner", reason="Human inspection"):
    listing = call(w, "GET", "matches", actor="owner")
    token = next(
        (r["reviewToken"] for r in listing.json().get("items", []) if r["id"] == str(w["match"])),
        "0" * 64,
    )
    return call(
        w,
        "POST",
        f"matches/{w['match']}/{action}",
        actor=actor,
        body={"expectedDecision": decision, "reason": reason, "reviewToken": token},
    )


def correction(w, **overrides):
    token = (
        call(w, "GET", f"detected-bibs/{w['bib']}", actor="owner")
        .json()
        .get("correctionToken", "0" * 64)
    )
    return call(
        w,
        "POST",
        f"detected-bibs/{w['bib']}/correction",
        actor="owner",
        body={
            "registrationId": str(w["target"]),
            "correctedBibNumber": "0002",
            "expectedCorrectedBibNumber": None,
            "reason": "Corrected by visual inspection",
            "correctionToken": token,
            **overrides,
        },
    )


def snapshot(w):
    return [
        sql(f"SELECT * FROM marathon.{table} WHERE organization_id=%s ORDER BY id", (w["org"],))
        for table in (
            "photo_registration_matches",
            "photo_match_reviews",
            "audit_events",
            "detected_bibs",
            "photo_match_evidence",
            "photo_match_validity_events",
        )
    ]


def test_match_review_decisions_history_idempotency_and_publication(match_review_case):
    w = match_review_case
    original = evidence(w)
    approved = review(w)
    assert approved.status_code == 200 and approved.json()["decision"] == "approved"
    assert not approved.json()["currentEligibility"]  # Photo is hidden.
    before = snapshot(w)
    assert review(w).status_code == 200 and snapshot(w) == before
    assert review(w, "reject", "candidate").status_code == 409 and snapshot(w) == before
    assert review(w, "reject", "approved").status_code == 200
    assert review(w, "approve", "rejected").status_code == 409
    assert review(w, "reset", "rejected").status_code == 200
    assert review(w).status_code == 200
    history = call(w, "GET", f"matches/{w['match']}/history", actor="owner")
    assert history.status_code == 200
    assert sorted(r["toDecision"] for r in history.json()["items"]) == sorted(
        ["candidate", "approved", "rejected", "candidate", "approved"]
    )
    actions = sql("SELECT action FROM marathon.audit_events WHERE resource_id=%s", (w["match"],))
    assert sorted(x[0] for x in actions) == sorted(
        ["match.approved", "match.rejected", "match.reset", "match.approved"]
    )
    assert evidence(w) == original


def test_match_review_manual_and_bounded_pagination(match_review_case):
    w = match_review_case
    created = call(
        w,
        "POST",
        "matches/manual",
        actor="admin",
        body={
            "photoId": str(w["photo"]),
            "registrationId": str(w["target"]),
            "reason": "Missed bib",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["sourceKind"] == "manual" and created.json()["decision"] == "candidate"
    for registration in (w["target"], w["runner"]):
        before = snapshot(w)
        duplicate = call(
            w,
            "POST",
            "matches/manual",
            actor="owner",
            body={
                "photoId": str(w["photo"]),
                "registrationId": str(registration),
                "reason": "Duplicate",
            },
        )
        assert duplicate.status_code == 409 and snapshot(w) == before
    page = call(w, "GET", "matches?limit=1", actor="owner").json()
    assert len(page["items"]) == 1 and page["nextCursor"]
    following = call(w, "GET", f"matches?limit=1&cursor={page['nextCursor']}", actor="owner").json()
    assert len(following["items"]) == 1 and following["nextCursor"] is None
    assert page["items"][0]["id"] != following["items"][0]["id"]
    assert call(w, "GET", "matches?limit=101", actor="owner").status_code == 422
    assert call(w, "GET", f"matches?photoId={uuid4()}", actor="owner").json()["items"] == []
    assert call(w, "GET", f"matches?registrationId={uuid4()}", actor="owner").json()["items"] == []
    target = str(w["target"])
    by_runner = call(w, "GET", f"matches?registrationId={target}", actor="owner").json()["items"]
    assert by_runner and {item["registrationId"] for item in by_runner} == {target}
    assert call(w, "GET", "matches?registrationId=not-a-uuid", actor="owner").status_code == 422
    w["match"] = created.json()["id"]
    assert review(w).status_code == 200
    assert review(w, "reset", "approved").status_code == 200  # Manual reviewer stays mandatory.


def test_match_review_correction_preserves_identity_evidence_and_human_history(match_review_case):
    w = match_review_case
    original = evidence(w)
    assert review(w).status_code == 200
    before = snapshot(w)
    assert correction(w).status_code == 409 and snapshot(w) == before
    assert review(w, "reset", "approved").status_code == 200
    corrected = correction(w)
    assert corrected.status_code == 200, corrected.text
    body = corrected.json()
    assert body["match"] is None and body["rematchPending"]
    assert evidence(w) == original
    assert not current(w)  # Old validity is outdated immediately, before the worker.
    correction_row = sql(
        "SELECT corrected_bib_number,corrected_by_membership_id,corrected_at,correction_reason "
        "FROM marathon.detected_bibs WHERE id=%s",
        (w["bib"],),
    )[0]
    assert (
        correction_row[0:2] == ("0002", w["members"]["owner"])
        and correction_row[2]
        and correction_row[3]
    )
    before = snapshot(w)
    assert correction(w).status_code == 409 and snapshot(w) == before
    drain(w)
    assert sql(
        "SELECT registration_id,decision,is_active FROM marathon.photo_registration_matches "
        "WHERE id=%s",
        (w["match"],),
    ) == [(w["runner"], "candidate", False)]
    assert all(row[2] != "approved" for row in current(w))
    assert review(w).status_code == 409  # Original runner cannot be reapproved.
    w["match"] = next(row[0] for row in current(w) if row[1] == w["target"])
    assert review(w).status_code == 200


@pytest.mark.parametrize(
    "value", ["2", " 0002", "0002 ", "A002", "0000002", "", 2, "\u0660\u0660\u0660\u0662"]
)
def test_match_review_invalid_bib_correction_rolls_back(match_review_case, value):
    w = match_review_case
    before = snapshot(w)
    assert correction(w, correctedBibNumber=value).status_code == 422
    assert snapshot(w) == before


@pytest.mark.parametrize("actor", ["photo", "second", "viewer", "billing", "foreign"])
def test_match_review_role_denial_has_no_effect(match_review_case, actor):
    w = match_review_case
    before = snapshot(w)
    assert call(w, "GET", "matches", actor=actor).status_code in {403, 404}
    assert review(w, actor=actor).status_code in {403, 404}
    assert call(
        w,
        "POST",
        "matches/manual",
        actor=actor,
        body={"photoId": str(w["photo"]), "registrationId": str(w["target"]), "reason": "Denied"},
    ).status_code in {403, 404}
    assert call(
        w,
        "POST",
        f"detected-bibs/{w['bib']}/correction",
        actor=actor,
        body={
            "registrationId": str(w["target"]),
            "correctedBibNumber": "0002",
            "expectedCorrectedBibNumber": None,
            "reason": "Denied",
            "correctionToken": "0" * 64,
        },
    ).status_code in {403, 404}
    assert snapshot(w) == before


@pytest.mark.parametrize("scope", ["other", "foreign_event"])
def test_match_review_cross_event_and_tenant_ids(match_review_case, scope):
    w = match_review_case
    before = snapshot(w)
    assert (
        call(
            w,
            "POST",
            f"matches/{w['match']}/approve",
            actor="owner",
            event=w[scope],
            body={
                "expectedDecision": "candidate",
                "reason": "Forged scope",
                "reviewToken": "0" * 64,
            },
        ).status_code
        == 404
    )
    target = runner(
        w, "0042", event=w[scope], org=w["foreign"] if scope == "foreign_event" else w["org"]
    )
    before = snapshot(w)
    assert correction(w, registrationId=str(target), correctedBibNumber="0042").status_code == 404
    assert snapshot(w) == before


@pytest.mark.parametrize("kind", ["user", "membership", "organization", "registration"])
def test_match_review_revoked_or_inactive_state(match_review_case, kind):
    w = match_review_case
    table, identifier, state = {
        "user": ("app_users", w["users"]["owner"], "disabled"),
        "membership": ("organization_memberships", w["members"]["owner"], "revoked"),
        "organization": ("organizations", w["org"], "suspended"),
        "registration": ("registrations", w["runner"], "withdrawn"),
    }[kind]
    sql(f"UPDATE marathon.{table} SET status=%s WHERE id=%s", (state, identifier))
    before = snapshot(w)
    assert review(w).status_code in {401, 403, 404}
    assert snapshot(w) == before


def test_match_review_stale_and_invalidated_approval_requires_reset(match_review_case):
    w = match_review_case
    assert review(w).status_code == 200
    sql("UPDATE marathon.registrations SET bib_number='0010' WHERE id=%s", (w["runner"],))
    stale = call(w, "GET", "matches", actor="owner").json()["items"][0]
    assert stale["decision"] == "approved" and stale["outdated"] and not stale["currentEligibility"]
    drain(w)
    sql("UPDATE marathon.registrations SET bib_number='0001' WHERE id=%s", (w["runner"],))
    drain(w)
    pending = call(w, "GET", "matches", actor="owner").json()["items"][0]
    assert not pending["isActive"] and pending["revalidationRequired"]
    assert review(w).status_code == 200  # Retry is a no-op, still inactive.
    assert not current(w)
    assert review(w, "reset", "approved").status_code == 200
    assert review(w).status_code == 200
    sql(
        "UPDATE marathon.photos SET publication_status='published',published_at=now() WHERE id=%s",
        (w["photo"],),
    )
    assert call(w, "GET", "matches", actor="owner").json()["items"][0]["currentEligibility"]


def test_match_review_concurrent_decisions_only_one_wins(match_review_case):
    w = match_review_case
    with ThreadPoolExecutor(max_workers=2) as pool:
        approve = pool.submit(review, w)
        reject = pool.submit(review, w, "reject")
        assert sorted([approve.result().status_code, reject.result().status_code]) == [200, 409]
    assert sql(
        "SELECT count(*) FROM marathon.photo_match_reviews WHERE match_id=%s", (w["match"],)
    ) == [(2,)]


def test_match_review_concurrent_approval_correction_serializes(match_review_case):
    w = match_review_case
    with ThreadPoolExecutor(max_workers=2) as pool:
        approved = pool.submit(review, w)
        corrected = pool.submit(correction, w)
        codes = (approved.result().status_code, corrected.result().status_code)
    assert codes in {(200, 409), (409, 200)}
    assert evidence(w)[0][1] == "0001"


@pytest.mark.parametrize(
    "operation,revocation",
    [
        ("review", "membership"),
        ("review", "user"),
        ("correction", "membership"),
        ("manual", "membership"),
    ],
)
def test_match_review_authority_held_until_commit(
    match_review_case, monkeypatch, operation, revocation
):
    w = match_review_case
    reached, release, revoke_started = Event(), Event(), Event()
    original = matches._audit
    revoker_pid = []

    def pause(*args, **kwargs):
        original(*args, **kwargs)
        reached.set()
        assert release.wait(5)

    def revoke():
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            revoker_pid.append(conn.execute("SELECT pg_backend_pid()").fetchone()[0])
            revoke_started.set()
            if revocation == "membership":
                conn.execute(
                    "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
                    (w["members"]["owner"],),
                )
            else:
                conn.execute(
                    "UPDATE marathon.app_users SET status='disabled' WHERE id=%s",
                    (w["users"]["owner"],),
                )

    def mutate():
        if operation == "correction":
            return correction(w)
        if operation == "manual":
            return call(
                w,
                "POST",
                "matches/manual",
                actor="owner",
                body={
                    "photoId": str(w["photo"]),
                    "registrationId": str(w["target"]),
                    "reason": "Visual review",
                },
            )
        return review(w)

    monkeypatch.setattr(matches, "_audit", pause)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reviewed = pool.submit(mutate)
        assert reached.wait(5)
        revoked = pool.submit(revoke)
        try:
            assert revoke_started.wait(5)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if sql(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s", (revoker_pid[0],)
                ) == [("Lock",)]:
                    break
                time.sleep(0.01)
            else:
                pytest.fail("Revocation did not wait for the mutation authorization lock")
            assert not revoked.done()
        finally:
            release.set()
        assert reviewed.result().status_code == (201 if operation == "manual" else 200)
        revoked.result()
    assert review(w, "reject", "approved").status_code in {401, 403, 404}


def test_match_review_rollback_and_rls_and_column_privileges(match_review_case, monkeypatch):
    w = match_review_case
    before = snapshot(w)

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic audit failure")

    monkeypatch.setattr(matches, "_audit", fail)
    assert review(w).status_code == 500
    assert snapshot(w) == before
    db = w["client"].app.state.context.db
    with db.app.connect() as connection, connection.begin():
        connection.execute(text("SELECT set_config('marathon.organization_id','',true)"))
        assert (
            connection.scalar(text("SELECT count(*) FROM marathon.photo_registration_matches")) == 0
        )
        assert not connection.scalar(
            text(
                "SELECT has_column_privilege(current_user, "
                "'marathon.photo_registration_matches','is_active','UPDATE')"
            )
        )
        assert not connection.scalar(
            text(
                "SELECT has_function_privilege(current_user, "
                "'marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric)','EXECUTE')"
            )
        )
    with pytest.raises(DBAPIError), db.tenant(w["org"]) as session:
        session.execute(
            text(
                "UPDATE marathon.photo_registration_matches SET registration_id=:id WHERE id=:match"
            ),
            {"id": w["target"], "match": w["match"]},
        )
    with pytest.raises(DBAPIError), db.tenant(w["org"]) as session:
        session.execute(
            text("UPDATE marathon.detected_bibs SET raw_ocr_text='0002' WHERE id=:id"),
            {"id": w["bib"]},
        )


def test_match_review_rechecks_revocation_after_discovery(match_review_case, monkeypatch):
    w = match_review_case
    context = w["client"].app.state.context
    actor = resolve_staff(context.db, str(w["users"]["owner"]))
    original = matches.event_scope

    def revoke(*args):
        result = original(*args)
        sql(
            "UPDATE marathon.organization_memberships SET status='revoked' WHERE id=%s",
            (w["members"]["owner"],),
        )
        return result

    monkeypatch.setattr(matches, "event_scope", revoke)
    before = snapshot(w)
    with pytest.raises(HTTPException) as caught:
        matches._review(
            w["event"],
            w["match"],
            matches.MatchReviewRequest(
                expectedDecision="candidate", reason="Check", reviewToken="0" * 64
            ),
            actor,
            context,
            "approved",
        )
    assert caught.value.status_code == 403 and snapshot(w) == before


def test_match_review_stale_tokens_detect_intervening_reset(match_review_case):
    w = match_review_case
    token = call(w, "GET", "matches", actor="owner").json()["items"][0]["reviewToken"]
    assert review(w, "reject").status_code == 200
    assert review(w, "reset", "rejected").status_code == 200
    before = snapshot(w)
    response = call(
        w,
        "POST",
        f"matches/{w['match']}/approve",
        actor="owner",
        body={"expectedDecision": "candidate", "reviewToken": token, "reason": "Stale review"},
    )
    assert response.status_code == 409 and snapshot(w) == before
    assert review(w).status_code == 200


def test_match_review_history_paging_and_private_data_redaction(match_review_case, caplog):
    w = match_review_case
    assert review(w).status_code == 200
    page = call(w, "GET", f"matches/{w['match']}/history?limit=1", actor="owner").json()
    assert len(page["items"]) == 1 and page["nextCursor"]
    following = call(
        w, "GET", f"matches/{w['match']}/history?limit=1&cursor={page['nextCursor']}", actor="owner"
    ).json()
    assert len(following["items"]) == 1 and following["nextCursor"] is None
    assert page["items"][0]["id"] != following["items"][0]["id"]
    response = call(w, "GET", "matches", actor="owner")
    for private in (
        w["key"],
        "@example.invalid",
        "organizationId",
        "evaluatedRevision",
        "eventRevision",
    ):
        assert private not in response.text
    assert w["key"] not in caplog.text and "Human inspection" not in caplog.text
    detection = call(w, "GET", f"detected-bibs/{w['bib']}", actor="owner").json()
    assert detection["rawOcrText"] == "0001" and detection["correctionToken"]
    assert "correctedByMembershipId" not in detection


@pytest.mark.parametrize("missing", ["photo", "registration"])
def test_match_review_manual_forged_identifiers_no_effect(match_review_case, missing):
    w = match_review_case
    before = snapshot(w)
    response = call(
        w,
        "POST",
        "matches/manual",
        actor="owner",
        body={
            "photoId": str(uuid4() if missing == "photo" else w["photo"]),
            "registrationId": str(uuid4() if missing == "registration" else w["target"]),
            "reason": "Forged identifier",
        },
    )
    assert response.status_code == 404 and snapshot(w) == before


def test_match_review_correction_existing_logical_target_preserves_source_and_review(
    match_review_case,
):
    w = match_review_case
    created = call(
        w,
        "POST",
        "matches/manual",
        actor="owner",
        body={
            "photoId": str(w["photo"]),
            "registrationId": str(w["target"]),
            "reason": "Already matched",
        },
    )
    assert created.status_code == 201
    original = evidence(w)
    corrected = correction(w)
    assert corrected.status_code == 200
    assert corrected.json()["match"]["id"] == created.json()["id"]
    assert corrected.json()["match"]["sourceKind"] == "manual"
    assert corrected.json()["match"]["outdated"]
    drain(w)
    assert evidence(w) == original
    assert sql(
        "SELECT source_kind,decision FROM marathon.photo_registration_matches WHERE id=%s",
        (created.json()["id"],),
    ) == [("manual", "candidate")]
    assert sql(
        "SELECT source_kind FROM marathon.photo_match_evidence "
        "WHERE match_id=%s ORDER BY source_kind",
        (created.json()["id"],),
    ) == [("bib",), ("manual",)]


def test_match_review_correction_concurrent_rematching_keeps_evidence(match_review_case):
    w = match_review_case
    before = evidence(w)
    sql("UPDATE marathon.registrations SET bib_number='0003' WHERE id=%s", (w["runner"],))
    with ThreadPoolExecutor(max_workers=2) as pool:
        corrected = pool.submit(correction, w)
        rematched = pool.submit(drain, w)
        assert corrected.result().status_code == 200
        rematched.result()
    drain(w)
    assert evidence(w) == before
    assert [(r[1], r[2]) for r in current(w)] == [(w["target"], "candidate")]


@pytest.mark.parametrize("reason", ["", "   ", "\n", "x" * 501])
def test_match_review_invalid_reasons_rejected_before_effects(match_review_case, reason):
    w = match_review_case
    before = snapshot(w)
    assert review(w, reason=reason).status_code == 422 and snapshot(w) == before


def test_match_review_concurrent_manual_duplicates_preserve_one_candidate(match_review_case):
    w = match_review_case

    def create():
        return call(
            w,
            "POST",
            "matches/manual",
            actor="owner",
            body={
                "photoId": str(w["photo"]),
                "registrationId": str(w["target"]),
                "reason": "Visual review",
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(create) for _ in range(2)]
        assert sorted(f.result().status_code for f in requests) == [201, 409]
    assert sql(
        "SELECT count(*) FROM marathon.photo_registration_matches "
        "WHERE photo_id=%s AND registration_id=%s",
        (w["photo"], w["target"]),
    ) == [(1,)]


def test_match_review_missing_assignment_never_grants_photographer_review(match_review_case):
    w = match_review_case
    sql(
        "UPDATE marathon.event_staff_assignments SET status='revoked' WHERE membership_id=%s",
        (w["members"]["photo"],),
    )
    before = snapshot(w)
    assert review(w, actor="photo").status_code == 403 and snapshot(w) == before


def _evaluation(w):
    return sql(
        "SELECT e.revision,s.revision FROM marathon.photo_bib_evaluations e "
        "JOIN marathon.bib_rematch_state s USING(organization_id,event_id) "
        "WHERE e.organization_id=%s AND e.event_id=%s AND e.photo_id=%s",
        (w["org"], w["event"], w["photo"]),
    )[0]


@pytest.mark.parametrize("action", ["reset", "approve_repeat", "approve_manual", "manual"])
def test_match_review_freshness_pending_roster_discovery_survives_human_action(
    match_review_case, action
):
    w = match_review_case
    original = evidence(w)
    if action in {"reset", "approve_repeat"}:
        assert review(w).status_code == 200
    else:
        third = runner(w, "0003")
        drain(w)
        if action == "approve_manual":
            created = call(
                w,
                "POST",
                "matches/manual",
                actor="owner",
                body={
                    "photoId": str(w["photo"]),
                    "registrationId": str(third),
                    "reason": "Visual review",
                },
            )
            assert created.status_code == 201
            w["match"] = created.json()["id"]
    sql("UPDATE marathon.registrations SET bib_number='0004' WHERE id=%s", (w["runner"],))
    sql("UPDATE marathon.registrations SET bib_number='0001' WHERE id=%s", (w["target"],))
    before = _evaluation(w)
    assert before[0] < before[1]
    if action == "reset":
        assert review(w, "reset", "approved").status_code == 200
        assert review(w, "reset", "approved").status_code == 200
    elif action == "approve_repeat":
        before_retry = snapshot(w)
        assert review(w).status_code == 200 and snapshot(w) == before_retry
    elif action == "approve_manual":
        before_denial = snapshot(w)
        assert review(w).status_code == 409 and snapshot(w) == before_denial
    else:
        before_denial = snapshot(w)
        assert (
            call(
                w,
                "POST",
                "matches/manual",
                actor="owner",
                body={
                    "photoId": str(w["photo"]),
                    "registrationId": str(third),
                    "reason": "Visual review",
                },
            ).status_code
            == 409
        )
        assert snapshot(w) == before_denial
    stamp_after_action = _evaluation(w)
    drain(w)
    discovered = {row[1] for row in current(w)}
    assert w["target"] in discovered, (
        "Human action stamped incomplete discovery as fresh",
        action,
        before,
        stamp_after_action,
    )
    assert stamp_after_action == before
    assert _evaluation(w)[0] == _evaluation(w)[1]
    assert evidence(w) == original
    if action == "approve_manual":
        assert review(w).status_code == 200
    elif action == "manual":
        assert (
            call(
                w,
                "POST",
                "matches/manual",
                actor="owner",
                body={
                    "photoId": str(w["photo"]),
                    "registrationId": str(third),
                    "reason": "Visual review",
                },
            ).status_code
            == 201
        )


@pytest.mark.parametrize("target_kind", ["new", "existing", "existing_then_review"])
def test_match_review_freshness_correction_preserves_other_pending_discovery(request, target_kind):
    w = request.getfixturevalue("_rematch_case")
    w["runner"] = runner(w)
    w["target"] = runner(w, "0002")
    w["ocr_sdk"].response["TextDetections"] = [detection(), detection("0099", 2)]
    assert process(w).state == "completed"
    w["match"], _, _, w["bib"], _ = results(w)[0]
    if target_kind != "new":
        created = call(
            w,
            "POST",
            "matches/manual",
            actor="owner",
            body={
                "photoId": str(w["photo"]),
                "registrationId": str(w["target"]),
                "reason": "Visual review",
            },
        )
        assert created.status_code == 201
    discovered_runner = runner(w, "0099")
    original = evidence(w)
    before = _evaluation(w)
    corrected = correction(w)
    assert corrected.status_code == 200
    assert corrected.json()["rematchPending"]
    before_retry = _evaluation(w)
    before_retry_domain = snapshot(w)
    assert correction(w).status_code == 409
    assert _evaluation(w) == before_retry and snapshot(w) == before_retry_domain
    if target_kind == "new":
        assert corrected.json()["match"] is None
    if target_kind == "existing_then_review":
        w["match"] = corrected.json()["match"]["id"]
        assert review(w).status_code == 409
    stamp_after_action = _evaluation(w)
    drain(w)
    assert discovered_runner in {row[1] for row in current(w)}, (
        "Correction path suppressed other OCR associations",
        target_kind,
        before,
        stamp_after_action,
    )
    assert stamp_after_action[0] == before[0]
    assert stamp_after_action[0] < stamp_after_action[1]
    assert w["target"] in {row[1] for row in current(w)}
    assert evidence(w) == original


@pytest.mark.parametrize("order", ["human_first", "worker_first"])
@pytest.mark.parametrize("action", ["reset", "approve_manual", "manual", "correction"])
def test_match_review_freshness_concurrent_worker_serialization(
    request, monkeypatch, order, action
):
    w = request.getfixturevalue("_rematch_case")
    w["runner"] = runner(w)
    w["target"] = runner(w, "0002")
    third = runner(w, "0003")
    w["ocr_sdk"].response["TextDetections"] = [detection(), detection("0099", 2)]
    assert process(w).state == "completed"
    w["match"], _, _, w["bib"], _ = results(w)[0]
    initial_id = w["match"]
    if action == "reset":
        assert review(w).status_code == 200
    elif action == "approve_manual":
        created = call(
            w,
            "POST",
            "matches/manual",
            actor="owner",
            body={
                "photoId": str(w["photo"]),
                "registrationId": str(third),
                "reason": "Visual review",
            },
        )
        assert created.status_code == 201
        w["match"] = created.json()["id"]
    original = evidence(w)
    sql("UPDATE marathon.registrations SET bib_number='0004' WHERE id=%s", (w["runner"],))
    sql("UPDATE marathon.registrations SET bib_number='0001' WHERE id=%s", (w["target"],))
    undiscovered = runner(w, "0099")
    reached, release = Event(), Event()

    def mutate():
        if action == "reset":
            return review(w, "reset", "approved")
        if action == "approve_manual":
            return review(w)
        if action == "correction":
            return correction(w, registrationId=str(third), correctedBibNumber="0003")
        return call(
            w,
            "POST",
            "matches/manual",
            actor="owner",
            body={
                "photoId": str(w["photo"]),
                "registrationId": str(third),
                "reason": "Visual review",
            },
        )

    if order == "human_first":
        original_current = matches._discovery_current

        def pause_current(*args):
            result = original_current(*args)
            reached.set()
            assert release.wait(5)
            return result

        monkeypatch.setattr(matches, "_discovery_current", pause_current)
        waiter_query = "%schedule_bib_rematch_page%"
    else:
        original_prepare = w["ocr"].prepare

        def pause_prepare(job):
            apply = original_prepare(job)

            def paused(session):
                apply(session)
                reached.set()
                assert release.wait(5)

            return paused

        monkeypatch.setattr(w["ocr"], "prepare", pause_prepare)
        waiter_query = "%pg_advisory_xact_lock%"

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(mutate) if order == "human_first" else pool.submit(drain, w)
        try:
            assert reached.wait(5)
            second = pool.submit(drain, w) if order == "human_first" else pool.submit(mutate)
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                waiting = sql(
                    "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock' "
                    "AND query LIKE %s",
                    (waiter_query,),
                )[0][0]
                if waiting:
                    break
                time.sleep(0.01)
            else:
                pytest.fail("Expected concurrent writer to wait for the matching advisory lock")
        finally:
            release.set()
        if order == "human_first":
            response = first.result()
            second.result()
        else:
            first.result()
            response = second.result()
    expected = 200
    if action in {"manual", "approve_manual"} and order == "human_first":
        expected = 409
    elif action == "manual":
        expected = 201
    assert response.status_code == expected
    drain(w)
    assert undiscovered in {row[1] for row in current(w)}
    assert _evaluation(w)[0] == _evaluation(w)[1]
    assert evidence(w) == original
    assert sql(
        "SELECT registration_id FROM marathon.photo_registration_matches WHERE id=%s", (initial_id,)
    ) == [(w["runner"],)]
