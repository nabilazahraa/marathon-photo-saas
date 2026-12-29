"""P6-054: a paid photo stays downloadable until the gallery closes (migration 0037).

Real restricted PostgreSQL, synthetic faces and bibs, no AWS. Covers photos bought singly and
through the all-photos package while a roster change waits for its re-check, while selfie search
is paused and after face data is due for deletion; and what still stops a download: withdrawn
face consent, a rejected match, a refund, a closed gallery, a photo taken down, a banner number
waiting for staff, another runner, and everything that is not paid for.
"""

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_bib_ocr import no_live_aws as _no_live_aws  # noqa: F401
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_ocr import runner, sql
from test_bib_rematching import contribute_face, drain
from test_entitlements import bought, download
from test_entitlements import ent_case as _ent_case  # noqa: F401
from test_orders import PACKAGE, _as_app, manual_entitlement, participant, session_for
from test_orders import orders_case as _orders_case  # noqa: F401
from test_payment_webhooks import pay_case as _pay_case  # noqa: F401
from test_previews import preview_case as _preview_case  # noqa: F401
from test_upload_workflow import call
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers.privacy_staff import ATTESTATION_VERSION
from marathon_api.worker.pipeline import PipelineWorker
from marathon_api.worker.queue import LocalQueue

KINDS = [None, [PACKAGE]]  # one photo, the all-photos package


@pytest.fixture
def paid(request):
    w = request.getfixturevalue("_ent_case")
    queue = LocalQueue(environment="test")
    w["client"].app.state.context = replace(w["client"].app.state.context, queue=queue)
    w["sweeper"] = PipelineWorker(w["db"], {"bib_ocr": w["ocr"]}, queue, lambda o, e: None)
    yield w
    for table in ("event_face_attestations", "event_ai_configs"):
        sql(f"DELETE FROM marathon.{table} WHERE organization_id=%s", (w["org"],))


def face_settings(w, indexing, search, version=None):
    body = {"indexingEnabled": indexing, "searchEnabled": search, "attestationVersion": version}
    response = call(w, "PUT", "face-settings", actor="owner", body=body)
    assert response.status_code == 200, response.text


def edit_roster(w):
    body = {"bibNumber": "0777", "email": f"{uuid4().hex}@example.invalid", "status": "active"}
    response = call(w, "POST", "registrations", actor="owner", body=body)
    assert response.status_code == 201, response.text


def consent(w, registration, kind, action="granted"):
    return sql(
        """INSERT INTO marathon.participant_consent_events(organization_id,event_id,
           registration_id,consent_kind,action,policy_version)
           VALUES (%s,%s,%s,%s,%s,'synthetic-v1') RETURNING id""",
        (w["org"], w["event"], registration, kind, action),
    )[0][0]


def found_by_face(w):
    """A runner whose bib is not in the photo: only a face match can show it to them."""
    face_settings(w, True, True, ATTESTATION_VERSION)
    ali = runner(w, "0002")
    drain(w)
    enrollment_consent = consent(w, ali, "face_enrollment")
    consent(w, ali, "face_search")
    enrollment, face = uuid4(), uuid4()
    sql(
        """INSERT INTO marathon.face_enrollments(id,organization_id,event_id,registration_id,
           consent_event_id,binding_method) VALUES (%s,%s,%s,%s,%s,'verified_selfie')""",
        (enrollment, w["org"], w["event"], ali, enrollment_consent),
    )
    sql(
        "UPDATE marathon.face_enrollments SET status='active', provider_face_reference=%s "
        "WHERE id=%s",
        (str(uuid4()), enrollment),
    )
    sql(
        "INSERT INTO marathon.detected_faces(id,organization_id,event_id,photo_id) "
        "VALUES (%s,%s,%s,%s)",
        (face, w["org"], w["event"], w["photo"]),
    )
    contribute_face(w, ali, face, enrollment)
    return ali, session_for(w, ali)


def purchasable(w, registration):
    return sql(
        "SELECT marathon.photo_purchasable(%s,%s,%s,%s)",
        (w["org"], w["event"], registration, w["photo"]),
    )[0][0]


def package_photos(w, token):
    response = participant(w, "GET", "entitlements", token)
    assert response.status_code == 200, response.text
    return response.json()["packagePhotoIds"]


@pytest.mark.parametrize("items", KINDS)
@pytest.mark.parametrize("change", ["none", "pause", "delete_face_data"])
def test_paid_face_photo_survives_roster_edits_and_search_settings(paid, change, items):
    w = paid
    ali, token = found_by_face(w)
    bought(w, items, token)
    assert download(w, token).status_code == 200
    assert package_photos(w, token) == []  # the gallery shows it, so it is not listed twice
    if change == "pause":
        face_settings(w, True, False)
    elif change == "delete_face_data":
        face_settings(w, False, False)
        with w["db"].tenant(w["org"]) as session:
            assert session.scalar(
                text("SELECT marathon.request_face_data_deletion(:e)"), {"e": w["event"]}
            )
    edit_roster(w)
    assert not purchasable(w, ali)
    assert download(w, token).status_code == 200
    kept = [str(w["photo"])] if items else []
    assert package_photos(w, token) == kept
    drain(w)
    assert purchasable(w, ali) is (change == "none")
    assert download(w, token).status_code == 200
    assert package_photos(w, token) == ([] if change == "none" else kept)


@pytest.mark.parametrize("items", KINDS)
def test_paid_bib_photo_survives_a_roster_edit(paid, items):
    w = paid
    drain(w)
    _, _, token = bought(w, items)
    edit_roster(w)
    assert not purchasable(w, w["runner"])
    assert download(w, token).status_code == 200
    drain(w)
    assert download(w, token).status_code == 200


@pytest.mark.parametrize("items", KINDS)
@pytest.mark.parametrize("kind", ["face_enrollment", "face_search"])
def test_withdrawn_face_consent_still_stops_a_face_only_photo(paid, kind, items):
    """Unchanged behaviour. Keeping these needs the project owner's biometric_policy decision."""
    w = paid
    ali, token = found_by_face(w)
    bought(w, items, token)
    consent(w, ali, kind, "withdrawn")
    assert download(w, token).status_code == 404
    edit_roster(w)
    drain(w)
    assert download(w, token).status_code == 404
    assert package_photos(w, token) == []
    # A later new consent does not revive the enrollment made under the withdrawn one.
    consent(w, ali, kind, "granted")
    assert download(w, token).status_code == 404


@pytest.mark.parametrize("items", KINDS)
def test_rejected_match_stops_a_paid_photo_during_a_recheck(paid, items):
    w = paid
    ali, token = found_by_face(w)
    bought(w, items, token)
    edit_roster(w)
    assert download(w, token).status_code == 200
    sql(
        """UPDATE marathon.photo_registration_matches SET decision='rejected'
           WHERE registration_id=%s AND photo_id=%s""",
        (ali, w["photo"]),
    )
    assert download(w, token).status_code == 404
    assert package_photos(w, token) == []


@pytest.mark.parametrize("items", KINDS)
@pytest.mark.parametrize(
    ("stop", "status"),
    [
        ("UPDATE marathon.download_entitlements SET revoked_at=now() WHERE event_id=%(e)s", 404),
        # Closing the gallery ends the runner's session as well.
        ("UPDATE marathon.events SET status='archived' WHERE id=%(e)s", 401),
        ("UPDATE marathon.photos SET publication_status='hidden' WHERE id=%(p)s", 404),
    ],
    ids=["refunded", "gallery_closed", "photo_taken_down"],
)
def test_other_stops_still_apply_during_a_recheck(paid, stop, status, items):
    w = paid
    ali, token = found_by_face(w)
    bought(w, items, token)
    edit_roster(w)
    assert download(w, token).status_code == 200
    assert downloadable(w, ali, ali)
    sql(stop, {"e": w["event"], "p": w["photo"]})
    assert not downloadable(w, ali, ali)
    assert download(w, token).status_code == status


def test_unpaid_free_and_foreign_requests_keep_the_old_rule(paid):
    w = paid
    ali, token = found_by_face(w)
    assert download(w, token).status_code == 404  # visible, not paid
    manual_entitlement(w, ali, w["photo"])
    assert download(w, token).status_code == 200
    edit_roster(w)
    assert download(w, token).status_code == 404  # a manual grant is not a purchase


def downloadable(w, registration, owner):
    """The rule, asked directly for a registration with the entitlement bought by `owner`."""
    return sql(
        """SELECT marathon.photo_downloadable(%s,%s,%s,%s,id)
           FROM marathon.download_entitlements WHERE registration_id=%s""",
        (w["org"], w["event"], registration, w["photo"], owner),
    )[0][0]


def test_a_purchase_covers_only_its_own_runners_matches(paid):
    w = paid
    ali, token = found_by_face(w)
    other = runner(w, "0003")
    drain(w)
    bought(w, [PACKAGE], token)
    assert downloadable(w, ali, ali)
    assert not downloadable(w, other, ali)
    # A purchase held by a runner with no match in the photo reaches nothing.
    manual_entitlement(w, other)
    assert not downloadable(w, other, other)
    assert not downloadable(w, ali, other)
    assert download(w, session_for(w, other)).status_code == 404


def test_package_never_releases_a_number_waiting_for_staff_or_no_longer_theirs(paid):
    """A single purchase of the same photo is kept; the package covers only what is shown."""
    w = paid
    drain(w)
    mine = (w["runner"], w["photo"])
    assert sql(
        """SELECT e.source_kind FROM marathon.photo_match_evidence e
           WHERE e.registration_id=%s AND e.photo_id=%s""",
        mine,
    ) == [("bib",)]
    bought(w, [PACKAGE])
    sql("DELETE FROM marathon.detected_bib_placements WHERE photo_id=%s", (w["photo"],))
    sql(
        """UPDATE marathon.photo_registration_matches SET decision='candidate',
           reviewed_by_membership_id=NULL, reviewed_at=NULL
           WHERE registration_id=%s AND photo_id=%s""",
        mine,
    )
    token = session_for(w, w["runner"])
    assert download(w, token).status_code == 404 and package_photos(w, token) == []
    sql(
        """INSERT INTO marathon.detected_bib_placements
           (organization_id,event_id,photo_id,detected_bib_id,on_person)
           SELECT organization_id,event_id,photo_id,id,true FROM marathon.detected_bibs
           WHERE photo_id=%s""",
        (w["photo"],),
    )
    edit_roster(w)
    assert not purchasable(w, w["runner"])
    assert download(w, token).status_code == 200
    assert package_photos(w, token) == [str(w["photo"])]
    sql("UPDATE marathon.registrations SET bib_number='0555' WHERE id=%s", (w["runner"],))
    assert download(w, token).status_code == 404 and package_photos(w, token) == []
    drain(w)
    assert download(w, token).status_code == 404


def test_a_single_purchase_survives_a_later_bib_correction(paid):
    w = paid
    drain(w)
    _, _, token = bought(w)
    sql("UPDATE marathon.registrations SET bib_number='0555' WHERE id=%s", (w["runner"],))
    drain(w)
    assert not purchasable(w, w["runner"])
    assert download(w, token).status_code == 200


def test_database_guard_applies_the_same_rule(paid):
    w = paid
    ali, token = found_by_face(w)
    bought(w, None, token)
    edit_roster(w)
    [(entitlement,)] = sql(
        "SELECT id FROM marathon.download_entitlements WHERE registration_id=%s", (ali,)
    )
    insert = """INSERT INTO marathon.download_events(organization_id,event_id,registration_id,
        photo_id,entitlement_id,signed_url_expires_at)
        VALUES (:o,:e,:r,:p,:d,now() + interval '2 minutes')"""
    values = {"o": w["org"], "e": w["event"], "r": ali, "p": w["photo"], "d": entitlement}
    _as_app(w, insert, values)
    consent(w, ali, "face_search", "withdrawn")
    with pytest.raises(DBAPIError, match="download requires current entitlement"):
        _as_app(w, insert, values)
