"""Populated 0011->0012 upgrade: no legacy merges, preserved history, atomic rollback."""

import hashlib
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from sqlalchemy.exc import DBAPIError
from test_migration_0008 import snapshot
from test_migration_0008 import upgrade_database as _upgrade_database  # noqa: F401


@pytest.fixture
def matching_upgrade(request):
    target, config, _, _ = request.getfixturevalue("_upgrade_database")
    command.upgrade(config, "0011")
    with psycopg.connect(target) as conn:
        org, event, member = (
            conn.execute("""SELECT e.organization_id,e.id,m.id FROM marathon.events e
            JOIN marathon.organization_memberships m ON m.organization_id=e.organization_id
            WHERE m.role='owner' AND m.status='active' LIMIT 1""").fetchone()
        )
        registration, batch, photo, bib = uuid4(), uuid4(), uuid4(), uuid4()
        conn.execute(
            """INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,
            email_normalized) VALUES (%s,%s,%s,'0001','upgrade@example.invalid')""",
            (registration, org, event),
        )
        conn.execute(
            """INSERT INTO marathon.photo_upload_batches(id,organization_id,event_id,
            uploader_membership_id) VALUES (%s,%s,%s,%s)""",
            (batch, org, event, member),
        )
        conn.execute(
            """INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,
            original_object_key,original_sha256,byte_size,mime_type,width_px,height_px)
            VALUES (%s,%s,%s,%s,%s,%s,1,'image/jpeg',1,1)""",
            (
                photo,
                org,
                event,
                batch,
                "synthetic/" + uuid4().hex,
                hashlib.sha256(photo.bytes).digest(),
            ),
        )
        conn.execute(
            """INSERT INTO marathon.detected_bibs(id,organization_id,event_id,photo_id,
            raw_ocr_text,bib_candidate) VALUES (%s,%s,%s,%s,'0001','0001')""",
            (bib, org, event, photo),
        )
        match = conn.execute(
            """INSERT INTO marathon.photo_registration_matches(organization_id,
            event_id,photo_id,registration_id,source_kind,decision,detected_bib_id,
            reviewed_by_membership_id,reviewed_at,review_reason)
            VALUES (%s,%s,%s,%s,'bib','approved',%s,%s,now(),'Synthetic approval') RETURNING id""",
            (org, event, photo, registration, bib, member),
        ).fetchone()[0]
    return (
        target,
        config,
        dict(
            org=org,
            event=event,
            photo=photo,
            registration=registration,
            member=member,
            match=match,
            bib=bib,
        ),
    )


def test_populated_upgrade_preserves_review_and_evidence_and_is_replay_safe(matching_upgrade):
    target, config, ids = matching_upgrade
    with psycopg.connect(target) as conn:
        before_match = conn.execute(
            "SELECT to_jsonb(m) FROM marathon.photo_registration_matches m"
        ).fetchall()
        before_history = conn.execute(
            "SELECT to_jsonb(h) FROM marathon.photo_match_reviews h"
        ).fetchall()
        before_raw = conn.execute("SELECT to_jsonb(b) FROM marathon.detected_bibs b").fetchall()
    command.upgrade(config, "0012")
    with psycopg.connect(target) as conn:
        assert (
            conn.execute(
                "SELECT to_jsonb(m)-'is_active'-'evaluated_revision'-'validity_reason' "
                "FROM marathon.photo_registration_matches m"
            ).fetchall()
            == before_match
        )
        assert (
            conn.execute("SELECT to_jsonb(h) FROM marathon.photo_match_reviews h").fetchall()
            == before_history
        )
        assert (
            conn.execute("SELECT to_jsonb(b) FROM marathon.detected_bibs b").fetchall()
            == before_raw
        )
        assert conn.execute(
            "SELECT is_active,decision FROM marathon.photo_registration_matches WHERE id=%s",
            (ids["match"],),
        ).fetchone() == (True, "approved")
        assert conn.execute(
            "SELECT detected_bib_id FROM marathon.photo_match_evidence WHERE match_id=%s",
            (ids["match"],),
        ).fetchone() == (ids["bib"],)
        after = snapshot(conn)
    command.upgrade(config, "0012")
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == after


def test_upgrade_refuses_cross_source_legacy_conflicts_without_deleting_or_merging(
    matching_upgrade,
):
    target, config, ids = matching_upgrade
    with psycopg.connect(target) as conn:
        conn.execute(
            """INSERT INTO marathon.photo_registration_matches(organization_id,event_id,
            photo_id,registration_id,source_kind,reviewed_by_membership_id,reviewed_at)
            VALUES (%s,%s,%s,%s,'manual',%s,now())""",
            (ids["org"], ids["event"], ids["photo"], ids["registration"], ids["member"]),
        )
        before = snapshot(conn)
    with pytest.raises(DBAPIError) as error:
        command.upgrade(config, "0012")
    assert error.value.orig.sqlstate == "23505"
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == before
        assert conn.execute(
            "SELECT count(*) FROM marathon.photo_registration_matches"
        ).fetchone() == (2,)
        assert conn.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
            "0011",
        )


def test_late_failure_rolls_back_schema_grants_backfill_and_stamp(matching_upgrade):
    target, config, _ = matching_upgrade
    with psycopg.connect(target) as conn:
        conn.execute("""CREATE FUNCTION public.reject_0012_stamp() RETURNS trigger LANGUAGE plpgsql
            AS $$ BEGIN IF NEW.version_num='0012' THEN
              IF to_regclass('marathon.photo_match_evidence') IS NULL OR NOT EXISTS(
                  SELECT 1 FROM marathon.photo_match_validity_events) THEN
                RAISE EXCEPTION 'failure injection was not late'; END IF;
              RAISE EXCEPTION 'synthetic late matching failure';
            END IF;RETURN NEW;END $$;
            CREATE TRIGGER reject_0012_stamp BEFORE UPDATE ON public.alembic_version
              FOR EACH ROW EXECUTE FUNCTION public.reject_0012_stamp()""")
        before = snapshot(conn)
    with pytest.raises(DBAPIError) as error:
        command.upgrade(config, "0012")
    assert error.value.orig.sqlstate == "P0001"
    with psycopg.connect(target) as conn:
        assert snapshot(conn) == before
        assert conn.execute("SELECT to_regclass('marathon.photo_match_evidence')").fetchone() == (
            None,
        )
