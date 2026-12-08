"""P4-003 step 2: consents, selfie enrollment and face search, on real PostgreSQL.

The API runs through the restricted app LOGIN; sessions come from the test-only
synthetic adapter (as in P5-001's tests), never from an HTTP route. The face provider is
an in-memory fake injected through app.state (refused outside test) and AWS transport is
refused. Images are synthetic: blank pictures with no real faces.
"""

import logging
import os
import threading
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid4

import boto3
import psycopg
import pytest
from botocore.stub import Stubber
from conftest import TestVerifier
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text as sql_text
from test_face_indexing_p4_003 import (  # noqa: F401
    FakeProvider,
    admin,
    face_case,
    index_all,
    offline,
    revoke,
)
from test_original_acceptance import acceptance_database  # noqa: F401
from test_original_acceptance import originals as _originals  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.face.settings import FaceSettings
from marathon_api.main import create_app
from marathon_api.participant import SyntheticChallengeAdapter
from marathon_api.routers import face as face_router
from marathon_api.worker.face_provider import (
    FaceMatch,
    FaceProviderError,
    RekognitionFaceProvider,
    SelfieRejected,
    collection_id,
)
from marathon_api.worker.face_retention import sweep_face_retention

THRESHOLD = Decimal("90.00")
POLICY = "face-2026-12-07"


def selfie(fmt="JPEG", size=(320, 320)):
    output = BytesIO()
    Image.new("RGB", size, (128, 128, 128)).save(output, fmt)
    return output.getvalue()


class FakeSelfieProvider(FakeProvider):
    """Shares collections with the indexing fake; search answers come from `answers`."""

    def __init__(self):
        super().__init__(faces_per_photo=2)
        self.selfie_faces = 1
        self.answers: list[tuple[str, Decimal]] = []
        self.during_search = None
        self.during_index = None
        self.fail_search = False
        self.enrolled: list[str] = []

    def index_selfie(self, collection, image, external_image_id):
        self.calls.append(("index_selfie", collection))
        assert isinstance(image, bytes) and external_image_id.startswith("enrollment-")
        if self.during_index:
            self.during_index()
        if self.selfie_faces != 1:
            raise SelfieRejected()
        face = str(uuid4())
        self.collections.setdefault(collection, set()).add(face)
        self.enrolled.append(face)
        return face

    def search_faces(self, collection, face_id, threshold):
        self.calls.append(("search", collection))
        assert face_id in self.collections.get(collection, set())
        if self.during_search:
            self.during_search()
        if self.fail_search:
            raise FaceProviderError()
        # Returns whatever it is told, even faces of other events, to test the server side.
        return tuple(FaceMatch(f, s) for f, s in self.answers)


class World:
    def __init__(self, client, db, cases, user, provider, registrations):
        self.client, self.db, self.cases, self.user = client, db, cases, user
        self.provider, self.registrations = provider, registrations
        self.context = client.app.state.context

    def session(self, case, registration=None):
        adapter = SyntheticChallengeAdapter(self.context.db, self.context.config)
        reg = registration or self.registrations[case]
        return adapter.consume(adapter.issue(case.organization, case.event, reg))

    def call(self, method, path, token, *, json=None, content=None, headers=None, origin=True):
        sent = dict(headers or {})
        if origin:
            sent["Origin"] = self.context.config.allowed_origin
        if token is not None:
            sent["Cookie"] = f"participant_session={token}"
        return self.client.request(
            method, f"/v1/participant/{path}", json=json, content=content, headers=sent
        )

    def consent(self, token, kind, action="granted", version=POLICY):
        return self.call(
            "POST",
            "consents",
            token,
            json={"consentKind": kind, "action": action, "policyVersion": version},
        )

    def enroll(self, token, data=None, content_type="image/jpeg"):
        return self.call(
            "POST",
            "face-enrollments",
            token,
            content=selfie() if data is None else data,
            headers={"Content-Type": content_type},
        )

    def search(self, token):
        return self.call("POST", "face-search/queries", token)

    def ready(self, case):
        """Consents granted and selfie enrolled for the case's registration."""
        token = self.session(case)
        assert self.consent(token, "face_enrollment").status_code == 201
        assert self.consent(token, "face_search").status_code == 201
        assert self.enroll(token).status_code == 201
        return token


MATCH_TABLES = (
    "photo_match_validity_events",
    "photo_match_reviews",
    "photo_match_evidence",
    "photo_registration_matches",
    "face_search_requests",
    "face_enrollments",
    "participant_consent_events",
    "participant_sessions",
    "participant_auth_challenges",
    "bib_rematch_state",
    "registrations",
)


@pytest.fixture
def world(request, settings):
    db, cases, user = request.getfixturevalue("face_case")
    provider = FakeSelfieProvider()
    index_all(db, cases, provider)
    registrations = {}
    for c in cases:
        admin(
            "UPDATE marathon.event_ai_configs SET face_search_enabled=true "
            "WHERE organization_id=%s AND event_id=%s",
            (c.organization, c.event),
        )
        admin(
            "UPDATE marathon.photos SET publication_status='published', published_at=now() "
            "WHERE id=%s",
            (c.photo,),
        )
        # Participant sessions work only while the event is published (P4-002).
        admin(
            "UPDATE marathon.events SET status='published', published_at=now() WHERE id=%s",
            (c.event,),
        )
        registrations[c] = uuid4()
        admin(
            """INSERT INTO marathon.registrations
            (id,organization_id,event_id,bib_number,email_normalized)
            VALUES (%s,%s,%s,'0042',%s)""",
            (registrations[c], c.organization, c.event, uuid4().hex + "@example.invalid"),
        )
    app = create_app(settings, verifier=TestVerifier())
    app.state.face_provider = provider
    configured = FaceSettings(match_threshold=THRESHOLD, provider="disabled")
    app.dependency_overrides[face_router.settings_dep] = lambda: configured
    with TestClient(app, base_url="https://testserver") as client:
        yield World(client, db, cases, user, provider, registrations)
    orgs = list({c.organization for c in cases})
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        for table in MATCH_TABLES:
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])", (orgs,)
            )


def face_refs(case):
    return [
        r[0]
        for r in admin(
            "SELECT provider_face_reference FROM marathon.detected_faces WHERE photo_id=%s",
            (case.photo,),
        )
    ]


def face_ids(case):
    return [
        r[0]
        for r in admin("SELECT id FROM marathon.detected_faces WHERE photo_id=%s", (case.photo,))
    ]


def enrollment(w, case):
    return admin(
        """SELECT status, provider_face_reference, provider_deleted_at, binding_method,
        source_image_deleted_at FROM marathon.face_enrollments WHERE registration_id=%s
        ORDER BY created_at DESC LIMIT 1""",
        (w.registrations[case],),
    )


def searches(w, case):
    return admin(
        """SELECT status, match_threshold, result_count, query_object_key
        FROM marathon.face_search_requests WHERE registration_id=%s ORDER BY requested_at""",
        (w.registrations[case],),
    )


def purchasable(w, case):
    return admin(
        "SELECT marathon.photo_purchasable(%s,%s,%s,%s)",
        (case.organization, case.event, w.registrations[case], case.photo),
        tenant=case.organization,
    )[0][0]


# --- Happy path -----------------------------------------------------------------------


def test_consented_enrolled_search_shows_strong_matches_at_once(world):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    row = enrollment(w, c)[0]
    assert row[0] == "active" and row[1] in w.provider.collections[c.collection]
    assert row[3] == "verified_selfie" and row[4] is not None  # selfie never kept
    strong, weak = face_refs(c)
    w.provider.answers = [(strong, Decimal("97.25")), (weak, Decimal("60.00"))]
    response = w.search(token)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed" and body["matchCount"] == 1
    assert body["photoIds"] == [str(c.photo)]
    assert purchasable(w, c)  # no staff review for strong face matches
    assert searches(w, c) == [("completed", THRESHOLD, 1, None)]
    evidence = admin(
        "SELECT source_kind, confidence FROM marathon.photo_match_evidence "
        "WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert evidence == [("face", Decimal("97.25"))]  # the weak match was dropped
    status = w.call("GET", f"face-search/requests/{body['searchId']}", token).json()
    assert status["status"] == "completed" and status["matchCount"] == 1
    text = response.text + str(status)
    assert strong not in text and "97.25" not in text and row[1] not in text


def test_consents_view_reports_latest_per_kind_and_availability(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    view = w.call("GET", "consents", token).json()
    assert view["currentPolicyVersion"] == POLICY and view["faceSearchAvailable"] is True
    assert {s["consentKind"]: s["action"] for s in view["consents"]} == {
        "face_enrollment": None,
        "face_search": None,
    }
    w.consent(token, "face_enrollment")
    w.consent(token, "face_enrollment", "withdrawn")
    view = w.call("GET", "consents", token).json()
    assert {s["consentKind"]: s["action"] for s in view["consents"]}["face_enrollment"] == (
        "withdrawn"
    )
    assert w.call("GET", "face-enrollments", token).json() == {"status": "none"}


# --- Unauthorized selfie and consent gates ---------------------------------------------


def test_unauthorized_selfie_is_denied_without_provider_call(world):
    w = world
    c = w.cases[0]
    calls_before = list(w.provider.calls)
    assert w.enroll(None).status_code == 401
    assert w.search(None).status_code == 401
    assert w.call("GET", "consents", "v1.bad.token.x.y").status_code == 401
    token = w.session(c)
    # Signed in, but no enrollment consent.
    refused = w.enroll(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "consent_required"
    # Enrollment consent only: search still needs its own consent and an enrollment.
    w.consent(token, "face_enrollment")
    refused = w.search(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "consent_required"
    w.consent(token, "face_search")
    refused = w.search(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "enrollment_required"
    # Missing Origin on a mutation.
    assert w.call("POST", "face-search/queries", token, origin=False).status_code == 403
    assert w.provider.calls == calls_before
    assert enrollment(w, c) == [] and searches(w, c) == []


def test_revoked_session_and_inactive_registration_are_refused(world):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    admin(
        "UPDATE marathon.participant_sessions SET revoked_at=now() WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert w.search(token).status_code == 401
    token = w.session(c)
    admin("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (w.registrations[c],))
    assert w.search(token).status_code == 401
    # The v0.2 trigger revoked the enrollment; its provider face is pending deletion.
    assert enrollment(w, c)[0][0] == "deletion_pending"


def test_grant_needs_the_current_policy_version(world):
    w = world
    token = w.session(w.cases[0])
    refused = w.consent(token, "face_search", version="face-old")
    assert refused.status_code == 409 and refused.json()["reason"] == "policy_version_mismatch"
    # Withdrawal is accepted whatever version the page shows.
    assert w.consent(token, "face_search", "withdrawn", version="face-old").status_code == 201


@pytest.mark.parametrize("closing", ["threshold", "search_disabled", "unattested", "archived"])
def test_face_search_unavailable_makes_no_provider_call(world, closing):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    if closing == "threshold":
        unset = FaceSettings(provider="disabled")
        w.client.app.dependency_overrides[face_router.settings_dep] = lambda: unset
    elif closing == "search_disabled":
        admin(
            "UPDATE marathon.event_ai_configs SET face_search_enabled=false WHERE event_id=%s",
            (c.event,),
        )
    elif closing == "unattested":
        revoke(c, w.user)
    else:
        admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    w.provider.calls.clear()
    refused = w.search(token)
    if closing == "archived":
        # Gallery close suspends participant sessions before face search is reached (P4-002).
        assert refused.status_code == 401
    else:
        assert refused.status_code == 503
        assert refused.json()["reason"] == "face_search_unavailable"
    assert w.provider.calls == [] and searches(w, c) == []


def test_injected_provider_is_refused_outside_test(world, monkeypatch):
    w = world
    token = w.ready(w.cases[0])
    monkeypatch.setattr(w.context.config, "environment", "production", raising=False)
    assert w.search(token).status_code == 503


# --- One face per registration ---------------------------------------------------------


def test_one_enrolled_face_per_registration(world):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    refused = w.enroll(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "already_enrolled"
    # Withdrawing and granting again does not allow a replacement: staff action only.
    w.consent(token, "face_enrollment", "withdrawn")
    w.consent(token, "face_enrollment")
    refused = w.enroll(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "already_enrolled"
    assert len(w.provider.enrolled) == 1


def test_selfie_without_exactly_one_face_fails_and_may_be_retried(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.consent(token, "face_enrollment")
    w.provider.selfie_faces = 2
    refused = w.enroll(token)
    assert refused.status_code == 422 and refused.json()["reason"] == "selfie_face_required"
    assert enrollment(w, c)[0][0] == "failed"
    w.provider.selfie_faces = 1
    assert w.enroll(token).status_code == 201
    assert enrollment(w, c)[0][0] == "active"


def test_invalid_or_oversized_selfie_never_reaches_the_provider(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.consent(token, "face_enrollment")
    w.provider.calls.clear()
    assert w.enroll(token, b"not an image").status_code == 422
    assert w.enroll(token, selfie(), content_type="image/gif").status_code == 422
    assert w.enroll(token, b"\xff" * (4 * 1024 * 1024 + 1)).status_code == 413
    assert w.enroll(token, selfie("PNG"), content_type="image/png").status_code == 201
    assert w.provider.calls == [("index_selfie", c.collection)]


def test_stale_pending_enrollment_counts_as_failed(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.consent(token, "face_enrollment")
    grant = admin(
        "SELECT id FROM marathon.participant_consent_events WHERE registration_id=%s",
        (w.registrations[c],),
    )[0][0]
    admin(
        """INSERT INTO marathon.face_enrollments
        (organization_id,event_id,registration_id,consent_event_id,binding_method,status,created_at)
        VALUES (%s,%s,%s,%s,'verified_selfie','pending',now()-interval '10 minutes')""",
        (c.organization, c.event, w.registrations[c], grant),
    )
    # The page is offered the form again rather than "being enrolled" forever.
    assert w.call("GET", "face-enrollments", token).json()["status"] == "none"
    assert w.enroll(token).status_code == 201
    statuses = admin(
        "SELECT status FROM marathon.face_enrollments WHERE registration_id=%s ORDER BY created_at",
        (w.registrations[c],),
    )
    assert statuses == [("failed",), ("active",)]


def test_recent_pending_enrollment_is_reported_as_pending(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.consent(token, "face_enrollment")
    grant = admin(
        "SELECT id FROM marathon.participant_consent_events WHERE registration_id=%s",
        (w.registrations[c],),
    )[0][0]
    admin(
        """INSERT INTO marathon.face_enrollments
        (organization_id,event_id,registration_id,consent_event_id,binding_method,status,created_at)
        VALUES (%s,%s,%s,%s,'verified_selfie','pending',now()-interval '30 seconds')""",
        (c.organization, c.event, w.registrations[c], grant),
    )
    assert w.call("GET", "face-enrollments", token).json()["status"] == "pending"
    assert w.enroll(token).status_code == 409  # still in flight: no second enrollment


# --- Tenant and event scope -------------------------------------------------------------


def test_search_uses_only_the_session_event_collection_and_faces(world):
    w = world
    c, other, foreign = w.cases
    token = w.ready(c)
    # A misbehaving provider answer naming faces of another event and another tenant.
    w.provider.answers = [
        (face_refs(other)[0], Decimal("99")),
        (face_refs(foreign)[0], Decimal("99")),
    ]
    w.provider.calls.clear()
    body = w.search(token).json()
    assert w.provider.calls == [("search", c.collection)]
    assert body["matchCount"] == 0 and body["photoIds"] == []
    assert admin("SELECT count(*) FROM marathon.photo_match_evidence")[0][0] == 0


def test_requests_of_another_registration_or_tenant_are_not_visible(world):
    w = world
    c, other, foreign = w.cases
    token = w.ready(c)
    w.provider.answers = []
    search_id = w.search(token).json()["searchId"]
    for case in (other, foreign):
        stranger = w.session(case)
        assert w.call("GET", f"face-search/requests/{search_id}", stranger).status_code == 404
    second = uuid4()
    admin(
        """INSERT INTO marathon.registrations (id,organization_id,event_id,bib_number,
        email_normalized) VALUES (%s,%s,%s,'0043',%s)""",
        (second, c.organization, c.event, uuid4().hex + "@example.invalid"),
    )
    neighbour = w.session(c, second)
    assert w.call("GET", f"face-search/requests/{search_id}", neighbour).status_code == 404
    assert w.call("GET", "face-enrollments", neighbour).json() == {"status": "none"}


def test_database_refuses_weak_foreign_or_unprocessed_face_evidence(world):
    w = world
    c, other, foreign = w.cases
    w.ready(c)
    w.provider.answers = []
    w.search(w.session(c))
    request_id = admin(
        "SELECT id FROM marathon.face_search_requests WHERE registration_id=%s",
        (w.registrations[c],),
    )[0][0]
    app = w.context.db
    for face, similarity in (
        (face_ids(c)[0], Decimal("99")),  # completed request: no longer processing
        (face_ids(other)[0], Decimal("99")),
    ):
        with pytest.raises(Exception) as caught, app.tenant(c.organization) as session:
            session.execute(
                sql_text("SELECT marathon.contribute_face_search_match(:r,:f,:s)"),
                {"r": request_id, "f": face, "s": similarity},
            )
        assert "42501" in str(getattr(caught.value, "orig", caught.value).sqlstate)
    # Below the recorded threshold, on a processing request (set as the owner).
    admin(
        """INSERT INTO marathon.face_search_requests (id,organization_id,event_id,
        registration_id,participant_session_id,face_enrollment_id,consent_event_id,status,
        match_threshold) SELECT gen_random_uuid(),organization_id,event_id,registration_id,
        participant_session_id,face_enrollment_id,consent_event_id,'authorized',match_threshold
        FROM marathon.face_search_requests WHERE id=%s RETURNING id""",
        (request_id,),
    )
    fresh = admin(
        "SELECT id FROM marathon.face_search_requests "
        "WHERE registration_id=%s AND status='authorized'",
        (w.registrations[c],),
    )[0][0]
    admin("UPDATE marathon.face_search_requests SET status='processing' WHERE id=%s", (fresh,))
    with pytest.raises(Exception) as caught, app.tenant(c.organization) as session:
        session.execute(
            sql_text("SELECT marathon.contribute_face_search_match(:r,:f,:s)"),
            {"r": fresh, "f": face_ids(c)[0], "s": Decimal("89.99")},
        )
    assert getattr(caught.value, "orig", caught.value).sqlstate == "42501"
    # Another tenant's context cannot reach the request at all.
    with pytest.raises(Exception) as caught, app.tenant(foreign.organization) as session:
        session.execute(
            sql_text("SELECT marathon.contribute_face_search_match(:r,:f,:s)"),
            {"r": fresh, "f": face_ids(c)[0], "s": Decimal("99")},
        )
    assert getattr(caught.value, "orig", caught.value).sqlstate == "42501"


def test_api_cannot_call_the_p3_contribute_path_or_rewrite_enrollments(world):
    w = world
    c = w.cases[0]
    w.ready(c)
    for statement in (
        "SELECT marathon.contribute_photo_match(:e,:p,:r,'face')",
        "UPDATE marathon.face_enrollments SET status='pending' WHERE registration_id=:r",
        "UPDATE marathon.face_enrollments SET provider_face_reference=gen_random_uuid()::text "
        "WHERE registration_id=:r",
        "UPDATE marathon.face_enrollments SET provider_deleted_at=now() WHERE registration_id=:r",
        "UPDATE marathon.face_search_requests SET match_threshold=50 WHERE registration_id=:r",
        # An indexed face may leave service only through deletion_pending (swept).
        "UPDATE marathon.face_enrollments SET status='revoked', revoked_at=now() "
        "WHERE registration_id=:r",
        "UPDATE marathon.face_enrollments SET provider_deletion_requested_at=now() "
        "WHERE registration_id=:r",
        "UPDATE marathon.face_enrollments SET status='deletion_pending' WHERE registration_id=:r",
    ):
        with pytest.raises(Exception) as caught, w.context.db.tenant(c.organization) as session:
            session.execute(
                sql_text(statement),
                {"e": c.event, "p": c.photo, "r": w.registrations[c]},
            )
        assert getattr(caught.value, "orig", caught.value).sqlstate in {"42501", "22023"}


def processing_request(w, c):
    """A second, processing search request for the case (status set as the owner)."""
    first = admin(
        "SELECT id FROM marathon.face_search_requests WHERE registration_id=%s",
        (w.registrations[c],),
    )[0][0]
    fresh = admin(
        """INSERT INTO marathon.face_search_requests (id,organization_id,event_id,
        registration_id,participant_session_id,face_enrollment_id,consent_event_id,status,
        match_threshold) SELECT gen_random_uuid(),organization_id,event_id,registration_id,
        participant_session_id,face_enrollment_id,consent_event_id,'authorized',match_threshold
        FROM marathon.face_search_requests WHERE id=%s RETURNING id""",
        (first,),
    )[0][0]
    admin("UPDATE marathon.face_search_requests SET status='processing' WHERE id=%s", (fresh,))
    return fresh


def contribute(w, c, request_id, face, similarity):
    with w.context.db.tenant(c.organization) as session:
        session.execute(
            sql_text("SELECT marathon.contribute_face_search_match(:r,:f,:s)"),
            {"r": request_id, "f": face, "s": similarity},
        )


def test_database_accepts_exact_threshold_and_refuses_deleted_faces_and_photos(world):
    w = world
    c = w.cases[0]
    w.ready(c)
    w.provider.answers = []
    w.search(w.session(c))
    fresh = processing_request(w, c)
    first, second = face_ids(c)
    contribute(w, c, fresh, first, THRESHOLD)  # exactly the recorded threshold is strong
    admin(
        "UPDATE marathon.detected_faces SET provider_deletion_requested_at=now() WHERE id=%s",
        (second,),
    )
    with pytest.raises(Exception) as caught:
        contribute(w, c, fresh, second, Decimal("99"))
    assert getattr(caught.value, "orig", caught.value).sqlstate == "42501"
    admin(
        "UPDATE marathon.detected_faces SET provider_deletion_requested_at=NULL WHERE id=%s",
        (second,),
    )
    admin(
        """INSERT INTO marathon.photo_deletions
        (organization_id,event_id,photo_id,source,deleted_by_user_id)
        VALUES (%s,%s,%s,'organizer',%s)""",
        (c.organization, c.event, c.photo, w.user),
        tenant=c.organization,
    )
    try:
        with pytest.raises(Exception) as caught:
            contribute(w, c, fresh, second, Decimal("99"))
        assert getattr(caught.value, "orig", caught.value).sqlstate == "42501"
    finally:
        admin("DELETE FROM marathon.photo_deletions WHERE photo_id=%s", (c.photo,))


def test_match_count_reveals_only_photos_the_participant_can_see(world):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    admin("UPDATE marathon.photos SET publication_status='hidden' WHERE id=%s", (c.photo,))
    w.provider.answers = [(face_refs(c)[0], Decimal("97"))]
    body = w.search(token).json()
    assert body["status"] == "completed"
    assert body["matchCount"] == 0 and body["photoIds"] == []
    assert searches(w, c)[-1][2] == 0


def test_refusals_come_before_the_selfie_is_decoded(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.provider.calls.clear()
    # No consent yet: refused for consent even though the body is not an image.
    response = w.enroll(token, b"not an image")
    assert response.status_code == 409 and response.json()["reason"] == "consent_required"
    admin(
        "UPDATE marathon.participant_sessions SET revoked_at=now() WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert w.enroll(token, b"not an image").status_code == 401
    assert not w.provider.calls


def test_session_revoked_during_enrollment_still_records_the_failure(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.consent(token, "face_enrollment")

    def revoke():
        admin(
            "UPDATE marathon.participant_sessions SET revoked_at=now() WHERE registration_id=%s",
            (w.registrations[c],),
        )

    w.provider.during_index = revoke
    w.provider.selfie_faces = 0
    assert w.enroll(token).status_code == 422
    assert enrollment(w, c)[0][0] == "failed"  # no pending row left blocking a retry


# --- Rate limits ------------------------------------------------------------------------


def test_searches_are_rate_limited_and_every_search_recorded(world):
    w = world
    c = w.cases[0]
    limited = FaceSettings(match_threshold=THRESHOLD, searches_per_hour=2)
    w.client.app.dependency_overrides[face_router.settings_dep] = lambda: limited
    token = w.ready(c)
    w.provider.answers = []
    assert w.search(token).status_code == 201
    assert w.search(token).status_code == 201
    refused = w.search(token)
    assert refused.status_code == 429 and refused.json()["reason"] == "rate_limited"
    assert [s[0] for s in searches(w, c)] == ["completed", "completed"]


def test_provider_failure_records_failed_search_without_identifiers(world, caplog):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    w.provider.fail_search = True
    caplog.set_level(logging.DEBUG)
    refused = w.search(token)
    assert refused.status_code == 503 and refused.json()["reason"] == "provider_unavailable"
    assert [s[0] for s in searches(w, c)] == ["failed"]
    logged = caplog.text + refused.text
    for secret in [*w.provider.enrolled, *face_refs(c), c.collection]:
        assert secret not in logged


# --- Withdrawal and deletion ------------------------------------------------------------


def test_withdrawal_rejects_matches_and_deletes_enrolled_face_on_confirmation(world):
    w = world
    c, other, _ = w.cases
    token = w.ready(c)
    enrolled = enrollment(w, c)[0][1]
    w.provider.answers = [(face_refs(c)[0], Decimal("95"))]
    w.search(token)
    assert purchasable(w, c)
    assert w.consent(token, "face_search", "withdrawn").status_code == 201
    assert not purchasable(w, c)
    assert enrollment(w, c)[0][0] == "deletion_pending"
    # First sweep: provider failure keeps it pending.
    w.provider.fail_delete = True
    sweep_face_retention(w.db, w.provider, session_organization=uuid4(), scope_limit=100)
    assert enrollment(w, c)[0][0] == "deletion_pending"
    assert enrolled in w.provider.collections[c.collection]
    w.provider.fail_delete = False
    w.provider.calls.clear()
    result = sweep_face_retention(w.db, w.provider, session_organization=uuid4(), scope_limit=100)
    assert result.faces_deleted == 1
    assert enrolled not in w.provider.collections[c.collection]
    status, _, deleted_at, *_ = enrollment(w, c)[0]
    assert status == "deleted" and deleted_at is not None
    assert w.call("GET", "face-enrollments", token).json() == {"status": "deleted"}
    # Event photo faces and the other event are untouched.
    assert set(face_refs(c)) <= w.provider.collections[c.collection]
    assert all(("delete_collection", o.collection) not in w.provider.calls for o in (c, other))


def test_withdrawal_waits_for_an_in_flight_search(world):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    w.provider.answers = [(face_refs(c)[0], Decimal("95"))]
    outcome = {}

    def withdraw_during_call():
        with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
            conn.execute("SET lock_timeout='300ms'")
            conn.execute(
                "SELECT set_config('marathon.organization_id',%s,true)", (str(c.organization),)
            )
            try:
                conn.execute(
                    """INSERT INTO marathon.participant_consent_events
                    (organization_id,event_id,registration_id,consent_kind,action,policy_version)
                    VALUES (%s,%s,%s,'face_search','withdrawn',%s)""",
                    (c.organization, c.event, w.registrations[c], POLICY),
                )
                outcome["result"] = "inserted"
            except psycopg.errors.LockNotAvailable:
                outcome["result"] = "waited"

    w.provider.during_search = withdraw_during_call
    assert w.search(token).status_code == 201
    assert outcome["result"] == "waited"
    w.provider.during_search = None
    assert w.consent(token, "face_search", "withdrawn").status_code == 201
    assert not purchasable(w, c)


def test_collection_deletion_at_deadline_also_deletes_enrollments(world):
    w = world
    c = w.cases[0]
    token = w.ready(c)
    w.provider.answers = []
    w.search(token)
    admin("UPDATE marathon.events SET status='archived' WHERE id=%s", (c.event,))
    sweep_face_retention(w.db, w.provider, session_organization=uuid4(), scope_limit=100)
    status, _, deleted_at, *_ = enrollment(w, c)[0]
    assert status == "deleted" and deleted_at is not None
    assert c.collection not in w.provider.collections


def test_concurrent_enrollments_keep_one_face(world):
    w = world
    c = w.cases[0]
    token = w.session(c)
    w.consent(token, "face_enrollment")
    barrier = threading.Barrier(2)
    results = []

    def attempt():
        barrier.wait()
        results.append(w.enroll(token).status_code)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [201, 409]
    assert len(w.provider.enrolled) == 1


# --- Rekognition adapter (botocore Stubber, no transport) -------------------------------


def rekognition():
    client = boto3.client(
        "rekognition",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    return client, Stubber(client)


COLLECTION = collection_id(UUID(int=1), UUID(int=2))
QUERY = "11111111-2222-3333-4444-555555555555"
OTHER = "66666666-7777-8888-9999-000000000000"


def record(face_id):
    return {
        "Face": {
            "FaceId": face_id,
            "BoundingBox": {"Left": 0.1, "Top": 0.1, "Width": 0.2, "Height": 0.2},
            "Confidence": 99.0,
        }
    }


def test_rekognition_selfie_index_requires_exactly_one_face():
    client, stub = rekognition()
    provider = RekognitionFaceProvider(client)
    external = "enrollment-" + "a" * 32
    expected = {
        "CollectionId": COLLECTION,
        "Image": {"Bytes": b"x"},
        "ExternalImageId": external,
        "DetectionAttributes": ["DEFAULT"],
        "MaxFaces": 1,
        "QualityFilter": "AUTO",
    }
    stub.add_response(
        "index_faces", {"FaceRecords": [record(QUERY)], "UnindexedFaces": []}, expected
    )
    stub.add_response(
        "index_faces",
        {"FaceRecords": [record(QUERY)], "UnindexedFaces": [{"Reasons": ["EXCEEDS_MAX_FACES"]}]},
        expected,
    )
    stub.add_response(
        "delete_faces",
        {"DeletedFaces": [QUERY]},
        {"CollectionId": COLLECTION, "FaceIds": [QUERY]},
    )
    stub.add_response("index_faces", {"FaceRecords": [], "UnindexedFaces": []}, expected)
    with stub:
        assert provider.index_selfie(COLLECTION, b"x", external) == QUERY
        with pytest.raises(SelfieRejected):
            provider.index_selfie(COLLECTION, b"x", external)
        with pytest.raises(SelfieRejected):
            provider.index_selfie(COLLECTION, b"x", external)
    with pytest.raises(FaceProviderError):
        provider.index_selfie(COLLECTION, b"x", "a" * 32)  # photo ids are not enrollment ids


def test_rekognition_search_drops_query_face_and_weak_matches():
    client, stub = rekognition()
    provider = RekognitionFaceProvider(client)
    stub.add_response(
        "search_faces",
        {
            "FaceMatches": [
                {"Similarity": 99.0, "Face": {"FaceId": QUERY}},
                {"Similarity": 96.5, "Face": {"FaceId": OTHER}},
                {"Similarity": 70.0, "Face": {"FaceId": "12345678-1234-1234-1234-123456789012"}},
            ]
        },
        {
            "CollectionId": COLLECTION,
            "FaceId": QUERY,
            "FaceMatchThreshold": 90.0,
            "MaxFaces": 4096,
        },
    )
    stub.add_client_error("search_faces", "ResourceNotFoundException", "private detail")
    with stub:
        matches = provider.search_faces(COLLECTION, QUERY, Decimal("90"))
        assert [(m.face_id, m.similarity) for m in matches] == [(OTHER, Decimal("96.50"))]
        with pytest.raises(FaceProviderError) as caught:
            provider.search_faces(COLLECTION, QUERY, Decimal("90"))
    assert caught.value.__cause__ is None and "private" not in str(caught.value)
    with pytest.raises(FaceProviderError):
        provider.search_faces(COLLECTION, QUERY, Decimal("40"))


# --- Measurement arithmetic (no AWS) ---------------------------------------------------


def test_threshold_choice_meets_the_false_positive_target():
    from marathon_api.face.measure import Pair, choose_threshold, rates

    pairs = [Pair(True, Decimal("99")), Pair(True, Decimal("93")), Pair(True, None)]
    pairs += [Pair(False, Decimal("91")), Pair(False, Decimal("80")), Pair(False, None)]
    pairs += [Pair(False, None)] * 7
    assert rates(pairs, Decimal("90")) == (0.1, 1 / 3)
    report = choose_threshold(pairs, 0.0)
    assert report["threshold"] == "91.5" and report["matching_pairs"] == 3
    assert choose_threshold(pairs, 0.1)["threshold"] == "80.5"
    with pytest.raises(ValueError):
        rates([Pair(True, Decimal("99"))], Decimal("90"))


def test_latency_percentile_and_aws_guard():
    from marathon_api.face.measure import main, percentile

    assert percentile([0.2, 0.4, 0.1, 5.5] + [0.3] * 16, 95) == 0.4
    assert percentile([1.0, 2.0], 50) == 1.0
    with pytest.raises(SystemExit):
        main(["threshold", "--manifest", "x.json", "--region", "eu-west-1"])
