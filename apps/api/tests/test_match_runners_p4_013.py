"""P4-013: match review grouped by runner.

Synthetic DetectText and DetectLabels, real restricted PostgreSQL, no AWS HTTP. One photo
shows three roster bibs: one read on the runner (shown at once, P4-012) and two read off any
person (waiting for staff). The runner list orders numeric bibs by number, counts what waits
for staff, what the runner sees and what was rejected, and pages; each match says whether it
is shown without staff review and whether the runner can buy it now.
"""

import pytest
from test_bib_auto_show_p4_012 import RUNNER, PeopleRekognition, labels
from test_bib_ocr import (  # noqa: F401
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
from test_bib_ocr import ocr_case as _ocr_case  # noqa: F401
from test_bib_rematching import drain
from test_bib_rematching import rematch_case as _rematch_case  # noqa: F401
from test_upload_workflow import call, sql

from marathon_api.routers.participant_gallery import NOT_ME_REASON
from marathon_api.worker.recognition import RekognitionRecognition


def read(value, identifier, left, top):
    """A detection of `value` with its text box at (left, top)."""
    item = detection(value, identifier)
    item["Geometry"]["BoundingBox"] = dict(Left=left, Top=top, Width=0.1, Height=0.05)
    item["Geometry"]["Polygon"] = [dict(X=left, Y=top)]
    return item


@pytest.fixture
def runners_case(request):
    w = request.getfixturevalue("_rematch_case")
    # "12" is worn by the runner in RUNNER (Left 0-0.5); "7" and "0010" are elsewhere.
    sdk = PeopleRekognition(
        [read("12", 1, 0.15, 0.3), read("7", 2, 0.7, 0.2), read("0010", 3, 0.7, 0.6)],
        labels(RUNNER),
    )
    w["ocr_sdk"] = sdk
    w["ocr"].recognition = RekognitionRecognition(sdk)
    sql(
        "UPDATE marathon.photos SET publication_status='published', published_at=now() WHERE id=%s",
        (w["photo"],),
    )
    w["r12"] = runner(w, "12")
    w["r7"] = runner(w, "7")
    w["r10"] = runner(w, "0010")
    w["unmatched"] = runner(w, "0005")
    assert process(w).state == "completed"
    w["matches"] = {row[1]: row[0] for row in results(w)}
    assert set(w["matches"]) == {w["r12"], w["r7"], w["r10"]}
    yield w


def runners(w, actor="owner", **query):
    suffix = "match-runners"
    if query:
        suffix += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return call(w, "GET", suffix, actor=actor)


def summary(page):
    return [
        (
            r["bibNumber"],
            r["photos"],
            r["waiting"],
            r["shown"],
            r["rejected"],
            r["hiddenByRunner"],
            r["outdated"],
            r["noLongerMatching"],
        )
        for r in page["items"]
    ]


def listing(w):
    items = call(w, "GET", "matches", actor="owner").json()["items"]
    return {item["registrationId"]: item for item in items}


def decide(w, registration, action, decision="candidate"):
    token = listing(w)[str(registration)]["reviewToken"]
    response = call(
        w,
        "POST",
        f"matches/{w['matches'][registration]}/{action}",
        actor="owner",
        body={"expectedDecision": decision, "reason": "Human inspection", "reviewToken": token},
    )
    assert response.status_code == 200, response.text


def test_runners_in_bib_number_order_with_what_waits_for_staff(runners_case):
    w = runners_case
    response = runners(w)
    assert response.status_code == 200
    page = response.json()
    # 7 before 0010 before 12: by number, leading zeros ignored. 0005 has no matches.
    assert summary(page) == [
        ("7", 1, 1, 0, 0, 0, 0, 0),
        ("0010", 1, 1, 0, 0, 0, 0, 0),
        ("12", 1, 0, 1, 0, 0, 0, 0),
    ]
    assert (page["total"], page["runnersWithMatches"], page["outdatedMatches"]) == (3, 3, 0)
    assert (page["waitingRunners"], page["waitingMatches"]) == (2, 2)
    assert all(r["samplePhotoIds"] == [str(w["photo"])] for r in page["items"])
    assert {r["registrationStatus"] for r in page["items"]} == {"active"}
    assert page["items"][0]["registrationId"] == str(w["r7"])
    assert page["items"][0]["displayName"] is None

    waiting = runners(w, waiting="true").json()
    assert [r["bibNumber"] for r in waiting["items"]] == ["7", "0010"]
    assert waiting["total"] == 2 and waiting["waitingMatches"] == 2

    one = runners(w, registrationId=w["r12"]).json()
    assert summary(one) == [("12", 1, 0, 1, 0, 0, 0, 0)] and one["total"] == 1
    # The event-wide totals do not depend on the filter.
    assert (one["runnersWithMatches"], one["waitingMatches"]) == (3, 2)
    both = runners(w, waiting="true", registrationId=w["r12"]).json()
    assert both["items"] == [] and both["total"] == 0 and both["waitingMatches"] == 2
    assert runners(w, registrationId=w["unmatched"]).json()["items"] == []


def test_each_match_says_whether_it_is_shown_without_review(runners_case):
    w = runners_case
    items = listing(w)
    shown, banner = items[str(w["r12"])], items[str(w["r7"])]
    assert shown["decision"] == banner["decision"] == "candidate"
    assert shown["shownWithoutReview"] and shown["currentEligibility"]
    assert not banner["shownWithoutReview"] and not banner["currentEligibility"]
    # Unpublishing the photo keeps the review state but the runner can no longer buy it.
    sql("UPDATE marathon.photos SET publication_status='hidden' WHERE id=%s", (w["photo"],))
    shown = listing(w)[str(w["r12"])]
    assert shown["shownWithoutReview"] and not shown["currentEligibility"]


def test_decisions_move_runners_between_counts(runners_case):
    w = runners_case
    decide(w, w["r7"], "approve")
    decide(w, w["r12"], "reject")
    # The runner's own "This isn't me" (P4-011), as the participant route records it.
    sql(
        """UPDATE marathon.photo_registration_matches SET decision='rejected',
        reviewed_by_membership_id=NULL, reviewed_at=NULL, review_reason=%s WHERE id=%s""",
        (NOT_ME_REASON, w["matches"][w["r10"]]),
    )
    page = runners(w).json()
    assert summary(page) == [
        ("7", 1, 0, 1, 0, 0, 0, 0),
        ("0010", 1, 0, 0, 0, 1, 0, 0),
        ("12", 1, 0, 0, 1, 0, 0, 0),
    ]
    assert listing(w)[str(w["r10"])]["hiddenByRunner"]
    assert not listing(w)[str(w["r12"])]["hiddenByRunner"]
    assert (page["waitingRunners"], page["waitingMatches"]) == (0, 0)
    assert runners(w, waiting="true").json()["items"] == []
    items = listing(w)
    assert items[str(w["r7"])]["currentEligibility"]
    assert not items[str(w["r7"])]["shownWithoutReview"]  # approved, not a candidate
    assert not items[str(w["r12"])]["shownWithoutReview"]


def test_automatic_rejection_is_not_the_runners(runners_case):
    """Schema v0.2 triggers reject without a reviewer when face consent is withdrawn or the
    registration stops being active; those count as rejected, not hidden by the runner."""
    w = runners_case
    sql(
        """UPDATE marathon.photo_registration_matches SET decision='rejected',
        reviewed_by_membership_id=NULL, reviewed_at=NULL,
        review_reason='face consent withdrawn' WHERE id=%s""",
        (w["matches"][w["r12"]],),
    )
    items = {r["bibNumber"]: r for r in runners(w).json()["items"]}
    assert (items["12"]["rejected"], items["12"]["hiddenByRunner"]) == (1, 0)
    assert not listing(w)[str(w["r12"])]["hiddenByRunner"]


def test_roster_change_marks_matches_out_of_date_until_rechecked(runners_case):
    """A roster edit bumps the event's bib revision: until the worker re-checks, every match is
    out of date, nothing counts as waiting and the page can say a re-check is running."""
    w = runners_case
    sql("UPDATE marathon.registrations SET bib_number='0099' WHERE id=%s", (w["unmatched"],))
    page = runners(w).json()
    assert summary(page) == [
        ("7", 1, 0, 0, 0, 0, 1, 0),
        ("0010", 1, 0, 0, 0, 0, 1, 0),
        ("12", 1, 0, 0, 0, 0, 1, 0),
    ]
    assert (page["waitingMatches"], page["outdatedMatches"]) == (0, 3)
    items = listing(w)
    assert all(item["outdated"] for item in items.values())
    assert not any(item["shownWithoutReview"] for item in items.values())


def test_finished_recheck_says_no_longer_matching_and_clears_the_banner(runners_case):
    """After the re-check, a match whose bib left the photo stays inactive at the current
    revision: it counts as no longer matching, not as a re-check still running."""
    w = runners_case
    sql("UPDATE marathon.registrations SET bib_number='0077' WHERE id=%s", (w["r7"],))
    drain(w)
    page = runners(w).json()
    assert summary(page) == [
        ("0010", 1, 1, 0, 0, 0, 0, 0),
        ("12", 1, 0, 1, 0, 0, 0, 0),
        ("0077", 1, 0, 0, 0, 0, 0, 1),
    ]
    assert (page["outdatedMatches"], page["waitingMatches"]) == (0, 1)
    moved = listing(w)[str(w["r7"])]
    assert not moved["isActive"] and not moved["outdated"]


def test_paging_reports_the_size_of_the_view(runners_case):
    w = runners_case
    second = runners(w, limit=1, offset=1).json()
    assert [r["bibNumber"] for r in second["items"]] == ["0010"]
    assert (second["total"], second["limit"], second["offset"]) == (3, 1, 1)
    past = runners(w, limit=2, offset=5).json()
    assert past["items"] == [] and past["total"] == 3
    assert (past["runnersWithMatches"], past["waitingMatches"]) == (3, 2)
    past_waiting = runners(w, waiting="true", offset=5).json()
    assert past_waiting["items"] == [] and past_waiting["total"] == 2
    for bad in ({"limit": 0}, {"limit": 51}, {"offset": -1}, {"offset": 100001}):
        assert runners(w, **bad).status_code == 422
    assert runners(w, registrationId="not-a-uuid").status_code == 422


def test_withdrawn_runner_still_listed_with_status(runners_case):
    w = runners_case
    sql("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (w["r7"],))
    items = {r["bibNumber"]: r for r in runners(w).json()["items"]}
    assert items["7"]["registrationStatus"] == "withdrawn"


@pytest.mark.parametrize("actor", ["photo", "second", "billing", "viewer", "foreign"])
def test_runner_list_is_owner_admin_review_only(runners_case, actor):
    assert runners(runners_case, actor=actor).status_code in {403, 404}


def test_admin_may_review_by_runner(runners_case):
    assert runners(runners_case, actor="admin").status_code == 200
