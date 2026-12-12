"""P4-012: bib matches read on a person are shown without staff review.

Synthetic DetectText and DetectLabels, real restricted PostgreSQL, no AWS HTTP. The worker
records, for each detection, whether its text lies on a detected person; a bib candidate is
purchasable (marathon.photo_purchasable, migration 0034) only from a detection on a person.
Numbers on banners and other background text, photos with no person, and photos whose person
detection failed keep waiting for staff. The gallery side is in
test_bib_auto_show_gallery_p4_012.py.
"""

import logging

import pytest
from test_bib_ocr import (  # noqa: F401
    SyntheticRekognition,
    _preview_case,
    _worker_database,
    _workflow,
    detection,
    no_live_aws,
    ocr_case,
    process,
    results,
    runner,
)
from test_upload_workflow import sql

from marathon_api.worker.recognition import (
    Box,
    RecognitionError,
    RekognitionRecognition,
    on_person,
    parse_detections,
    parse_people,
)

# The synthetic detection's text box is Left 0.1, Top 0.2, Width 0.3, Height 0.1: centre
# (0.25, 0.25).
RUNNER = dict(Left=0.0, Top=0.0, Width=0.5, Height=0.9)
ELSEWHERE = dict(Left=0.6, Top=0.0, Width=0.3, Height=0.9)


def labels(*boxes, name="Person", confidence=99.0):
    instances = [dict(BoundingBox=b, Confidence=confidence) for b in boxes]
    return dict(Labels=[dict(Name=name, Confidence=99.0, Instances=instances)])


class PeopleRekognition(SyntheticRekognition):
    def __init__(self, values=None, people=None):
        super().__init__(values)
        self.labels = people if people is not None else labels(RUNNER)
        self.label_calls = []
        self.label_failure = False

    def detect_labels(self, **params):
        with self.lock:
            self.label_calls.append(params)
        if self.label_failure:
            raise RuntimeError("synthetic-private-provider-diagnostics")
        return self.labels


@pytest.fixture
def auto_case(request):
    w = request.getfixturevalue("ocr_case")
    sdk = PeopleRekognition([detection()])
    w["ocr_sdk"] = sdk
    w["ocr"].recognition = RekognitionRecognition(sdk)
    sql(
        "UPDATE marathon.photos SET publication_status='published', published_at=now() WHERE id=%s",
        (w["photo"],),
    )
    yield w


def placements(w):
    return sql(
        """SELECT detected_bib_id, on_person FROM marathon.detected_bib_placements
        WHERE photo_id=%s ORDER BY detected_bib_id""",
        (w["photo"],),
    )


def purchasable(w, registration):
    [(value,)] = sql(
        "SELECT marathon.photo_purchasable(%s,%s,%s,%s)",
        (w["org"], w["event"], registration, w["photo"]),
    )
    return value


# ---------------------------------------------------------------------------------------
# Adapter and geometry


def test_adapter_asks_only_for_person_labels():
    sdk = PeopleRekognition()
    people = RekognitionRecognition(sdk).people(b"synthetic-image")
    assert sdk.label_calls == [
        {
            "Image": {"Bytes": b"synthetic-image"},
            "Features": ["GENERAL_LABELS"],
            "Settings": {"GeneralLabels": {"LabelInclusionFilters": ["Person"]}},
        }
    ]
    assert people == (Box(0.0, 0.0, 0.5, 0.9),)


def test_other_labels_are_ignored_and_bad_output_fails_closed():
    assert parse_people(labels(RUNNER, name="Banner")) == ()
    assert parse_people({"Labels": []}) == ()
    for bad in (
        {},
        {"Labels": "x"},
        labels(dict(Left=0.1, Top=0.1, Width=-1, Height=0.1)),
        labels(dict(Left=float("nan"), Top=0.1, Width=0.1, Height=0.1)),
        labels(dict(Left=0.1, Top=0.1, Width=0.1)),
        labels(*[RUNNER] * 101),
        labels(dict(Left=-5.0, Top=0.0, Width=20.0, Height=1.0)),  # anomalous: refused
        labels(dict(Left=0.5, Top=0.5, Width=0.7, Height=0.3)),
        {"Labels": [{"Name": "Person", "Instances": [{"BoundingBox": RUNNER}]}]},
    ):
        with pytest.raises(RecognitionError):
            parse_people(bad)


def test_provider_failure_is_redacted(caplog):
    sdk = PeopleRekognition()
    sdk.label_failure = True
    with pytest.raises(RecognitionError) as raised:
        RekognitionRecognition(sdk).people(b"synthetic-image")
    assert raised.value.__cause__ is None and raised.value.__context__ is None
    assert "synthetic-private" not in caplog.text


def text_at(left, top, width, height):
    item = detection()
    item["Geometry"]["BoundingBox"] = dict(Left=left, Top=top, Width=width, Height=height)
    [text] = parse_detections({"TextDetections": [item]})
    return text


def test_text_is_on_a_person_only_when_worn_on_their_torso():
    person = (Box(0.0, 0.0, 0.5, 0.9),)
    [text] = parse_detections({"TextDetections": [detection()]})
    assert on_person(text, person)
    assert not on_person(text, (Box(0.6, 0.0, 0.3, 0.9),))
    assert not on_person(text, ())
    # Centre on the person but reaching past the box: background text behind them.
    assert not on_person(text, (Box(0.2, 0.0, 0.5, 0.9),))
    assert not on_person(text_at(0.3, 0.3, 0.4, 0.05), person)
    # By the head or the feet, not the torso.
    assert not on_person(text_at(0.1, 0.01, 0.2, 0.05), person)
    assert not on_person(text_at(0.1, 0.83, 0.2, 0.05), person)
    # Too large for a bib on this person: a banner they stand in front of.
    assert not on_person(text_at(0.05, 0.2, 0.4, 0.4), person)
    assert not on_person(text_at(0.01, 0.4, 0.48, 0.05), person)


def test_unconfident_people_are_ignored():
    assert parse_people(labels(RUNNER, confidence=79.9)) == ()
    assert parse_people(labels(RUNNER, confidence=80.0)) == (Box(0.0, 0.0, 0.5, 0.9),)
    # An odd box below the floor is ignored rather than refusing the whole response.
    odd = dict(Left=-5.0, Top=0.0, Width=20.0, Height=1.0)
    response = labels(RUNNER)
    response["Labels"][0]["Instances"].append(dict(BoundingBox=odd, Confidence=50.0))
    assert parse_people(response) == (Box(0.0, 0.0, 0.5, 0.9),)


# ---------------------------------------------------------------------------------------
# Worker and photo_purchasable


def test_bib_on_a_person_is_purchasable_without_staff_review(auto_case):
    w = auto_case
    registration = runner(w)
    assert process(w).state == "completed"
    [(_, on)] = placements(w)
    assert on is True
    [match] = results(w)
    assert match[1:3] == (registration, "candidate")  # nobody reviewed it
    assert purchasable(w, registration)
    assert len(w["ocr_sdk"].label_calls) == 1


def test_banner_number_off_any_person_waits_for_staff(auto_case):
    w = auto_case
    w["ocr_sdk"].labels = labels(ELSEWHERE)
    registration = runner(w)
    assert process(w).state == "completed"
    assert [on for _, on in placements(w)] == [False]
    assert results(w)[0][1:3] == (registration, "candidate")
    assert not purchasable(w, registration)


def test_runners_own_read_outranks_a_more_confident_banner_read(auto_case):
    """The same number on a banner (higher OCR confidence) and on the runner: the read on the
    runner is the match's evidence, so the photo is shown."""
    w = auto_case
    banner = detection(identifier=1, confidence=99.9)
    banner["Geometry"]["BoundingBox"] = dict(Left=0.62, Top=0.05, Width=0.3, Height=0.1)
    worn = detection(identifier=2, confidence=90.0)
    w["ocr_sdk"].response["TextDetections"] = [banner, worn]
    w["ocr_sdk"].labels = labels(RUNNER)
    registration = runner(w)
    assert process(w).state == "completed"
    assert sorted(on for _, on in placements(w)) == [False, True]
    [match] = results(w)
    [(on,)] = sql(
        "SELECT on_person FROM marathon.detected_bib_placements WHERE detected_bib_id=%s",
        (match[3],),
    )
    assert on is True and purchasable(w, registration)


def test_anomalous_person_box_waits_for_staff(auto_case):
    """A confident person box far outside the image is refused: no placements, so the
    photo's bib matches wait for staff."""
    w = auto_case
    w["ocr_sdk"].labels = labels(RUNNER, dict(Left=-5.0, Top=0.0, Width=20.0, Height=1.0))
    registration = runner(w)
    assert process(w).state == "completed"
    assert placements(w) == [] and not purchasable(w, registration)


def correct(w, bib):
    sql(
        """UPDATE marathon.detected_bibs SET corrected_bib_number=%s,
        corrected_by_membership_id=%s, corrected_at=now(), correction_reason='synthetic'
        WHERE photo_id=%s""",
        (bib, w["members"]["owner"], w["photo"]),
    )


def rematched(w, version=2):
    from marathon_api.worker.bib_ocr import rematch_photo

    with w["db"].tenant(w["org"]) as session:
        message = rematch_photo(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            processing_version=version,
        )
    assert process(w, message).state == "completed"


def test_corrected_bib_on_a_person_shows_to_the_corrected_runner_at_once(auto_case):
    """Owner decision 12 Dec 2026: staff correcting a misread bib that was on a person show
    the photo to the runner it now names, without a separate approval; the first runner
    no longer sees it."""
    w = auto_case
    first, second = runner(w, "0001"), runner(w, "0002")
    assert process(w).state == "completed"
    assert purchasable(w, first) and not purchasable(w, second)
    correct(w, "0002")
    rematched(w)
    assert not purchasable(w, first) and purchasable(w, second)


def test_corrected_banner_read_still_waits_for_staff(auto_case):
    w = auto_case
    w["ocr_sdk"].labels = labels(ELSEWHERE)
    runner(w, "0001")
    second = runner(w, "0002")
    assert process(w).state == "completed"
    correct(w, "0002")
    rematched(w)
    assert (second, "candidate") in [r[1:3] for r in results(w)]  # matched, but waits
    assert not purchasable(w, second)


def test_photo_with_no_person_waits_for_staff(auto_case):
    w = auto_case
    w["ocr_sdk"].labels = {"Labels": []}
    registration = runner(w)
    assert process(w).state == "completed"
    assert [on for _, on in placements(w)] == [False]
    assert not purchasable(w, registration)


def test_failed_person_detection_records_ocr_but_waits_for_staff(auto_case, caplog):
    w = auto_case
    w["ocr_sdk"].label_failure = True
    registration = runner(w)
    with caplog.at_level(logging.WARNING):
        assert process(w).state == "completed"
    assert placements(w) == []
    assert results(w)[0][1:3] == (registration, "candidate")
    assert not purchasable(w, registration)
    assert "bib_person_detection_unavailable" in caplog.text
    assert "synthetic-private" not in caplog.text


def test_no_text_means_no_person_detection_call(auto_case):
    w = auto_case
    w["ocr_sdk"].response["TextDetections"] = []
    assert process(w).state == "completed"
    assert w["ocr_sdk"].label_calls == [] and placements(w) == []


def test_staff_approval_and_rejection_still_decide(auto_case):
    w = auto_case
    w["ocr_sdk"].labels = labels(ELSEWHERE)
    registration = runner(w)
    assert process(w).state == "completed"
    [match] = results(w)
    member = w["members"]["owner"]
    sql(
        """UPDATE marathon.photo_registration_matches SET decision='approved',
        reviewed_by_membership_id=%s, reviewed_at=now() WHERE id=%s""",
        (member, match[0]),
    )
    assert purchasable(w, registration)  # staff can still approve a banner-read candidate
    sql(
        "UPDATE marathon.photo_registration_matches SET decision='rejected' WHERE id=%s",
        (match[0],),
    )
    assert not purchasable(w, registration)


def test_staff_rejection_hides_a_bib_read_on_a_person(auto_case):
    w = auto_case
    registration = runner(w)
    assert process(w).state == "completed"
    [match] = results(w)
    assert purchasable(w, registration)
    sql(
        """UPDATE marathon.photo_registration_matches SET decision='rejected',
        reviewed_by_membership_id=%s, reviewed_at=now() WHERE id=%s""",
        (w["members"]["owner"], match[0]),
    )
    assert not purchasable(w, registration)


def test_unpublished_photo_is_not_purchasable(auto_case):
    w = auto_case
    registration = runner(w)
    assert process(w).state == "completed"
    sql(
        "UPDATE marathon.photos SET publication_status='hidden', published_at=NULL WHERE id=%s",
        (w["photo"],),
    )
    assert not purchasable(w, registration)


def test_runner_added_after_ocr_is_matched_from_the_stored_placement(auto_case):
    """A roster change rematches from the stored snapshot: no new provider call, and the
    placement recorded with the detection still decides."""
    w = auto_case
    assert process(w).state == "completed" and results(w) == []
    registration = runner(w)
    with w["db"].tenant(w["org"]) as session:
        from marathon_api.worker.bib_ocr import rematch_photo

        message = rematch_photo(
            session,
            organization_id=w["org"],
            event_id=w["event"],
            photo_id=w["photo"],
            processing_version=2,
        )
    assert process(w, message).state == "completed"
    assert results(w)[0][1:3] == (registration, "candidate")
    assert purchasable(w, registration)
    assert len(w["ocr_sdk"].calls) == 1 and len(w["ocr_sdk"].label_calls) == 1


def test_withdrawn_runner_is_not_purchasable(auto_case):
    w = auto_case
    registration = runner(w)
    assert process(w).state == "completed"
    assert purchasable(w, registration)
    sql("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (registration,))
    with w["db"].tenant(w["org"]) as session:
        from sqlalchemy import text

        session.execute(
            text("SELECT marathon.refresh_photo_match_validity(:e,:p)"),
            {"e": w["event"], "p": w["photo"]},
        )
    assert not purchasable(w, registration)


def test_placements_are_insert_only_for_the_worker_and_read_only_for_the_api(auto_case):
    w = auto_case
    runner(w)
    assert process(w).state == "completed"
    [(detected, _)] = placements(w)
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError):
        with w["db"].tenant(w["org"]) as session:
            session.execute(text("UPDATE marathon.detected_bib_placements SET on_person=true"))
    [(update, delete, insert)] = sql(
        """SELECT has_table_privilege('marathon_app_role','marathon.detected_bib_placements',
        'UPDATE'), has_table_privilege('marathon_app_role','marathon.detected_bib_placements',
        'DELETE'), has_table_privilege('marathon_app_role','marathon.detected_bib_placements',
        'INSERT')"""
    )
    assert (update, delete, insert) == (False, False, False)
    assert detected is not None
