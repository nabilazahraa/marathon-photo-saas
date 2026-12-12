"""Roster CSV parsing (P2-010). Pure unit tests: no database."""

import re
from uuid import uuid4

from marathon_api.roster import MAX_ROWS, apply_event_rules, check_entry, parse

EVENT = uuid4()
CODE = re.compile(r"^[a-z_]+\.[a-z_]+$")


def csv(*lines: str) -> bytes:
    return ("\r\n".join(lines) + "\r\n").encode()


def codes(parsed):
    return {row.row_number: row.errors for row in parsed.rows if row.errors}


def test_valid_file_with_aliases_bom_and_leading_zeros():
    data = b"\xef\xbb\xbf" + csv(
        "Bib, Registered Email ,Registration Status,Participant Name,Category,"
        "Registration ID,Consent Photos",
        "0042,Runner.One@Example.INVALID,ACTIVE,Runner One,full-42k,R-1,yes",
        "A7, runner2@example.invalid ,withdrawn,,,R-2,no",
    )
    parsed = parse(data, EVENT)
    assert parsed.file_errors == [] and codes(parsed) == {}
    first, second = parsed.rows
    assert (first.row_number, first.bib_number, first.email, first.status) == (
        2,
        "0042",
        "runner.one@example.invalid",
        "active",
    )
    assert first.display_name == "Runner One" and first.race_category == "full-42k"
    assert (second.bib_number, second.display_name, second.status) == ("A7", None, "withdrawn")
    assert not hasattr(first, "consent")


def test_file_level_errors():
    assert parse(b"", EVENT).file_errors == ["file.empty"]
    assert parse(b"\xff\xfe\x00bad", EVENT).file_errors == ["file.encoding"]
    assert parse(csv("bib,email,status"), EVENT).file_errors == ["file.no_rows"]
    assert parse(csv("bib,email", "1,a@b.invalid"), EVENT).file_errors == ["file.missing_column"]
    assert (
        "file.unknown_column"
        in parse(csv("bib,email,status,shoe_size", "1,a@b.invalid,active,9"), EVENT).file_errors
    )
    assert (
        "file.duplicate_column"
        in parse(csv("bib,bib_number,email,status", "1,1,a@b.invalid,active"), EVENT).file_errors
    )
    many = "\r\n".join(
        ["bib,email,status"] + [f"{i},r{i}@example.invalid,active" for i in range(MAX_ROWS + 1)]
    )
    assert parse(many.encode(), EVENT).file_errors == ["file.too_many_rows"]


def test_an_email_used_twice_in_a_file_is_refused():
    # P4-010: one email, one runner. Case and spaces do not make two emails.
    parsed = parse(
        csv(
            "bib,email,status",
            "1,one@example.invalid,active",
            "2, One@Example.INVALID ,withdrawn",
            "3,two@example.invalid,active",
        ),
        EVENT,
    )
    assert codes(parsed) == {3: ["email.duplicate_in_file"]}


def test_row_errors_use_codes_only():
    parsed = parse(
        csv(
            "bib,email,status,display_name,event_id",
            f"1001,ok@example.invalid,active,,{EVENT}",
            ",missing-bib@example.invalid,active,,",
            "12 34,bad-bib@example.invalid,active,,",
            "1001,dup@example.invalid,active,,",
            "1002,not-an-email,active,,",
            "1003,status@example.invalid,deleted,,",
            f"1004,event@example.invalid,active,,{uuid4()}",
            "1005,extra@example.invalid,active,,,surplus",
            "1006,long@example.invalid,active," + "x" * 201 + ",",
            "1007,,,,",
            ",,,,",
        ),
        EVENT,
    )
    assert codes(parsed) == {
        3: ["bib_number.missing"],
        4: ["bib_number.invalid"],
        5: ["bib_number.duplicate_in_file"],
        6: ["email.invalid"],
        7: ["status.invalid"],
        8: ["event_id.mismatch"],
        9: ["row.malformed"],
        10: ["display_name.too_long"],
        11: ["email.missing", "status.missing"],
    }
    assert all(CODE.fullmatch(code) for row in parsed.rows for code in row.errors)
    assert 12 not in {row.row_number for row in parsed.rows}  # blank lines are skipped


def test_event_rules():
    parsed = parse(
        csv(
            "bib,email,status,race_category",
            "0001,a@example.invalid,active,FULL-42K",
            "0002,b@example.invalid,active,ultra",
            "0003,c@example.invalid,active,",
        ),
        EVENT,
    )
    apply_event_rules(parsed.rows, deleted_bibs={"0001"}, race_codes={"full-42k", "half-21k"})
    assert codes(parsed) == {2: ["bib_number.deleted_in_event"], 3: ["race_category.unknown"]}
    assert parsed.rows[0].race_category == "full-42k"
    free = parse(
        csv("bib,email,status,race_category", "9,d@example.invalid,active,Any Text"), EVENT
    )
    apply_event_rules(free.rows, deleted_bibs=set(), race_codes=set())
    assert codes(free) == {} and free.rows[0].race_category == "Any Text"


def test_check_entry():
    row = check_entry(" 0007 ", " Hand@Example.INVALID ", "Active", "  ", " Open ")
    assert row.errors == [] and (row.bib_number, row.email, row.status) == (
        "0007",
        "hand@example.invalid",
        "active",
    )
    assert (row.display_name, row.race_category) == (None, "Open")
    bad = check_entry("bad bib", "nope", "deleted", "x" * 201, None)
    assert bad.errors == [
        "bib_number.invalid",
        "email.invalid",
        "status.invalid",
        "display_name.too_long",
    ]
