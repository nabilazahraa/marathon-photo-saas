"""Roster import (P2-010) through the scoped app LOGIN role."""

import os

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, REG_A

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
    sql("DELETE FROM marathon.registrations WHERE id <> %s", (REG_A,))
    sql("DELETE FROM marathon.registration_import_rows")
    sql("DELETE FROM marathon.registration_import_batches")
    sql("DELETE FROM marathon.event_checkpoints")
    sql("DELETE FROM marathon.event_races")


def upload(client, data, path=IMPORTS, **extra):
    return client.post(path, content=data, headers={**CSV_HEADERS, **extra})


def roster(client, event=EVENT_OTHER):
    return client.get(f"/v1/organizer/events/{event}/registrations", headers=headers()).json()[
        "items"
    ]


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


def test_duplicate_bib_within_event_rejected(roster_client):
    existing = upload(
        roster_client,
        csv("bib,email,status", "0001,someone@example.invalid,active"),
        path=f"/v1/organizer/events/{EVENT_A}/registrations/imports",
    ).json()
    assert existing["errors"] == [{"rowNumber": 2, "codes": ["bib_number.exists_in_event"]}]

    # Two clean previews share a bib; the second commit is refused and nothing partial lands.
    first = upload(roster_client, csv("bib,email,status", "3001,a@example.invalid,active")).json()
    second = upload(
        roster_client,
        csv("bib,email,status", "3002,b@example.invalid,active", "3001,c@example.invalid,active"),
    ).json()
    assert first["status"] == second["status"] == "uploaded"
    assert (
        roster_client.post(f"{IMPORTS}/{first['id']}/commit", headers=headers()).status_code == 200
    )
    assert (
        roster_client.post(f"{IMPORTS}/{second['id']}/commit", headers=headers()).status_code == 409
    )
    report = roster_client.get(f"{IMPORTS}/{second['id']}", headers=headers()).json()
    assert report["status"] == "failed"
    assert report["errors"] == [{"rowNumber": 3, "codes": ["bib_number.exists_in_event"]}]
    assert sorted(r["bibNumber"] for r in roster(roster_client)) == ["3001"]
    assert staged_personal_values(second["id"]) == 0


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
