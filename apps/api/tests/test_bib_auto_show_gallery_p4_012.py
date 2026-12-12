"""P4-012: bib matches read on a person in the participant gallery, on real PostgreSQL.

A bib read on a person shows in the gallery at once, without staff review, and agrees with
marathon.photo_purchasable; one read off a person (a banner) does not. The runner may hide a
bib-found photo with "This isn't me", as for a face-found one. Bib evidence is recorded as
the worker records it (detection, placement, contribute_photo_match, validity refresh); the
worker side is tested in test_bib_auto_show_p4_012.py. Signing is stubbed.
"""

import os
from uuid import uuid4

import psycopg
import pytest
from test_face_gallery_p4_003 import photos, purchasable_photos, shown  # noqa: F401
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
def bibbed(request):
    w = request.getfixturevalue("shown")
    yield w
    orgs = list({c.organization for c in w.cases})
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET session_replication_role = replica")
        for table in ("detected_bib_placements", "detected_bibs", "audit_events"):
            conn.execute(
                f"DELETE FROM marathon.{table} WHERE organization_id = ANY(%s::uuid[])", (orgs,)
            )


def bib_read(w, case, *, on_person=True):
    """Record a read of the runner's bib (0042) on the case photo, as the worker does."""
    detected = uuid4()
    admin(
        """INSERT INTO marathon.detected_bibs (id,organization_id,event_id,photo_id,
        raw_ocr_text,bib_candidate,bounding_box,detection_confidence)
        VALUES (%s,%s,%s,%s,'0042','0042','{}'::jsonb,99.00)""",
        (detected, case.organization, case.event, case.photo),
    )
    admin(
        """INSERT INTO marathon.detected_bib_placements
        (organization_id,event_id,photo_id,detected_bib_id,on_person) VALUES (%s,%s,%s,%s,%s)""",
        (case.organization, case.event, case.photo, detected, on_person),
    )
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute(
            "SELECT set_config('marathon.organization_id',%s,true)", (str(case.organization),)
        )
        conn.execute(
            "SELECT marathon.contribute_photo_match(%s,%s,%s,'bib',%s,NULL,NULL,99.00)",
            (case.event, case.photo, w.registrations[case], detected),
        )
        conn.execute(
            "SELECT marathon.refresh_photo_match_validity(%s,%s)", (case.event, case.photo)
        )


def items(w, token):
    response = w.call("GET", "photos", token, origin=False)
    assert response.status_code == 200, response.text
    return [(i["photoId"], i["foundByFace"]) for i in response.json()["items"]]


def match_row(w, case):
    return admin(
        """SELECT id, decision, reviewed_by_membership_id, reviewed_at, review_reason
        FROM marathon.photo_registration_matches WHERE registration_id=%s""",
        (w.registrations[case],),
    )


def test_bib_on_a_person_is_shown_at_once_and_may_be_hidden(bibbed):
    w = bibbed
    c = w.cases[0]
    bib_read(w, c)
    token = w.session(c)
    assert items(w, token) == [(str(c.photo), True)]
    assert photos(w, token) == purchasable_photos(w, c) == [str(c.photo)]
    assert [r[1] for r in match_row(w, c)] == ["candidate"]  # no staff review

    response = w.call("POST", f"photos/{c.photo}/not-me", token)
    assert response.status_code == 204, response.text
    assert photos(w, token) == [] == purchasable_photos(w, c)
    [(_, decision, reviewer, reviewed_at, reason)] = match_row(w, c)
    assert (decision, reviewer, reviewed_at, reason) == (
        "rejected",
        None,
        None,
        gallery.NOT_ME_REASON,
    )
    assert w.call("POST", f"photos/{c.photo}/not-me", token).status_code == 404
    # A later read of the same bib does not bring it back.
    bib_read(w, c)
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_banner_read_is_not_shown_and_cannot_be_hidden(bibbed):
    w = bibbed
    c = w.cases[0]
    bib_read(w, c, on_person=False)
    token = w.session(c)
    assert items(w, token) == [] and purchasable_photos(w, c) == []
    assert w.call("POST", f"photos/{c.photo}/not-me", token).status_code == 404
    assert [r[1] for r in match_row(w, c)] == ["candidate"]


def test_staff_approved_banner_read_is_shown_but_not_the_runners_to_hide(bibbed):
    w = bibbed
    c = w.cases[0]
    bib_read(w, c, on_person=False)
    [(match_id, *_)] = match_row(w, c)
    [(member,)] = admin(
        "SELECT id FROM marathon.organization_memberships WHERE organization_id=%s LIMIT 1",
        (c.organization,),
    )
    admin(
        """UPDATE marathon.photo_registration_matches SET decision='approved',
        reviewed_by_membership_id=%s, reviewed_at=now() WHERE id=%s""",
        (member, match_id),
    )
    token = w.session(c)
    assert items(w, token) == [(str(c.photo), False)]
    assert w.call("POST", f"photos/{c.photo}/not-me", token).status_code == 404


def test_one_runners_bib_does_not_show_to_another_runner(bibbed):
    w = bibbed
    first, second = w.cases[0], w.cases[1]
    bib_read(w, first)
    assert photos(w, w.session(second)) == []
