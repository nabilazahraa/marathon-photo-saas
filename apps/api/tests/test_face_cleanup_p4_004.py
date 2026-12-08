"""P4-004 part 3: staff clearing an enrolled face, and the face cleanup on an email change.

Real PostgreSQL through the restricted app LOGIN, on the P4-003 step 2 world (consents,
selfie enrollment and face search with an in-memory provider). Staff act as the seeded
test subjects, given memberships in the world's organization for these tests only.
"""

import os
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy.engine import make_url
from test_face_gallery_p4_003 import photos, shown  # noqa: F401
from test_face_indexing_p4_003 import admin, face_case  # noqa: F401
from test_face_search_p4_003 import (  # noqa: F401
    POLICY,
    _originals,
    _worker_database,
    acceptance_database,
    enrollment,
    face_refs,
    purchasable,
    world,
)

from marathon_api.face import service as face_service
from marathon_api.worker.face_retention import sweep_face_retention

STAFF = {"owner-a": "owner", "admin-a": "admin", "photographer-a": "photographer"}


def bearer(user="owner-a"):
    return {"Authorization": f"Bearer {user}"}


@pytest.fixture
def staff(request):
    """Memberships in the world's organization for the seeded staff subjects."""
    ready = request.getfixturevalue("shown")
    org = ready.cases[0].organization
    members, created = [], []
    for subject, role in STAFF.items():
        user = uuid4()
        if admin(
            """INSERT INTO marathon.app_users(id,auth_subject,email_normalized)
            VALUES (%s,%s,%s) ON CONFLICT (auth_subject) DO NOTHING RETURNING id""",
            (user, subject, uuid4().hex + "@example.invalid"),
        ):
            created.append(user)
        member = uuid4()
        admin(
            """INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status)
            SELECT %s,%s,id,%s,'active' FROM marathon.app_users WHERE auth_subject=%s""",
            (member, org, role, subject),
        )
        members.append(member)
    yield ready
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "DELETE FROM marathon.face_enrollment_clearances WHERE organization_id=%s", (org,)
        )
        conn.execute("DELETE FROM marathon.audit_events WHERE organization_id=%s", (org,))
        conn.execute(
            "DELETE FROM marathon.organization_memberships WHERE id = ANY(%s::uuid[])", (members,)
        )
        conn.execute("DELETE FROM marathon.app_users WHERE id = ANY(%s::uuid[])", (created,))


def clear_url(case, registration):
    return f"/v1/organizer/events/{case.event}/registrations/{registration}/face-enrollment/clear"


def email_url(case, registration):
    return f"/v1/organizer/events/{case.event}/registrations/{registration}/email"


def clearances(w, case):
    return admin(
        """SELECT reason FROM marathon.face_enrollment_clearances
        WHERE registration_id=%s ORDER BY cleared_at""",
        (w.registrations[case],),
    )


def latest_consents(w, case):
    rows = admin(
        """SELECT DISTINCT ON (consent_kind) consent_kind, action
        FROM marathon.participant_consent_events WHERE registration_id=%s
        ORDER BY consent_kind, consent_version DESC""",
        (w.registrations[case],),
    )
    return dict(rows)


def audits(case, action):
    return admin(
        "SELECT safe_metadata FROM marathon.audit_events WHERE organization_id=%s AND action=%s",
        (case.organization, action),
    )


def found_by_face(w, case, token):
    w.provider.answers = [(face_refs(case)[0], Decimal("96"))]
    assert w.search(token).status_code == 201
    assert purchasable(w, case)


def app_conninfo():
    u = make_url(os.environ["MARATHON_APP_DSN"])
    return psycopg.conninfo.make_conninfo(
        host=u.host, port=u.port, dbname=u.database, user=u.username, password=u.password
    )


# --- Staff clear on the runner's request -------------------------------------------------


def test_staff_clear_keeps_consent_and_matches_and_deletes_the_face(staff):
    w = staff
    c = w.cases[0]
    token = w.ready(c)
    enrolled = enrollment(w, c)[0][1]
    found_by_face(w, c, token)
    response = w.client.post(clear_url(c, w.registrations[c]), headers=bearer())
    assert response.status_code == 200, response.text
    assert response.json() == {"facesCleared": 1, "searchesStopped": 0}
    assert enrollment(w, c)[0][0] == "deletion_pending"
    assert clearances(w, c) == [("staff_request",)]
    # Consent and the photos already found stay (owner decision, 8 Dec 2026).
    assert latest_consents(w, c) == {"face_enrollment": "granted", "face_search": "granted"}
    assert purchasable(w, c)
    # Search needs an enrolled face again.
    assert w.search(token).status_code == 409
    [(metadata,)] = audits(c, "registration.face_enrollment_cleared")
    assert metadata == {
        "face_consents_withdrawn": 0,
        "face_searches_stopped": 0,
        "faces_revoked": 1,
        "faces_cleared": 1,
    }
    assert enrolled not in str(metadata)
    # The worker's retention sweep deletes the face from the provider.
    sweep_face_retention(w.db, w.provider, session_organization=uuid4(), scope_limit=100)
    assert enrollment(w, c)[0][0] == "deleted"
    assert enrolled not in w.provider.collections[c.collection]
    # Repeating it changes nothing and is not audited again.
    again = w.client.post(clear_url(c, w.registrations[c]), headers=bearer("admin-a"))
    assert again.json() == {"facesCleared": 0, "searchesStopped": 0}
    assert len(audits(c, "registration.face_enrollment_cleared")) == 1


def test_staff_clear_also_covers_a_face_the_runner_withdrew(staff):
    w = staff
    c = w.cases[0]
    token = w.ready(c)
    assert w.consent(token, "face_enrollment", "withdrawn").status_code == 201
    assert clearances(w, c) == []  # the runner's own withdrawal is not a clearance
    response = w.client.post(clear_url(c, w.registrations[c]), headers=bearer("admin-a"))
    assert response.json() == {"facesCleared": 1, "searchesStopped": 0}
    assert clearances(w, c) == [("staff_request",)]


def test_staff_clear_stops_an_open_search(staff):
    w = staff
    c = w.cases[0]
    w.ready(c)
    reg = w.registrations[c]
    admin(
        """INSERT INTO marathon.face_search_requests
        (organization_id,event_id,registration_id,participant_session_id,face_enrollment_id,
         consent_event_id,status,match_threshold)
        SELECT %s,%s,%s,
          (SELECT id FROM marathon.participant_sessions WHERE registration_id=%s
            AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1),
          (SELECT id FROM marathon.face_enrollments WHERE registration_id=%s AND status='active'),
          (SELECT id FROM marathon.participant_consent_events WHERE registration_id=%s
            AND consent_kind='face_search' ORDER BY consent_version DESC LIMIT 1),
          'authorized', 90""",
        (c.organization, c.event, reg, reg, reg, reg),
        tenant=c.organization,
    )
    response = w.client.post(clear_url(c, reg), headers=bearer())
    assert response.json() == {"facesCleared": 1, "searchesStopped": 1}
    assert admin(
        "SELECT status FROM marathon.face_search_requests WHERE registration_id=%s", (reg,)
    ) == [("rejected",)]


def test_a_registration_without_a_face_is_a_no_op(staff):
    w = staff
    c = w.cases[0]
    response = w.client.post(clear_url(c, w.registrations[c]), headers=bearer())
    assert response.json() == {"facesCleared": 0, "searchesStopped": 0}
    assert audits(c, "registration.face_enrollment_cleared") == []


@pytest.mark.parametrize(
    ("user", "status"), [("photographer-a", 403), ("owner-b", 404), ("stranger", 404)]
)
def test_only_event_managers_may_clear(staff, user, status):
    w = staff
    c = w.cases[0]
    w.ready(c)
    response = w.client.post(clear_url(c, w.registrations[c]), headers=bearer(user))
    assert response.status_code == status
    assert enrollment(w, c)[0][0] == "active" and clearances(w, c) == []


def test_another_events_registration_or_unknown_id_is_not_found(staff):
    w = staff
    c, other, foreign = w.cases
    w.ready(other)
    # The other event's registration through this event's path, and an unknown id.
    for registration in (w.registrations[other], uuid4()):
        response = w.client.post(clear_url(c, registration), headers=bearer())
        assert response.status_code == 404
    assert enrollment(w, other)[0][0] == "active"
    # Another organization's event.
    w.ready(foreign)
    response = w.client.post(clear_url(foreign, w.registrations[foreign]), headers=bearer())
    assert response.status_code == 404
    assert enrollment(w, foreign)[0][0] == "active"


# --- Email change ---------------------------------------------------------------------


def test_email_change_withdraws_face_consent_hides_matches_and_clears_the_face(staff):
    w = staff
    c, other, _ = w.cases
    token = w.ready(c)
    other_token = w.ready(other)
    found_by_face(w, c, token)
    enrolled = enrollment(w, c)[0][1]
    response = w.client.put(
        email_url(c, w.registrations[c]),
        json={"email": "corrected-runner@example.invalid"},
        headers=bearer(),
    )
    assert response.status_code == 200, response.text
    assert latest_consents(w, c) == {"face_enrollment": "withdrawn", "face_search": "withdrawn"}
    assert not purchasable(w, c)  # matches made with the old face are hidden
    assert enrollment(w, c)[0][0] == "deletion_pending"
    assert clearances(w, c) == [("email_change",)]
    assert w.search(token).status_code == 401  # the old holder's session is revoked
    [(metadata,)] = audits(c, "registration.email_changed")
    assert metadata["face_consents_withdrawn"] == 2 and metadata["faces_cleared"] == 1
    assert metadata["faces_revoked"] == 1 and metadata["face_searches_stopped"] == 0
    assert "corrected-runner" not in str(metadata)
    sweep_face_retention(w.db, w.provider, session_organization=uuid4(), scope_limit=100)
    assert enrolled not in w.provider.collections[c.collection]
    # The other event's runner is untouched.
    assert enrollment(w, other)[0][0] == "active"
    assert latest_consents(w, other) == {"face_enrollment": "granted", "face_search": "granted"}
    assert other_token


def test_email_change_without_any_face_data_records_nothing_face_related(staff):
    w = staff
    c = w.cases[0]
    response = w.client.put(
        email_url(c, w.registrations[c]),
        json={"email": "plain-runner@example.invalid"},
        headers=bearer(),
    )
    assert response.status_code == 200
    assert latest_consents(w, c) == {} and clearances(w, c) == []
    [(metadata,)] = audits(c, "registration.email_changed")
    assert metadata["face_consents_withdrawn"] == 0 and metadata["faces_cleared"] == 0


# --- Database rules -------------------------------------------------------------------


def test_only_the_definer_writes_clearances_and_only_for_faces_out_of_service(staff):
    w = staff
    c = w.cases[0]
    w.ready(c)
    reg = w.registrations[c]
    face = admin("SELECT id FROM marathon.face_enrollments WHERE registration_id=%s", (reg,))[0][0]
    owner = admin("SELECT id FROM marathon.app_users WHERE auth_subject='owner-a'")[0][0]
    photographer = admin("SELECT id FROM marathon.app_users WHERE auth_subject='photographer-a'")[
        0
    ][0]
    record = "SELECT marathon.record_face_enrollment_clearances(%s,%s,%s,%s)"
    with psycopg.connect(app_conninfo()) as conn:
        tenant = "SELECT set_config('marathon.organization_id',%s,false)"
        conn.execute(tenant, (str(c.organization),))
        # The API role cannot write clearance rows itself.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                """INSERT INTO marathon.face_enrollment_clearances
                (organization_id,event_id,registration_id,face_enrollment_id,reason,
                 cleared_by_user_id) VALUES (%s,%s,%s,%s,'staff_request',%s)""",
                (c.organization, c.event, reg, face, owner),
            )
        conn.rollback()
        conn.execute(tenant, (str(c.organization),))
        # Only an active owner or admin may be the actor.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(record, (c.event, reg, photographer, "staff_request"))
        conn.rollback()
        conn.execute(tenant, (str(c.organization),))
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(record, (c.event, reg, owner, "anything"))
        conn.rollback()
        conn.execute(tenant, (str(c.organization),))
        # A face still in service gets no clearance.
        assert conn.execute(record, (c.event, reg, owner, "staff_request")).fetchone() == (0,)
        conn.rollback()
        # Another organization's context cannot record one here.
        conn.execute(tenant, (str(uuid4()),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(record, (c.event, reg, owner, "staff_request"))
        conn.rollback()
    w.client.post(clear_url(c, reg), headers=bearer())
    with psycopg.connect(app_conninfo()) as conn:
        conn.execute(
            "SELECT set_config('marathon.organization_id',%s,false)", (str(c.organization),)
        )
        for statement in (
            "UPDATE marathon.face_enrollment_clearances SET reason='email_change'",
            "DELETE FROM marathon.face_enrollment_clearances",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
            conn.rollback()
        # Another organization sees none of them.
        conn.execute("SELECT set_config('marathon.organization_id',%s,false)", (str(uuid4()),))
        count = conn.execute("SELECT count(*) FROM marathon.face_enrollment_clearances")
        assert count.fetchone() == (0,)
    assert clearances(w, c) == [("staff_request",)]
    assert POLICY


# --- Enrolling again (P4-003 code, changed here with Track B's agreement) -----------------


def test_a_runners_own_withdrawal_still_refuses_a_new_face(staff):
    w = staff
    c = w.cases[0]
    token = w.ready(c)
    assert w.consent(token, "face_enrollment", "withdrawn").status_code == 201
    assert w.consent(token, "face_enrollment").status_code == 201
    assert w.call("GET", "face-enrollments", token).json()["status"] == "deletion_pending"
    refused = w.enroll(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "already_enrolled"


def test_after_a_staff_clear_the_runner_enrols_again(staff):
    w = staff
    c = w.cases[0]
    token = w.ready(c)
    assert w.client.post(clear_url(c, w.registrations[c]), headers=bearer()).status_code == 200
    # The selfie page offers the upload form again (it shows it only for "none").
    assert w.call("GET", "face-enrollments", token).json() == {"status": "none"}
    response = w.enroll(token)
    assert response.status_code == 201, response.text
    assert enrollment(w, c)[0][0] == "active"
    assert len(w.provider.enrolled) == 2
    # One face again: a second try is refused.
    refused = w.enroll(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "already_enrolled"


def test_after_an_email_change_the_new_runner_consents_enrols_and_finds_the_photo(staff):
    w = staff
    c = w.cases[0]
    old = w.ready(c)
    found_by_face(w, c, old)
    assert photos(w, old) == [str(c.photo)]
    w.client.put(
        email_url(c, w.registrations[c]),
        json={"email": "corrected-runner@example.invalid"},
        headers=bearer(),
    )
    new = w.session(c)
    assert photos(w, new) == []
    assert w.call("GET", "face-enrollments", new).json() == {"status": "none"}
    refused = w.enroll(new)
    assert refused.status_code == 409 and refused.json()["reason"] == "consent_required"
    assert w.consent(new, "face_enrollment").status_code == 201
    assert w.consent(new, "face_search").status_code == 201
    assert w.enroll(new).status_code == 201
    assert enrollment(w, c)[0][0] == "active"
    w.provider.answers = [(face_refs(c)[0], Decimal("96"))]
    assert w.search(new).status_code == 201
    assert photos(w, new) == [str(c.photo)]


def test_a_clearance_of_another_registration_event_or_tenant_does_not_count(staff):
    w = staff
    c, other, foreign = w.cases
    token = w.ready(c)
    assert w.consent(token, "face_enrollment", "withdrawn").status_code == 201
    assert w.consent(token, "face_enrollment").status_code == 201
    # Another runner of the same event, the other event's runner and another tenant's.
    neighbour = uuid4()
    admin(
        """INSERT INTO marathon.registrations
        (id,organization_id,event_id,bib_number,email_normalized) VALUES (%s,%s,%s,'0043',%s)""",
        (neighbour, c.organization, c.event, uuid4().hex + "@example.invalid"),
    )
    neighbour_token = w.session(c, neighbour)
    assert w.consent(neighbour_token, "face_enrollment").status_code == 201
    assert w.enroll(neighbour_token).status_code == 201
    assert w.client.post(clear_url(c, neighbour), headers=bearer()).status_code == 200
    w.ready(other)
    assert (
        w.client.post(clear_url(other, w.registrations[other]), headers=bearer()).status_code == 200
    )
    foreign_token = w.ready(foreign)
    assert w.consent(foreign_token, "face_enrollment", "withdrawn").status_code == 201
    admin(
        """INSERT INTO marathon.face_enrollment_clearances
        (organization_id,event_id,registration_id,face_enrollment_id,reason,cleared_by_user_id)
        SELECT organization_id,event_id,registration_id,id,'staff_request',
          (SELECT id FROM marathon.app_users WHERE auth_subject='owner-a')
        FROM marathon.face_enrollments WHERE registration_id=%s""",
        (w.registrations[foreign],),
    )
    refused = w.enroll(token)
    assert refused.status_code == 409 and refused.json()["reason"] == "already_enrolled"


def test_a_consent_grant_waiting_on_an_email_change_is_refused(staff, monkeypatch):
    """Security review M1: the old holder's grant must not pass to the corrected runner."""
    w = staff
    c = w.cases[0]
    token = w.session(c)
    real_lock = face_service.lock_runner

    def email_change_wins(session, scope):
        # Stands in for an email change that commits while the grant waits for the lock.
        admin("UPDATE marathon.participant_sessions SET revoked_at=now() WHERE id=%s", (scope.id,))
        real_lock(session, scope)

    monkeypatch.setattr(face_service, "lock_runner", email_change_wins)
    response = w.consent(token, "face_enrollment")
    assert response.status_code == 401
    assert latest_consents(w, c) == {}
