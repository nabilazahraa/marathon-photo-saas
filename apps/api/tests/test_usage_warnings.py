"""Owner-approved warnings, real net ledger reads and exact overage serialization."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event

import pytest
from PIL import Image
from sqlalchemy import event as sa_event
from sqlalchemy import text
from test_pipeline_progress import accept, get_progress
from test_pipeline_progress import progress_case as _progress_case  # noqa: F401
from test_upload_workflow import call, sql
from test_upload_workflow import workflow as _workflow  # noqa: F401
from test_validation_pipeline import message, stored, upload
from test_validation_pipeline import pipeline_case as _pipeline_case  # noqa: F401
from test_worker_runtime import worker_database as _worker_database  # noqa: F401

from marathon_api.routers import pricing


@pytest.fixture
def progress_case(request):
    return request.getfixturevalue("_progress_case")


def contract(w, included, rate=5):
    sql(
        """INSERT INTO marathon.event_fee_contracts(organization_id,event_id,participant_tier_limit,
        registered_participant_count,fixed_fee_minor,included_unique_photo_count,
        per_extra_photo_minor,currency) VALUES (%s,%s,100,0,100,%s,%s,'PKR')
        ON CONFLICT(organization_id,event_id) DO UPDATE
        SET included_unique_photo_count=excluded.included_unique_photo_count,
        per_extra_photo_minor=excluded.per_extra_photo_minor""",
        (w["org"], w["event"], included, rate),
    )


def usage(w, actor="owner"):
    r = call(w, "GET", "usage", actor=actor)
    assert r.status_code == 200, r.text
    return r.json()


def ledger_photo(w, index=0):
    # Distinct synthetic bytes pass the actual validation/acceptance transaction.
    stream = BytesIO()
    Image.new("RGB", (32, 24), ((index * 19) % 256, 40, 80)).save(stream, "JPEG")
    return accept(w, data=stream.getvalue())[2]


def reverse(w, photo):
    sql(
        """INSERT INTO marathon.photo_usage_events
      (organization_id,event_id,photo_id,usage_kind,photo_delta)
      VALUES (%s,%s,%s,'reversed_original',-1)""",
        (w["org"], w["event"], photo),
    )


@pytest.mark.parametrize(
    "count,state",
    [(0, "none"), (7, "none"), (8, "warning"), (9, "warning"), (10, "notice"), (11, "exceeded")],
)
def test_usage_warnings_positive_allowance_boundaries(progress_case, count, state):
    w = progress_case
    contract(w, 10)
    for i in range(count):
        ledger_photo(w, i)
    u = usage(w)
    assert u["allowanceWarning"] == state and u["acceptedPhotoCount"] == count
    assert u["includedPhotosRemaining"] == max(0, 10 - count)
    assert u["overagePhotoCount"] == max(0, count - 10)
    assert u["estimatedOverageMinor"] == str(max(0, count - 10) * 5)
    assert u["feeContract"]["fixedFeeMinor"] == "100"


def test_usage_warnings_owner_zero_allowance_rule_and_no_contract(progress_case):
    w = progress_case
    missing = usage(w)
    assert missing["acceptedPhotoCount"] == 0
    for name in (
        "feeContract",
        "includedPhotosRemaining",
        "overagePhotoCount",
        "estimatedOverageMinor",
        "allowanceWarning",
    ):
        assert missing[name] is None
    contract(w, 0, 9_223_372_036_854_775_807)
    zero = usage(w)
    assert zero["allowanceWarning"] == "none" and zero["feeContract"] is not None
    assert (
        zero["includedPhotosRemaining"],
        zero["overagePhotoCount"],
        zero["estimatedOverageMinor"],
    ) == (0, 0, "0")
    first = ledger_photo(w)
    ledger_photo(w, 1)
    u = usage(w)
    assert (u["allowanceWarning"], u["acceptedPhotoCount"], u["overagePhotoCount"]) == (
        "exceeded",
        2,
        2,
    )
    assert u["estimatedOverageMinor"] == str(2 * 9_223_372_036_854_775_807)
    reverse(w, first)
    assert usage(w)["allowanceWarning"] == "exceeded"
    second = sql(
        "SELECT photo_id FROM marathon.photo_usage_events WHERE event_id=%s "
        "AND usage_kind='accepted_original' AND photo_id<>%s",
        (w["event"], first),
    )[0][0]
    reverse(w, second)
    assert usage(w) == zero
    sql("DELETE FROM marathon.event_fee_contracts WHERE event_id=%s", (w["event"],))
    assert usage(w) == missing
    # No contract with positive usage remains unknown, never a zero allowance.
    ledger_photo(w, 2)
    positive = usage(w)
    assert positive["acceptedPhotoCount"] == 1 and positive["allowanceWarning"] is None
    assert positive["estimatedOverageMinor"] is None and positive["feeContract"] is None


def test_usage_warnings_reversal_downgrades_positive_thresholds(progress_case):
    w = progress_case
    contract(w, 5)
    photos = [ledger_photo(w, i) for i in range(6)]
    assert usage(w)["allowanceWarning"] == "exceeded"
    for photo, state in zip(
        photos, ("notice", "warning", "none", "none", "none", "none"), strict=True
    ):
        reverse(w, photo)
        assert usage(w)["allowanceWarning"] == state


def test_usage_warnings_duplicates_and_rejections_do_not_bill(progress_case):
    w = progress_case
    contract(w, 1)
    bid, _, _ = accept(w)
    before = usage(w)
    from test_original_validation import image_bytes

    for data in (image_bytes(), b"invalid synthetic image"):
        _, uid = upload(w, bid=bid)
        stored(w, uid, data)
        assert w["worker"].process(message(w, uid)).state == "completed"
    assert usage(w) == before and before["allowanceWarning"] == "notice"
    p = get_progress(w).json()
    assert (p["acceptedPhotoCount"], p["duplicateCount"], p["rejectedCount"]) == (1, 1, 1)


def test_usage_warnings_billing_assignment_preserved_and_photographer_denied(progress_case):
    w = progress_case
    assert call(w, "GET", "usage", actor="billing").status_code == 403
    sql(
        """INSERT INTO marathon.event_staff_assignments
       (organization_id,event_id,membership_id,event_role) VALUES (%s,%s,%s,'viewer')""",
        (w["org"], w["event"], w["members"]["billing"]),
    )
    assert usage(w, "billing") == usage(w, "admin")
    for actor in ("photo", "second", "viewer", "foreign"):
        assert call(w, "GET", "usage", actor=actor).status_code in {403, 404}
    assert get_progress(w, actor="billing").status_code == 403
    sql(
        "UPDATE marathon.event_staff_assignments SET status='revoked' WHERE membership_id=%s",
        (w["members"]["billing"],),
    )
    assert call(w, "GET", "usage", actor="billing").status_code == 403


@pytest.mark.parametrize("included", [2_147_483_647, 9_223_372_036_854_775_805, 10**30 + 5])
def test_usage_warnings_large_integer_comparison_without_rounding(included):
    threshold = (included * 4 + 4) // 5
    assert pricing.allowance_warning(threshold - 1, included) == "none"
    assert pricing.allowance_warning(threshold, included) == "warning"
    assert pricing.allowance_warning(included, included) == "notice"
    assert pricing.allowance_warning(included + 1, included) == "exceeded"


def test_usage_warnings_real_maximum_allowance_and_missing_rls(progress_case):
    w = progress_case
    contract(w, 2_147_483_647)
    ledger_photo(w)
    u = usage(w)
    assert u["allowanceWarning"] == "none" and u["includedPhotosRemaining"] == 2_147_483_646
    db = w["client"].app.state.context.db
    params = dict(o=w["org"], e=w["event"], actor=w["users"]["owner"])
    with db.app.connect() as conn, conn.begin():
        assert conn.execute(text(pricing.USAGE_SQL), params).all() == []
    with db.tenant(w["foreign"]) as session:
        assert session.execute(text(pricing.USAGE_SQL), params).all() == []


def test_usage_warnings_contract_and_reversal_share_snapshot(progress_case):
    w = progress_case
    contract(w, 1)
    photo = ledger_photo(w)
    db = w["client"].app.state.context.db
    read, release = Event(), Event()

    def pause(conn, cursor, statement, parameters, context, executemany):
        if "AS contract_id" in statement:
            read.set()
            assert release.wait(15)

    sa_event.listen(db.app, "after_cursor_execute", pause)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(usage, w)
            assert read.wait(10)
            # Concurrent accounting/contract change after the read's DB snapshot.
            reverse(w, photo)
            contract(w, 0)
            release.set()
            old = result.result(15)
            assert (
                old["acceptedPhotoCount"] == 1
                and old["feeContract"]["includedUniquePhotoCount"] == 1
            )
            assert old["allowanceWarning"] == "notice" and old["overagePhotoCount"] == 0
    finally:
        release.set()
        sa_event.remove(db.app, "after_cursor_execute", pause)
    new = usage(w)
    assert new["acceptedPhotoCount"] == 0 and new["feeContract"]["includedUniquePhotoCount"] == 0
    assert new["allowanceWarning"] == "none" and new["estimatedOverageMinor"] == "0"
