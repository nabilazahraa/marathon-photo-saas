"""P4-010: face match corrections, on real PostgreSQL.

1. "This isn't me": the runner hides one photo their face found. It records a rejection of
   that match without a staff reviewer, so the photo leaves the gallery and checkout and a
   later selfie keeps it hidden; staff can undo it.
2. Migration 0030: photos found by a face that staff cleared on the runner's request stay
   found after the event's next match revision, unless the runner withdrew a face consent,
   the clearance came from an email correction, or the face was never cleared.

Face matches come from the real P4-003 search path (fake provider, restricted app LOGIN,
RLS); signing is stubbed and no request leaves the process.
"""

import os
from uuid import uuid4

import psycopg
import pytest
from test_face_gallery_p4_003 import matched, photos, purchasable_photos, shown  # noqa: F401
from test_face_indexing_p4_003 import admin, offline  # noqa: F401
from test_face_search_p4_003 import (  # noqa: F401
    _originals,
    _worker_database,
    acceptance_database,
    face_case,
    world,
)

from marathon_api.routers import participant_gallery as gallery


@pytest.fixture
def fixed(request):
    """The gallery world, plus clean-up of the rows these tests add."""
    w = request.getfixturevalue("shown")
    yield w
    orgs = list({c.organization for c in w.cases})
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        for table in ("download_entitlements", "face_enrollment_clearances", "audit_events"):
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])", (orgs,)
            )


def not_me(w, token, photo, *, origin=True):
    return w.call("POST", f"photos/{photo}/not-me", token, origin=origin)


def gallery_items(w, token):
    response = w.call("GET", "photos", token, origin=False)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def free_gallery(case):
    """Free access is the simplest live entitlement to insert (the trigger needs free mode)."""
    admin("UPDATE marathon.events SET gallery_mode='free' WHERE id=%s", (case.event,))


def match_row(w, case):
    return admin(
        """SELECT id, decision, reviewed_by_membership_id, reviewed_at, review_reason
        FROM marathon.photo_registration_matches WHERE registration_id=%s""",
        (w.registrations[case],),
    )


# ---------------------------------------------------------------------------------------
# "This isn't me"


def test_not_me_hides_the_photo_and_records_a_runner_rejection(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    items = gallery_items(w, token)
    assert [(i["photoId"], i["foundByFace"]) for i in items] == [(str(c.photo), True)]

    response = not_me(w, token, c.photo)
    assert response.status_code == 204, response.text
    assert photos(w, token) == [] == purchasable_photos(w, c)
    [(match_id, decision, reviewer, reviewed_at, reason)] = match_row(w, c)
    assert (decision, reviewer, reviewed_at) == ("rejected", None, None)
    assert reason == gallery.NOT_ME_REASON
    history = admin(
        """SELECT from_decision, to_decision, actor_membership_id, reason
        FROM marathon.photo_match_reviews WHERE match_id=%s ORDER BY recorded_at, id""",
        (match_id,),
    )
    assert history[-1] == ("candidate", "rejected", None, gallery.NOT_ME_REASON)
    audit = admin(
        """SELECT actor_user_id, resource_type, safe_metadata FROM marathon.audit_events
        WHERE action='match.rejected_by_participant' AND resource_id=%s""",
        (match_id,),
    )
    assert audit == [(None, "photo_match", {"registrationId": str(w.registrations[c])})]
    # Once hidden it is no longer the runner's to hide.
    assert not_me(w, token, c.photo).status_code == 404


def test_a_new_search_does_not_bring_a_hidden_photo_back(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    assert not_me(w, token, c.photo).status_code == 204
    # The same face found again adds evidence to the same match row, which stays rejected.
    body = w.search(token).json()
    assert body["status"] == "completed"
    assert photos(w, token) == [] == purchasable_photos(w, c)
    assert [r[1] for r in match_row(w, c)] == ["rejected"]


def test_staff_undo_shows_the_photo_again(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    assert not_me(w, token, c.photo).status_code == 204
    admin(
        "UPDATE marathon.photo_registration_matches SET decision='candidate', review_reason=NULL "
        "WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert photos(w, token) == [str(c.photo)] == purchasable_photos(w, c)


def test_not_me_needs_a_live_session_and_the_site_origin(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    assert not_me(w, None, c.photo).status_code == 401
    assert not_me(w, token, c.photo, origin=False).status_code == 403
    assert not_me(w, "not-a-session", c.photo).status_code == 401
    assert photos(w, token) == [str(c.photo)]


def test_not_me_refuses_photos_the_runner_cannot_hide(fixed):
    w = fixed
    c, other, _ = w.cases
    token, _ = matched(w, c)
    other_token, _ = matched(w, other)
    # A photo of no match, a photo of another runner (other event), and a malformed id.
    assert not_me(w, token, uuid4()).status_code == 404
    assert not_me(w, token, other.photo).status_code == 404
    assert w.call("POST", "photos/not-a-uuid/not-me", token).status_code == 422
    # A staff-approved match is not the runner's to hide.
    admin(
        "UPDATE marathon.photo_registration_matches SET decision='approved' "
        "WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert [i["foundByFace"] for i in gallery_items(w, token)] == [False]
    assert not_me(w, token, c.photo).status_code == 404
    assert photos(w, token) == [str(c.photo)]
    assert photos(w, other_token) == [str(other.photo)]


def test_not_me_refuses_a_photo_bought_on_its_own(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    free_gallery(c)
    admin(
        """INSERT INTO marathon.download_entitlements
        (organization_id,event_id,registration_id,access_kind,photo_id,grant_reason)
        VALUES (%s,%s,%s,'photo',%s,'free_event')""",
        (c.organization, c.event, w.registrations[c], c.photo),
    )
    response = not_me(w, token, c.photo)
    assert response.status_code == 409
    assert response.json()["reason"] == "already_owned"
    assert photos(w, token) == [str(c.photo)]
    assert [r[1] for r in match_row(w, c)] == ["candidate"]


def test_all_photos_access_does_not_stop_not_me(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    free_gallery(c)
    admin(
        """INSERT INTO marathon.download_entitlements
        (organization_id,event_id,registration_id,access_kind,grant_reason)
        VALUES (%s,%s,%s,'event_all','free_event')""",
        (c.organization, c.event, w.registrations[c]),
    )
    assert not_me(w, token, c.photo).status_code == 204
    assert photos(w, token) == []


def test_not_me_refuses_a_photo_in_a_payment_already_started(fixed, monkeypatch):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    monkeypatch.setattr(gallery, "open_items", lambda session, scope: (False, {c.photo}))
    response = not_me(w, token, c.photo)
    assert response.status_code == 409
    assert response.json()["reason"] == "in_open_order"
    assert [r[1] for r in match_row(w, c)] == ["candidate"]
    # A started payment for all photos does not stop it: that access does not depend on it.
    monkeypatch.setattr(gallery, "open_items", lambda session, scope: (True, set()))
    assert not_me(w, token, c.photo).status_code == 204


# ---------------------------------------------------------------------------------------
# Migration 0030: a face staff cleared keeps the photos it found


def clear_face(w, case, reason="staff_request"):
    """What the staff clear does to the face (privacy_staff._clear_faces), plus its record."""
    reg = w.registrations[case]
    admin(
        """UPDATE marathon.face_enrollments
        SET status = CASE WHEN provider_face_reference IS NULL THEN 'revoked'
                          ELSE 'deletion_pending' END,
            revoked_at = COALESCE(revoked_at, clock_timestamp()),
            provider_deletion_requested_at = CASE WHEN provider_face_reference IS NULL
              THEN provider_deletion_requested_at
              ELSE COALESCE(provider_deletion_requested_at, clock_timestamp()) END
        WHERE registration_id=%s AND status IN ('pending','active')""",
        (reg,),
    )
    if reason is not None:
        admin(
            """INSERT INTO marathon.face_enrollment_clearances
            (organization_id,event_id,registration_id,face_enrollment_id,reason,cleared_by_user_id)
            SELECT organization_id,event_id,registration_id,id,%s,%s
            FROM marathon.face_enrollments WHERE registration_id=%s""",
            (reason, w.user, reg),
        )


def rematch(w, case):
    """A roster change bumps the event's match revision; the rematch re-judges the photo."""
    admin(
        """INSERT INTO marathon.registrations
        (id,organization_id,event_id,bib_number,email_normalized)
        VALUES (%s,%s,%s,%s,%s)""",
        (uuid4(), case.organization, case.event, uuid4().hex[:6], uuid4().hex + "@example.invalid"),
    )
    admin(
        "SELECT marathon.refresh_photo_match_validity(%s,%s)",
        (case.event, case.photo),
        tenant=case.organization,
    )


def test_photos_of_a_face_staff_cleared_survive_the_next_rematch(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    clear_face(w, c)
    assert photos(w, token) == [str(c.photo)]
    rematch(w, c)
    assert photos(w, token) == [str(c.photo)] == purchasable_photos(w, c)


def test_photos_of_a_face_revoked_without_a_staff_clearance_are_hidden(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    clear_face(w, c, reason=None)
    rematch(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_photos_of_a_face_cleared_by_an_email_correction_are_hidden(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    clear_face(w, c, reason="email_change")
    rematch(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)


@pytest.mark.parametrize("kind", ["face_search", "face_enrollment"])
def test_a_withdrawal_after_the_clearance_hides_the_photos_for_good(fixed, kind):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    clear_face(w, c)
    assert w.consent(token, kind, action="withdrawn").status_code == 201
    rematch(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)
    # Granting again does not bring back the face the runner withdrew.
    assert w.consent(token, kind).status_code == 201
    rematch(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_a_rejection_of_a_cleared_face_match_still_hides_the_photo(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    assert not_me(w, token, c.photo).status_code == 204
    clear_face(w, c)
    rematch(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_a_runner_rejection_after_a_staff_reset_names_no_staff_member(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    [(membership,)] = admin(
        "SELECT id FROM marathon.organization_memberships WHERE organization_id=%s LIMIT 1",
        (c.organization,),
    )
    # Staff rejected the match, then undid it: the candidate row keeps that reviewer.
    admin(
        "UPDATE marathon.photo_registration_matches SET decision='candidate', "
        "reviewed_by_membership_id=%s, reviewed_at=now(), review_reason='undo' "
        "WHERE registration_id=%s",
        (membership, w.registrations[c]),
    )
    assert not_me(w, token, c.photo).status_code == 204
    [(match_id, decision, reviewer, reviewed_at, _)] = match_row(w, c)
    assert (decision, reviewer, reviewed_at) == ("rejected", None, None)
    [last] = admin(
        """SELECT actor_membership_id FROM marathon.photo_match_reviews WHERE match_id=%s
        ORDER BY recorded_at DESC, to_decision='rejected' DESC LIMIT 1""",
        (match_id,),
    )
    assert last == (None,)


def test_a_face_revoked_when_the_runner_left_the_roster_stays_hidden_after_a_clear(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    reg = w.registrations[c]
    # Leaving the roster revokes the face (0012); coming back does not restore it.
    admin("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (reg,))
    admin("UPDATE marathon.registrations SET status='active' WHERE id=%s", (reg,))
    # Staff clear later (here: ten minutes later); the clear stamps the face revoked earlier.
    admin(
        """INSERT INTO marathon.face_enrollment_clearances
        (organization_id,event_id,registration_id,face_enrollment_id,reason,cleared_by_user_id,
         cleared_at)
        SELECT organization_id,event_id,registration_id,id,'staff_request',%s,
          clock_timestamp()+interval '10 minutes'
        FROM marathon.face_enrollments WHERE registration_id=%s""",
        (w.user, reg),
    )
    rematch(w, c)
    assert photos(w, w.session(c)) == [] == purchasable_photos(w, c)


def test_withdraw_regrant_then_clear_keeps_the_photos_hidden(fixed):
    w = fixed
    c = w.cases[0]
    token, _ = matched(w, c)
    assert w.consent(token, "face_search", action="withdrawn").status_code == 201
    assert w.consent(token, "face_search").status_code == 201
    clear_face(w, c)
    rematch(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)
