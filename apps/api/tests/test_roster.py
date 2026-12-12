"""Roster import (P2-010), re-import overwrite, manual add, order and search (P4-009),
through the scoped app LOGIN role."""

import os

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, REG_A

from marathon_api.participant import SyntheticChallengeAdapter
from marathon_api.routers import roster as roster_router

IMPORTS = f"/v1/organizer/events/{EVENT_OTHER}/registrations/imports"
CSV_HEADERS = {"Authorization": "Bearer owner-a", "Content-Type": "text/csv"}


def headers(token="owner-a"):
    return {"Authorization": f"Bearer {token}"}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


def csv(*lines):
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture
def roster_client(client):
    yield client
    client.cookies.clear()
    sql(
        "UPDATE marathon.registrations SET email_normalized='runner@example.invalid', "
        "display_name=NULL, race_category=NULL, import_batch_id=NULL, status='active' "
        "WHERE id=%s",
        (REG_A,),
    )
    for table in ("participant_sessions", "participant_auth_challenges"):
        sql(f"DELETE FROM marathon.{table} WHERE registration_id=%s", (REG_A,))
    # Other suites count these per organization.
    sql(
        "DELETE FROM marathon.audit_events WHERE organization_id=%s AND "
        "action='registration.email_changed'",
        (ORG_A,),
    )
    sql("DELETE FROM marathon.registrations WHERE id <> %s", (REG_A,))
    sql("DELETE FROM marathon.registration_import_rows")
    sql("DELETE FROM marathon.registration_import_batches")
    sql("DELETE FROM marathon.event_checkpoints")
    sql("DELETE FROM marathon.event_races")


def upload(client, data, path=IMPORTS, **extra):
    return client.post(path, content=data, headers={**CSV_HEADERS, **extra})


def roster(client, event=EVENT_OTHER, **query):
    return client.get(
        f"/v1/organizer/events/{event}/registrations", params=query, headers=headers()
    ).json()["items"]


def commit(client, view, path=IMPORTS):
    # As the web does: send back the preview's impact token.
    params = {"impact": view["impact"]} if view.get("impact") else {}
    return client.post(f"{path}/{view['id']}/commit", params=params, headers=headers())


def add(client, token="owner-a", event=EVENT_OTHER, **body):
    return client.post(
        f"/v1/organizer/events/{event}/registrations", json=body, headers=headers(token)
    )


def staged_personal_values(import_id):
    return sql(
        "SELECT count(*) FROM marathon.registration_import_rows WHERE import_batch_id=%s "
        "AND (bib_number IS NOT NULL OR email_normalized IS NOT NULL OR display_name IS NOT NULL)",
        (import_id,),
    )[0][0]


def test_access_and_input_limits(roster_client):
    data = csv("bib,email,status", "1,a@example.invalid,active")
    assert upload(roster_client, data, Authorization="Bearer photographer-a").status_code == 403
    assert upload(roster_client, data, Authorization="Bearer owner-b").status_code == 404
    assert upload(roster_client, data, **{"Content-Type": "application/json"}).status_code == 415
    too_big = b"bib,email,status\n" + b"x" * (5 * 1024 * 1024)
    assert upload(roster_client, too_big).status_code == 413
    roster_url = f"/v1/organizer/events/{EVENT_A}/registrations"
    assert roster_client.get(roster_url, headers=headers("photographer-a")).status_code == 403
    assert roster_client.get(roster_url, headers=headers("owner-b")).status_code == 404
    assert sql("SELECT count(*) FROM marathon.registration_import_batches") == [(0,)]


def test_preview_then_commit(roster_client):
    response = upload(
        roster_client,
        csv(
            "bib,email,status,display_name",
            "0042,Runner.A@Example.invalid,active,Runner A",
            "0043,runner-b@example.invalid,withdrawn,",
            "A7,runner-c@example.invalid,active,Runner C",
        ),
    )
    assert response.status_code == 201, response.text
    view = response.json()
    assert (view["status"], view["acceptedCount"], view["rejectedCount"]) == ("uploaded", 3, 0)
    assert view["errors"] == [] and view["preview"][0]["bibNumber"] == "0042"
    assert view["preview"][0]["email"] == "runner.a@example.invalid"
    assert roster(roster_client) == []  # nothing visible before commit

    committed = roster_client.post(f"{IMPORTS}/{view['id']}/commit", headers=headers())
    assert committed.status_code == 200
    assert committed.json()["status"] == "completed" and committed.json()["preview"] == []
    rows = {r["bibNumber"]: r for r in roster(roster_client)}
    assert set(rows) == {"0042", "0043", "A7"}
    assert rows["0043"]["status"] == "withdrawn"
    assert staged_personal_values(view["id"]) == 0
    for action in ["commit", "discard"]:
        assert (
            roster_client.post(f"{IMPORTS}/{view['id']}/{action}", headers=headers()).status_code
            == 409
        )
    audits = sql(
        "SELECT action, safe_metadata::text FROM marathon.audit_events "
        "WHERE resource_id=%s ORDER BY occurred_at",
        (view["id"],),
    )
    assert [a for a, _ in audits] == ["roster_import.uploaded", "roster_import.committed"]
    assert all("example.invalid" not in m and "0042" not in m for _, m in audits)


def test_invalid_csv_reported_without_partial_commit(roster_client):
    response = upload(
        roster_client,
        csv(
            "bib,email,status",
            "2001,ok@example.invalid,active",
            "2002,not-an-email,active",
            "2001,dup@example.invalid,active",
        ),
    )
    view = response.json()
    assert response.status_code == 201
    assert (view["status"], view["acceptedCount"], view["rejectedCount"]) == ("failed", 1, 2)
    assert view["errors"] == [
        {"rowNumber": 3, "codes": ["email.invalid"]},
        {"rowNumber": 4, "codes": ["bib_number.duplicate_in_file"]},
    ]
    assert view["preview"] == [] and "not-an-email" not in response.text
    assert staged_personal_values(view["id"]) == 0
    assert (
        roster_client.post(f"{IMPORTS}/{view['id']}/commit", headers=headers()).status_code == 409
    )
    assert roster(roster_client) == []

    header_only = upload(roster_client, csv("bib,email", "1,a@example.invalid"))
    assert header_only.json()["errors"] == [{"rowNumber": 1, "codes": ["file.missing_column"]}]
    fetched = roster_client.get(f"{IMPORTS}/{view['id']}", headers=headers()).json()
    assert fetched["errors"] == view["errors"]


def test_reimport_overwrites_existing_runners(roster_client):
    first = upload(
        roster_client,
        csv(
            "bib,email,status,display_name,race_category",
            "3001,a@example.invalid,active,Runner A,",
            "3002,b@example.invalid,active,Runner B,Open",
            "3004,d@example.invalid,active,Runner D,",
        ),
    ).json()
    assert commit(roster_client, first).status_code == 200

    # Same bibs again: 3001 renamed, 3002 new email with blank name and race (kept),
    # 3004 unchanged, 3003 new. Nothing fails as a duplicate.
    second = upload(
        roster_client,
        csv(
            "bib,email,status,display_name,race_category",
            "3001,a@example.invalid,withdrawn,Runner A2,",
            "3002,C@Example.invalid,active,,",
            "3003,new@example.invalid,active,Runner New,",
            "3004,d@example.invalid,active,Runner D,",
        ),
    ).json()
    assert (second["status"], second["errors"]) == ("uploaded", [])
    # 3004 is identical, so it is not counted as an update; 3001 stops being active.
    counts = ("newCount", "updateCount", "emailChangeCount", "signInEndCount", "tooManyChanges")
    assert tuple(second[k] for k in counts) == (1, 2, 1, 1, False)
    committed = commit(roster_client, second)
    assert committed.status_code == 200, committed.text
    assert committed.json()["status"] == "completed" and committed.json()["newCount"] is None
    assert committed.json()["impact"] is None
    rows = {r["bibNumber"]: r for r in roster(roster_client)}
    assert set(rows) == {"3001", "3002", "3003", "3004"}
    assert (rows["3001"]["displayName"], rows["3001"]["status"]) == ("Runner A2", "withdrawn")
    assert rows["3002"]["email"] == "c@example.invalid"
    assert (rows["3002"]["displayName"], rows["3002"]["raceCategory"]) == ("Runner B", "Open")
    assert staged_personal_values(second["id"]) == 0
    batches = sql(
        "SELECT bib_number, import_batch_id::text FROM marathon.registrations "
        "WHERE event_id=%s ORDER BY bib_number",
        (EVENT_OTHER,),
    )
    # Only rows the import changed point at it; the unchanged runner keeps its first batch.
    assert batches == [
        ("3001", second["id"]),
        ("3002", second["id"]),
        ("3003", second["id"]),
        ("3004", first["id"]),
    ]
    audit = sql(
        "SELECT safe_metadata FROM marathon.audit_events WHERE resource_id=%s "
        "AND action='roster_import.committed'",
        (second["id"],),
    )[0][0]
    assert (audit["inserted"], audit["updated"], audit["emails_changed"]) == (1, 2, 1)
    changed = sql(
        "SELECT safe_metadata::text FROM marathon.audit_events "
        "WHERE action='registration.email_changed' AND event_id=%s",
        (EVENT_OTHER,),
    )
    assert len(changed) == 1 and "roster_import" in changed[0][0]
    assert "example.invalid" not in changed[0][0]


def test_reimport_email_change_ends_sign_in(roster_client, settings):
    """An import that changes an email does what Correct email does (P4-004)."""
    saved = sql("SELECT status, published_at FROM marathon.events WHERE id=%s", (EVENT_A,))[0]
    sql("UPDATE marathon.events SET status='published', published_at=now() WHERE id=%s", (EVENT_A,))
    try:
        adapter = SyntheticChallengeAdapter(roster_client.app.state.db, settings)
        token = adapter.consume(adapter.issue(ORG_A, EVENT_A, REG_A))
        adapter.issue(ORG_A, EVENT_A, REG_A)
        roster_client.cookies.set("participant_session", token, path="/v1/participant")
        assert roster_client.get("/v1/participant/me").status_code == 200

        path = f"/v1/organizer/events/{EVENT_A}/registrations/imports"
        same = upload(
            roster_client, csv("bib,email,status", "0001,runner@example.invalid,active"), path=path
        ).json()
        assert (same["updateCount"], same["emailChangeCount"]) == (0, 0)  # identical row
        assert commit(roster_client, same, path).status_code == 200
        assert roster_client.get("/v1/participant/me").status_code == 200  # nothing changed

        moved = upload(
            roster_client, csv("bib,email,status", "0001,moved@example.invalid,active"), path=path
        ).json()
        assert moved["emailChangeCount"] == 1
        assert commit(roster_client, moved, path).status_code == 200
        assert roster_client.get("/v1/participant/me").status_code == 401
        ((metadata,),) = sql(
            "SELECT safe_metadata FROM marathon.audit_events WHERE resource_id=%s "
            "AND action='registration.email_changed'",
            (REG_A,),
        )
        assert metadata == {
            "sessions_revoked": 1,
            "codes_voided": 1,
            "face_consents_withdrawn": 0,
            "face_searches_stopped": 0,
            "faces_revoked": 0,
            "faces_cleared": 0,
            "source": "roster_import",
        }
        assert sql(
            "SELECT count(*) FROM marathon.participant_auth_challenges WHERE registration_id=%s "
            "AND consumed_at IS NULL",
            (REG_A,),
        ) == [(0,)]
    finally:
        sql("UPDATE marathon.events SET status=%s, published_at=%s WHERE id=%s", (*saved, EVENT_A))


def test_deleted_registration_never_reimported(roster_client):
    first = upload(roster_client, csv("bib,email,status", "5001,a@example.invalid,active")).json()
    assert commit(roster_client, first).status_code == 200
    sql("UPDATE marathon.registrations SET status='deleted' WHERE bib_number='5001'")
    refused = upload(roster_client, csv("bib,email,status", "5001,b@example.invalid,active")).json()
    assert refused["status"] == "failed"
    assert refused["errors"] == [{"rowNumber": 2, "codes": ["bib_number.deleted_in_event"]}]

    # Deleted between preview and commit: the commit fails and nothing partial lands.
    sql("UPDATE marathon.registrations SET status='active' WHERE bib_number='5001'")
    staged = upload(
        roster_client,
        csv("bib,email,status", "5002,c@example.invalid,active", "5001,b@example.invalid,active"),
    ).json()
    assert staged["status"] == "uploaded"
    sql("UPDATE marathon.registrations SET status='deleted' WHERE bib_number='5001'")
    assert commit(roster_client, staged).status_code == 409
    report = roster_client.get(f"{IMPORTS}/{staged['id']}", headers=headers()).json()
    assert report["status"] == "failed"
    assert report["errors"] == [{"rowNumber": 3, "codes": ["bib_number.deleted_in_event"]}]
    rows = {r["bibNumber"]: r for r in roster(roster_client)}
    assert set(rows) == {"5001"} and rows["5001"]["email"] == "a@example.invalid"
    assert staged_personal_values(staged["id"]) == 0


def test_one_email_per_runner(roster_client):
    """P4-010: an email names one runner of the event, at upload, at commit, when adding by
    hand and in the database. Emails may move between runners within one file."""
    first = upload(
        roster_client,
        csv(
            "bib,email,status", "6001,a@example.invalid,active", "6002,b@example.invalid,withdrawn"
        ),
    ).json()
    assert commit(roster_client, first).status_code == 200

    # Another runner's email, even a withdrawn runner's (an import can reactivate them).
    for email in ("A@example.invalid", "b@example.invalid"):
        refused = upload(roster_client, csv("bib,email,status", f"6003,{email},active")).json()
        assert refused["status"] == "failed"
        assert refused["errors"] == [{"rowNumber": 2, "codes": ["email.exists_in_event"]}]
        assert staged_personal_values(refused["id"]) == 0

    # The email moves when its runner gets another one in the same file.
    moved = upload(
        roster_client,
        csv("bib,email,status", "6001,c@example.invalid,active", "6003,a@example.invalid,active"),
    ).json()
    assert moved["status"] == "uploaded", moved["errors"]
    assert commit(roster_client, moved).status_code == 200
    # Two runners swap emails in one file (one UPDATE; the database checks the result).
    swapped = upload(
        roster_client,
        csv("bib,email,status", "6001,b@example.invalid,active", "6002,c@example.invalid,active"),
    ).json()
    assert swapped["status"] == "uploaded", swapped["errors"]
    assert commit(roster_client, swapped).status_code == 200
    emails = {r["bibNumber"]: r["email"] for r in roster(roster_client)}
    assert emails == {
        "6001": "b@example.invalid",
        "6002": "c@example.invalid",
        "6003": "a@example.invalid",
    }

    # Given to another runner between the check and the commit: the batch fails.
    staged = upload(roster_client, csv("bib,email,status", "6004,d@example.invalid,active")).json()
    assert staged["status"] == "uploaded"
    sql(
        "UPDATE marathon.registrations SET email_normalized='d@example.invalid' "
        "WHERE bib_number='6003'"
    )
    assert commit(roster_client, staged).status_code == 409
    report = roster_client.get(f"{IMPORTS}/{staged['id']}", headers=headers()).json()
    assert report["status"] == "failed"
    assert report["errors"] == [{"rowNumber": 2, "codes": ["email.exists_in_event"]}]
    assert "6004" not in {r["bibNumber"] for r in roster(roster_client)}

    # By hand: refused while another runner has it; a privacy-deleted runner does not.
    assert add(roster_client, bibNumber="6005", email="D@example.invalid").status_code == 409
    sql("UPDATE marathon.registrations SET status='deleted' WHERE bib_number='6003'")
    assert add(roster_client, bibNumber="6005", email="d@example.invalid").status_code == 201

    # The database refuses a second runner with the same email, whatever wrote it.
    with pytest.raises(psycopg.errors.ExclusionViolation):
        sql(
            "INSERT INTO marathon.registrations(organization_id, event_id, bib_number, "
            "email_normalized) VALUES (%s, %s, '6006', 'b@example.invalid')",
            (ORG_A, EVENT_OTHER),
        )
    # Another event of the organization may have the same runner.
    sql(
        "INSERT INTO marathon.registrations(organization_id, event_id, bib_number, "
        "email_normalized) VALUES (%s, %s, '6006', 'b@example.invalid')",
        (ORG_A, EVENT_A),
    )


def test_manual_add(roster_client):
    created = add(
        roster_client,
        bibNumber=" 0007 ",
        email="Hand.Added@Example.invalid",
        displayName="Hand Added",
    )
    assert created.status_code == 201, created.text
    view = created.json()
    assert (view["bibNumber"], view["email"], view["status"]) == (
        "0007",
        "hand.added@example.invalid",
        "active",
    )
    assert add(roster_client, bibNumber="0007", email="x@example.invalid").status_code == 409
    assert add(roster_client, bibNumber="7", email="y@example.invalid").status_code == 201
    for bad in (
        {"bibNumber": "bad bib", "email": "z@example.invalid"},
        {"bibNumber": "8", "email": "not-an-email"},
        {"bibNumber": "8", "email": "z@example.invalid", "status": "deleted"},
        {"bibNumber": "8", "email": "z@example.invalid", "extra": 1},
    ):
        assert add(roster_client, **bad).status_code == 422
    assert (
        add(roster_client, "photographer-a", bibNumber="9", email="p@example.invalid").status_code
        == 403
    )
    assert (
        add(roster_client, "owner-b", bibNumber="9", email="p@example.invalid").status_code == 404
    )
    sql(
        "INSERT INTO marathon.event_races(organization_id, event_id, code, name) "
        "VALUES (%s, %s, 'half-21k', 'Half')",
        (ORG_A, EVENT_OTHER),
    )
    assert (
        add(
            roster_client, bibNumber="10", email="r@example.invalid", raceCategory="ultra"
        ).status_code
        == 422
    )
    raced = add(roster_client, bibNumber="10", email="r@example.invalid", raceCategory="HALF-21K")
    assert raced.status_code == 201 and raced.json()["raceCategory"] == "half-21k"
    audits = sql(
        "SELECT safe_metadata::text FROM marathon.audit_events WHERE action='registration.created' "
        "AND resource_id=%s",
        (view["id"],),
    )
    assert len(audits) == 1 and "example.invalid" not in audits[0][0]
    assert "0007" not in audits[0][0]


def test_roster_order_search_and_paging(roster_client):
    bibs = ["10", "2", "0003", "B1", "a2", "100", "1"]
    lines = [f"{bib},runner{i}@example.invalid,active,Name {i}" for i, bib in enumerate(bibs)]
    view = upload(roster_client, csv("bib,email,status,display_name", *lines)).json()
    assert commit(roster_client, view).status_code == 200
    ordered = ["1", "2", "0003", "10", "100", "a2", "B1"]
    assert [r["bibNumber"] for r in roster(roster_client)] == ordered

    assert [r["bibNumber"] for r in roster(roster_client, q="name 1")] == ["2"]
    assert [r["bibNumber"] for r in roster(roster_client, q="RUNNER5@")] == ["100"]
    assert [r["bibNumber"] for r in roster(roster_client, q="b1")] == ["B1"]
    assert [r["bibNumber"] for r in roster(roster_client, q="10")] == ["10", "100"]
    assert roster(roster_client, q="%") == [] and roster(roster_client, q="_") == []
    assert len(roster(roster_client, q="  ")) == len(bibs)
    url = f"/v1/organizer/events/{EVENT_OTHER}/registrations"
    assert roster_client.get(url, params={"q": "x" * 101}, headers=headers()).status_code == 422
    assert roster_client.get(url, params={"q": "a\x00"}, headers=headers()).status_code == 422

    # 205 runners: pages of 100 in bib order, no runner twice or missed.
    many = [f"{n},bulk{n}@example.invalid,active" for n in range(1000, 1198)]
    bulk = upload(roster_client, csv("bib,email,status", *many)).json()
    assert commit(roster_client, bulk).status_code == 200
    seen, cursor = [], None
    while True:
        page = roster_client.get(
            url, params={"cursor": cursor} if cursor else {}, headers=headers()
        ).json()
        seen += [r["bibNumber"] for r in page["items"]]
        cursor = page["nextCursor"]
        if cursor is None:
            break
    expected = ["1", "2", "0003", "10", "100"] + [str(n) for n in range(1000, 1198)]
    assert seen == expected + ["a2", "B1"]
    unknown = roster_client.get(url, params={"cursor": str(REG_A)}, headers=headers())
    assert unknown.status_code == 404


def test_race_categories_and_discard(roster_client):
    sql(
        "INSERT INTO marathon.event_races(organization_id, event_id, code, name) "
        "VALUES (%s, %s, 'half-21k', 'Half')",
        (ORG_A, EVENT_OTHER),
    )
    unknown = upload(
        roster_client, csv("bib,email,status,race_category", "4001,a@example.invalid,active,ultra")
    ).json()
    assert unknown["errors"] == [{"rowNumber": 2, "codes": ["race_category.unknown"]}]

    clean = upload(
        roster_client,
        csv("bib,email,status,race_category", "4002,b@example.invalid,active,HALF-21K"),
    ).json()
    assert clean["preview"][0]["raceCategory"] == "half-21k"
    discarded = roster_client.post(f"{IMPORTS}/{clean['id']}/discard", headers=headers())
    assert discarded.status_code == 200 and discarded.json()["status"] == "failed"
    assert staged_personal_values(clean["id"]) == 0
    assert (
        roster_client.post(f"{IMPORTS}/{clean['id']}/commit", headers=headers()).status_code == 409
    )
    assert roster(roster_client) == []


def test_commit_refuses_changes_not_previewed(roster_client):
    first = upload(roster_client, csv("bib,email,status", "6001,a@example.invalid,active")).json()
    assert commit(roster_client, first).status_code == 200
    # Previewed with no email change; then a colleague corrects the email.
    staged = upload(roster_client, csv("bib,email,status", "6001,a@example.invalid,active")).json()
    assert (staged["emailChangeCount"], staged["updateCount"]) == (0, 0)
    sql(
        "UPDATE marathon.registrations SET email_normalized='fixed@example.invalid' "
        "WHERE bib_number='6001'"
    )
    assert commit(roster_client, staged).status_code == 409
    fetched = roster_client.get(f"{IMPORTS}/{staged['id']}", headers=headers()).json()
    assert fetched["status"] == "uploaded" and fetched["emailChangeCount"] == 1
    assert roster(roster_client)[0]["email"] == "fixed@example.invalid"
    bad = roster_client.post(
        f"{IMPORTS}/{staged['id']}/commit", params={"impact": "nothex"}, headers=headers()
    )
    assert bad.status_code == 422
    # Committing what the new preview shows goes ahead.
    assert commit(roster_client, fetched).status_code == 200
    assert roster(roster_client)[0]["email"] == "a@example.invalid"


def test_reimport_keeps_names_disputed_status_and_respects_the_change_limit(
    roster_client, monkeypatch
):
    first = upload(
        roster_client,
        csv(
            "bib,email,status,display_name,race_category",
            "7001,a@example.invalid,active,Runner A,Open",
            "7002,b@example.invalid,active,Runner B,",
            "7003,c@example.invalid,active,Runner C,",
        ),
    ).json()
    assert commit(roster_client, first).status_code == 200
    sql("UPDATE marathon.registrations SET status='disputed' WHERE bib_number='7002'")

    # No name or race columns: names and races stay; a disputed registration keeps its status.
    second = upload(
        roster_client,
        csv(
            "bib,email,status",
            "7001,a2@example.invalid,active",
            "7002,b@example.invalid,withdrawn",
            "7003,c@example.invalid,active",
        ),
    ).json()
    impact = (second["updateCount"], second["emailChangeCount"], second["signInEndCount"])
    assert impact == (1, 1, 0)

    monkeypatch.setattr(roster_router, "MAX_IMPORT_CHANGES", 0)
    limited = roster_client.get(f"{IMPORTS}/{second['id']}", headers=headers()).json()
    assert limited["tooManyChanges"] is True
    assert commit(roster_client, limited).status_code == 422
    after = roster_client.get(f"{IMPORTS}/{second['id']}", headers=headers()).json()
    assert after["status"] == "uploaded"
    monkeypatch.undo()

    assert commit(roster_client, second).status_code == 200
    rows = {r["bibNumber"]: r for r in roster(roster_client)}
    assert (rows["7001"]["email"], rows["7001"]["displayName"], rows["7001"]["raceCategory"]) == (
        "a2@example.invalid",
        "Runner A",
        "Open",
    )
    assert (rows["7002"]["status"], rows["7002"]["displayName"]) == ("disputed", "Runner B")
