"""P4-003 step 3: strong face matches in the participant gallery, on real PostgreSQL.

Face matches come from the real step 2 search path (fake provider, restricted app LOGIN,
RLS). The gallery shows a photo once however many sources matched it, shows strong face
matches at once without staff review, keeps hiding rejected matches, and agrees with
marathon.photo_purchasable, the rule checkout uses. Signing is stubbed; no request leaves
the process.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from test_face_indexing_p4_003 import admin, offline  # noqa: F401
from test_face_search_p4_003 import (  # noqa: F401
    World,
    _originals,
    _worker_database,
    acceptance_database,
    face_case,
    face_refs,
    world,
)

from marathon_api.routers import participant_gallery as gallery
from marathon_api.worker.previews import KINDS, WATERMARK_VERSION


@pytest.fixture
def shown(request, monkeypatch):
    """The world with gallery-ready previews and a stub signer."""
    w = request.getfixturevalue("world")

    class Signer:
        def sign(self, key, org, event):
            return f"https://signed.example.invalid/{kind_of(key)}"

    monkeypatch.setattr(gallery, "_signer", lambda context, org, event: Signer())
    for c in w.cases:
        admin(
            """INSERT INTO marathon.photo_processing_jobs
            (organization_id,event_id,photo_id,job_kind,status,started_at,finished_at)
            VALUES (%s,%s,%s,'preview','completed',now(),now())
            ON CONFLICT (organization_id,event_id,photo_id,job_kind,processing_version)
            DO UPDATE SET status='completed', started_at=now(), finished_at=now(),
              lease_owner=NULL, lease_expires_at=NULL""",
            (c.organization, c.event, c.photo),
        )
        for kind, (edge, prefix) in KINDS.items():
            admin(
                """INSERT INTO marathon.photo_variants (organization_id,event_id,photo_id,
                variant_kind,private_object_key,width_px,height_px,watermark_version)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    c.organization,
                    c.event,
                    c.photo,
                    kind,
                    f"{prefix}/{c.organization}/{c.event}/{uuid4().hex}.jpg",
                    edge,
                    max(1, edge * 2 // 3),
                    WATERMARK_VERSION,
                ),
            )
    yield w
    orgs = list({c.organization for c in w.cases})
    admin("DELETE FROM marathon.photo_variants WHERE organization_id=ANY(%s::uuid[])", (orgs,))


def kind_of(key):
    return key.split("/", 1)[0]


def photos(w: World, token):
    response = w.call("GET", "photos", token, origin=False)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totalCount"] == len(body["items"])
    return [item["photoId"] for item in body["items"]]


def purchasable_photos(w: World, case, registration=None):
    reg = registration or w.registrations[case]
    return [
        str(r[0])
        for r in admin(
            """SELECT p.id FROM marathon.photos p WHERE p.organization_id=%s AND p.event_id=%s
            AND marathon.photo_purchasable(p.organization_id,p.event_id,%s,p.id)""",
            (case.organization, case.event, reg),
            tenant=case.organization,
        )
    ]


def matched(w: World, case, similarity=Decimal("97.00"), *, both=False):
    """Enroll, then search with strong answers for one or both faces of the case photo."""
    token = w.ready(case)
    refs = face_refs(case)
    w.provider.answers = [(ref, similarity) for ref in (refs if both else refs[:1])]
    body = w.search(token).json()
    assert body["status"] == "completed"
    return token, body


def test_strong_face_match_is_shown_at_once_without_staff_review(shown):
    w = shown
    c = w.cases[0]
    token, body = matched(w, c)
    assert body["photoIds"] == [str(c.photo)]
    assert photos(w, token) == [str(c.photo)]
    decision = admin(
        "SELECT decision FROM marathon.current_photo_registration_matches WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert decision == [("candidate",)]  # no staff review happened
    assert photos(w, token) == purchasable_photos(w, c)


def test_photo_matched_by_several_faces_is_listed_once(shown):
    w = shown
    c = w.cases[0]
    token, body = matched(w, c, both=True)
    assert body["matchCount"] == 1
    assert photos(w, token) == [str(c.photo)]


def test_weak_match_and_no_search_show_nothing(shown):
    w = shown
    c = w.cases[0]
    token = w.ready(c)
    assert photos(w, token) == []
    w.provider.answers = [(face_refs(c)[0], Decimal("60.00"))]
    w.search(token)
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_staff_rejection_hides_a_face_matched_photo(shown):
    w = shown
    c = w.cases[0]
    token, _ = matched(w, c)
    admin(
        "UPDATE marathon.photo_registration_matches SET decision='rejected' "
        "WHERE registration_id=%s",
        (w.registrations[c],),
    )
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_withdrawing_face_search_consent_removes_face_matched_photos(shown):
    w = shown
    c = w.cases[0]
    token, _ = matched(w, c)
    assert photos(w, token) == [str(c.photo)]
    assert w.consent(token, "face_search", action="withdrawn").status_code == 201
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_unpublished_photo_is_not_shown(shown):
    w = shown
    c = w.cases[0]
    token, _ = matched(w, c)
    admin("UPDATE marathon.photos SET publication_status='hidden' WHERE id=%s", (c.photo,))
    assert photos(w, token) == [] == purchasable_photos(w, c)


def test_each_runner_sees_only_their_own_face_matched_photos(shown):
    w = shown
    c, other, foreign = w.cases
    # Another runner of the same event, registered before any search: a roster insert
    # bumps the event's match revision, so adding it later would hide every match.
    neighbour = uuid4()
    admin(
        """INSERT INTO marathon.registrations
        (id,organization_id,event_id,bib_number,email_normalized)
        VALUES (%s,%s,%s,'0043',%s)""",
        (neighbour, c.organization, c.event, uuid4().hex + "@example.invalid"),
    )
    tokens = {case: matched(w, case)[0] for case in (c, other, foreign)}
    for case, token in tokens.items():
        # Each runner (another event, another tenant) sees exactly their own photo.
        assert photos(w, token) == [str(case.photo)] == purchasable_photos(w, case)
    assert photos(w, w.session(c, neighbour)) == []
    assert purchasable_photos(w, c, neighbour) == []
    assert photos(w, tokens[c]) == [str(c.photo)]  # still visible to its own runner
