"""P6-069: the "photos ready" email, on real PostgreSQL through restricted LOGINs and RLS.

Nothing is sent: the sender is a fake. Photos, previews and matches are written straight into
the disposable database in the states the gallery tells apart; who counts as having photos is
compared with the gallery's own query.
"""

import logging
import os
import random
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

import boto3
import psycopg
import pytest
from botocore import exceptions as aws
from conftest import ORG_A, ORG_B, TestVerifier, approve_events
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from test_admin import ADMIN_USER
from test_events import headers

from marathon_api import email_sender, photo_emails
from marathon_api.email_sender import (
    EmailDeliveryError,
    EmailMessage,
    EmailOutcomeUnknown,
    SesEmailSender,
)
from marathon_api.main import create_app
from marathon_api.participant import Credentials
from marathon_api.participant_auth import ParticipantAuth
from marathon_api.routers.participant_gallery import _ELIGIBLE
from marathon_api.worker.previews import WATERMARK_VERSION

ORIGIN = {"Origin": "http://localhost:3000"}
SETTING = "/v1/admin/photo-emails"
STOP = "/v1/photo-emails/stop"
TABLES = (
    "photo_emails",
    "photo_match_evidence",
    "detected_bib_placements",
    "detected_bibs",
    "photo_registration_matches",
    "photo_variants",
    "photo_processing_jobs",
    "photo_deletions",
    "photos",
    "registrations",
    "audit_events",
    "event_reviews",
    "bib_rematch_state",
)


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@contextmanager
def plain():
    """Writes as the disposable database's owner, without triggers and foreign keys."""
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        conn.execute("SET LOCAL session_replication_role = replica")
        yield lambda statement, params=(): conn.execute(statement, params)


class Outbox(list):
    """Keeps messages, refusing the addresses in `refuse`. For those in `lose` the message is
    kept and the answer gets lost."""

    def __init__(self):
        super().__init__()
        self.refuse: set[str] = set()
        self.lose: set[str] = set()
        self.delay = 0.0
        self.during = None

    def send(self, message: EmailMessage) -> None:
        time.sleep(self.delay)
        if self.during:
            self.during(len(self))
        if message.to in self.refuse or "*" in self.refuse:
            raise EmailDeliveryError()
        self.append(message)
        if message.to in self.lose:
            raise EmailOutcomeUnknown()

    def told(self):
        return sorted(message.to for message in self)


@dataclass
class Race:
    org: UUID
    token: str
    id: UUID = field(default_factory=uuid4)
    bibs: int = 0

    def runner(self, email, photos=1, *, status="active"):
        return self.runners([email], photos, status=status)[0]

    def runners(self, emails, photos=1, *, status="active"):
        added = []
        with plain() as write:
            for email in emails:
                registration = uuid4()
                self.bibs += 1
                write(
                    "INSERT INTO marathon.registrations"
                    "(id,organization_id,event_id,bib_number,email_normalized,status) "
                    "VALUES (%s,%s,%s,%s,%s,%s)",
                    (registration, self.org, self.id, f"B{self.bibs}", email, status),
                )
                for _ in range(photos):
                    self._photo(write, registration)
                added.append(registration)
        return added

    def photo(self, registration, **state):
        with plain() as write:
            self._photo(write, registration, **state)

    def _photo(
        self,
        write,
        registration,
        *,
        decision="approved",
        evidence=None,
        evidence_revision=0,
        on_person=True,
        revision=0,
        active=True,
        published=True,
        preview="completed",
        watermark=WATERMARK_VERSION,
        deleted=False,
    ):
        """One photo and its match to the runner, in any state the gallery tells apart."""
        photo, match, bib = uuid4(), uuid4(), uuid4()
        scope = (self.org, self.id, photo)
        write(
            "INSERT INTO marathon.photos(organization_id,event_id,id,upload_batch_id,"
            "original_object_key,original_sha256,byte_size,mime_type,width_px,height_px,"
            "publication_status,published_at) VALUES (%s,%s,%s,%s,%s,sha256(%s),1000,"
            "'image/jpeg',6000,4000,%s,now())",
            (
                *scope,
                uuid4(),
                f"synthetic/{photo}",
                photo.bytes,
                "published" if published else "hidden",
            ),
        )
        write(
            "INSERT INTO marathon.photo_processing_jobs(organization_id,event_id,photo_id,job_kind,"
            "status,started_at,finished_at) VALUES (%s,%s,%s,'preview',%s,now(),now())",
            (*scope, preview),
        )
        for kind, width, height in (("thumbnail", 500, 333), ("watermarked_preview", 960, 640)):
            write(
                "INSERT INTO marathon.photo_variants(organization_id,event_id,photo_id,"
                "variant_kind,private_object_key,width_px,height_px,watermark_version) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (*scope, kind, f"synthetic/{kind}/{photo}", width, height, watermark),
            )
        if deleted:
            write(
                "INSERT INTO marathon.photo_deletions(organization_id,event_id,photo_id,source,"
                "deleted_by_user_id) VALUES (%s,%s,%s,'organizer',%s)",
                (*scope, uuid4()),
            )
        write(
            "INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,id,"
            "registration_id,source_kind,decision,reviewed_by_membership_id,reviewed_at,is_active,"
            "evaluated_revision,validity_reason) "
            "VALUES (%s,%s,%s,%s,%s,'manual',%s,%s,now(),%s,%s,'evidence_valid')",
            (*scope, match, registration, decision, uuid4(), active, revision),
        )
        if evidence is None:
            return
        face = uuid4() if evidence == "face" else None
        write(
            "INSERT INTO marathon.photo_match_evidence(organization_id,event_id,photo_id,match_id,"
            "registration_id,source_kind,detected_bib_id,detected_face_id,face_enrollment_id,"
            "evaluated_revision,is_active) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)",
            (
                *scope,
                match,
                registration,
                evidence,
                None if face else bib,
                face,
                face,
                evidence_revision,
            ),
        )
        if face is None:
            write(
                "INSERT INTO marathon.detected_bib_placements"
                "(organization_id,event_id,photo_id,detected_bib_id,on_person) "
                "VALUES (%s,%s,%s,%s,%s)",
                (*scope, bib, on_person),
            )


@pytest.fixture
def mail():
    return Outbox()


@pytest.fixture
def api(settings, seeded, mail, monkeypatch):
    monkeypatch.setattr(photo_emails, "EMAILS_PER_SECOND", 100_000)
    if not sql("SELECT 1 FROM marathon.app_users WHERE id=%s", (ADMIN_USER,)):
        sql(
            "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) "
            "VALUES (%s,'platform-admin','platform-admin@example.invalid')",
            (ADMIN_USER,),
        )
        sql("INSERT INTO marathon.platform_admins(user_id) VALUES (%s)", (ADMIN_USER,))
    app = create_app(settings, verifier=TestVerifier(), email_sender=mail)
    with TestClient(app, base_url="https://testserver") as client:
        yield client
    sql("DELETE FROM marathon.photo_email_stops")
    sql("UPDATE marathon.photo_email_settings SET daily_limit=0, used=0")
    sql("DELETE FROM marathon.platform_audit_events WHERE action='photo_emails.limit_changed'")


@pytest.fixture
def races(api):
    made = []

    def make(org=ORG_A, token="owner-a", *, name="Lahore Run", status="published", approve=True):
        race = Race(org, token)
        sql(
            "INSERT INTO marathon.events(id,organization_id,name,slug,status,published_at) "
            "VALUES (%s,%s,%s,%s,%s,now())",
            (race.id, org, name, f"emails-{race.id.hex[:10]}", status),
        )
        sql(
            "INSERT INTO marathon.bib_rematch_state(organization_id,event_id) VALUES (%s,%s) "
            "ON CONFLICT DO NOTHING",
            (org, race.id),
        )
        made.append(race.id)
        if approve:
            approve_events()
        return race

    yield make
    with plain() as write:
        for table in TABLES:
            write(f"DELETE FROM marathon.{table} WHERE event_id = ANY(%s)", (made,))
        write("DELETE FROM marathon.events WHERE id = ANY(%s)", (made,))


def limit(api, number, token="platform-admin"):
    return api.put(SETTING, json={"dailyLimit": number}, headers=headers(token))


@pytest.fixture
def race(api, races):
    assert limit(api, 1000).status_code == 200
    return races()


def url(race):
    return f"/v1/organizer/events/{race.id}/photo-emails"


def status(api, race):
    """The counts beside the rest, so that a test can name them directly."""
    response = api.get(url(race), headers=headers(race.token))
    assert response.status_code == 200, response.text
    view = response.json()
    return {**view, **(view["counts"] or {})}


# More than any event here has, for the tests that are not about what was agreed.
EVERYBODY = 1000


def press(api, race, *, retry=None, up_to=EVERYBODY, token=None):
    """`retry`: the moment that was seen, or True for whatever has failed by now."""
    if retry is True:
        retry = sql("SELECT clock_timestamp()")[0][0].isoformat()
    body = {"upTo": up_to, "retryBefore": retry}
    return api.post(f"{url(race)}/batches", json=body, headers=headers(token or race.token))


def send(api, race, **given):
    response = press(api, race, **given)
    assert response.status_code == 200, response.text
    return response.json()


def rows(race):
    return sql(
        "SELECT status, attempts, photo_count FROM marathon.photo_emails WHERE event_id=%s "
        "ORDER BY status, attempts, photo_count",
        (race.id,),
    )


def stop_link(message):
    return re.search(r"/emails/stop\?t=([A-Za-z0-9._-]+)", message.text_body).group(1)


def answer(sent=0, failed=0, unsure=0, *, told, finished=True, stopped=None):
    """What one batch answers. `told` is for the whole event, in all."""
    return {
        "sent": sent,
        "failed": failed,
        "unsure": unsure,
        "told": told,
        "finished": finished,
        "stopped": stopped,
    }


# The switch -------------------------------------------------------------------------------


def test_nothing_goes_out_until_a_platform_admin_sets_a_number(api, races, mail):
    race = races()
    race.runner("one@example.invalid")
    assert status(api, race)["state"] == "off"
    assert status(api, race)["leftToday"] == 0
    assert send(api, race) == answer(told=0, finished=False, stopped="off")
    for token in ("owner-a", "photographer-a", "stranger"):
        assert limit(api, 5, token).status_code == 403
        assert api.get(SETTING, headers=headers(token)).status_code == 403
    for bad in (-1, 20001, "5x", None):
        assert limit(api, bad).status_code == 422
    assert mail == [] and rows(race) == []
    saved = limit(api, 5)
    assert (saved.status_code, saved.json()) == (200, {"dailyLimit": 5, "usedToday": 0})
    assert status(api, race)["state"] == "ready"
    assert send(api, race)["sent"] == 1
    assert api.get(SETTING, headers=headers("platform-admin")).json() == {
        "dailyLimit": 5,
        "usedToday": 1,
    }
    assert limit(api, 0).status_code == 200
    race.runner("two@example.invalid")
    assert send(api, race)["stopped"] == "off" and len(mail) == 1


def test_the_daily_limit_holds_across_organizers(api, races, mail):
    first, second = races(), races(ORG_B, "owner-b")
    for n in range(2):
        first.runner(f"a{n}@example.invalid")
        second.runner(f"b{n}@example.invalid")
    limit(api, 3)
    # As many as this event can use, and not how many others could still send.
    assert status(api, first)["leftToday"] == 2
    assert send(api, first) == answer(2, told=2)
    # One is left today: one runner is told, the other waits for tomorrow.
    assert status(api, second)["leftToday"] == 1
    assert send(api, second) == answer(1, told=1, finished=False)
    assert send(api, second) == answer(told=1, finished=False, stopped="daily_limit")
    view = status(api, second)
    assert (view["state"], view["sent"], view["waiting"]) == ("daily_limit", 1, 1)
    assert view["leftToday"] == 0
    # Where everybody was told, the limit stops nothing.
    assert send(api, first) == answer(told=2)
    sql("UPDATE marathon.photo_email_settings SET used_on = used_on - 1")
    assert send(api, second)["sent"] == 1 and len(mail) == 4


@pytest.mark.parametrize(("number", "stopped"), [(0, "off"), (3, "daily_limit")])
def test_a_change_of_the_limit_counts_at_once_and_is_named(api, race, mail, number, stopped):
    race.runners(f"r{n}@example.invalid" for n in range(6))

    def change(sent):
        if sent == 2:  # while the third email goes out
            sql("UPDATE marathon.photo_email_settings SET daily_limit=%s", (number,))

    mail.during = change
    assert send(api, race) == answer(3, told=3, finished=False, stopped=stopped)
    view = status(api, race)
    assert (view["state"], view["sent"]) == (stopped, 3)
    # Once emails are on again, the other three are waiting as before.
    limit(api, 1000)
    view = status(api, race)
    assert (view["waiting"], view["sending"], view["sent"]) == (3, 0, 3)


# What the organizer said yes to ------------------------------------------------------------


def test_runners_whose_photos_came_after_the_question_wait_for_another_yes(api, race, mail):
    race.runners(f"early{n}@example.invalid" for n in range(3))
    seen = status(api, race)
    race.runners(f"late{n}@example.invalid" for n in range(57))
    assert send(api, race, up_to=seen["sent"] + seen["waiting"]) == answer(3, told=3)
    # Asking again with the same yes, as after an answer that got lost, tells nobody else.
    assert send(api, race, up_to=3) == answer(told=3)
    seen = status(api, race)
    assert (seen["sent"], seen["waiting"], len(mail)) == (3, 57, 3)
    yes = seen["sent"] + seen["waiting"]
    assert send(api, race, up_to=yes) == answer(40, told=43, finished=False)
    assert send(api, race, up_to=yes) == answer(17, told=60)
    assert len(set(mail.told())) == len(mail) == 60


def test_a_yes_while_emails_are_going_out_is_for_everyone_it_named(api, race, mail):
    """Somebody leaves the page during a run, comes back and carries on for the rest."""
    race.runners(f"first{n}@example.invalid" for n in range(6))
    assert send(api, race)["sent"] == 6
    sql(
        "UPDATE marathon.photo_emails SET status='sending', updated_at=now() WHERE address_key IN "
        "(SELECT address_key FROM marathon.photo_emails WHERE event_id=%s LIMIT 4)",
        (race.id,),
    )
    race.runners(f"rest{n}@example.invalid" for n in range(5))
    seen = status(api, race)
    assert (seen["sent"], seen["sending"], seen["waiting"]) == (2, 4, 5)
    race.runner("late@example.invalid")
    mail.clear()
    yes = seen["sent"] + seen["sending"] + seen["waiting"]
    assert send(api, race, up_to=yes) == answer(5, told=7)
    # Five of those six; the last one's photos came after the question.
    assert len(set(mail.told())) == len(mail) == 5
    assert not any(address.startswith("first") for address in mail.told())
    assert status(api, race)["waiting"] == 1


def test_the_figures_are_all_of_one_moment(api, race, mail, monkeypatch):
    """The page adds them up, and counting takes a moment in which emails go out."""
    race.runners(f"r{n}@example.invalid" for n in range(9))
    assert send(api, race, up_to=6)["sent"] == 6
    going = """UPDATE marathon.photo_emails SET status=%s, updated_at=now() WHERE address_key IN
        (SELECT address_key FROM marathon.photo_emails WHERE event_id=%s AND status=%s LIMIT %s)"""
    sql(going, ("sending", race.id, "sent", 4))
    whole_event = photo_emails._whole_event

    def meanwhile(context, org):
        sql(going, ("sent", race.id, "sending", 3))
        return whole_event(context, org)

    monkeypatch.setattr(photo_emails, "_whole_event", meanwhile)
    seen = status(api, race)
    assert (seen["sent"], seen["sending"], seen["waiting"]) == (5, 1, 3)


def test_two_runs_together_keep_to_what_was_agreed(api, race, mail):
    race.runners(f"r{n}@example.invalid" for n in range(30))
    mail.delay = 0.002

    def run(_):
        codes = set()
        for _ in range(60):
            response = press(api, race, up_to=10)
            codes.add(response.status_code)
            if response.status_code == 200 and response.json()["finished"]:
                break
        return codes

    with ThreadPoolExecutor(2) as pool:
        assert set().union(*pool.map(run, range(2))) == {200}
    assert len(set(mail.told())) == len(mail) == 10
    assert (status(api, race)["sent"], status(api, race)["waiting"]) == (10, 20)


def test_a_yes_is_a_number(api, race, mail):
    race.runner("one@example.invalid")
    for body in (
        {},
        {"upTo": 0},
        {"upTo": -1},
        {"upTo": None},
        {"upTo": 10**9},
        {"upTo": 1, "retry": True},
        {"upTo": 1, "retryBefore": "yesterday"},
        {"upTo": 1, "retryBefore": "2027-01-02T10:00:00"},  # whose ten o'clock?
    ):
        response = api.post(f"{url(race)}/batches", json=body, headers=headers())
        assert response.status_code == 422, body
    assert mail == [] and rows(race) == []


def test_the_last_batch_says_that_nobody_is_left(api, race, mail):
    race.runners(f"r{n}@example.invalid" for n in range(photo_emails.BATCH))
    assert send(api, race) == answer(40, told=40)


# Who is told ------------------------------------------------------------------------------


def test_each_runner_with_photos_is_told_once(api, race, mail):
    one = race.runner("one@example.invalid", photos=1)
    three = race.runner("three@example.invalid", photos=3)
    race.runner("none@example.invalid", photos=0)
    race.runner("left@example.invalid", status="withdrawn")
    view = api.get(url(race), headers=headers()).json()
    assert datetime.fromisoformat(view["counts"].pop("asOf")).utcoffset() is not None
    assert view == {
        "state": "ready",
        "sent": 0,
        "lastSentAt": None,
        "leftToday": 2,
        "counts": {
            "withPhotos": 2,
            "waiting": 2,
            "sending": 0,
            "failed": 0,
            "unsure": 0,
            "canRetry": 0,
            "leftOut": 0,
        },
    }
    assert send(api, race) == answer(2, told=2)
    assert mail.told() == ["one@example.invalid", "three@example.invalid"]
    after = status(api, race)
    assert (after["waiting"], after["sent"]) == (0, 2) and after["lastSentAt"]

    # Not again: not on a second press, for more photos, or when the runner is added again.
    # (`plain`: a real roster change also has the photos matched again, and no worker runs here.)
    race.photo(one)
    nobody = answer(told=2)
    assert send(api, race) == nobody and send(api, race, retry=True) == nobody
    with plain() as write:
        write("UPDATE marathon.registrations SET status='deleted' WHERE id=%s", (one,))
    race.runner("one@example.invalid")
    assert status(api, race)["waiting"] == 0 and send(api, race) == nobody
    assert len(mail) == 2

    # A corrected address belongs to someone who has not been told.
    sql(
        "UPDATE marathon.registrations SET email_normalized='right@example.invalid' WHERE id=%s",
        (three,),
    )
    assert send(api, race)["sent"] == 1 and mail[-1].to == "right@example.invalid"


CASES = {
    "approved": ({}, True),
    "approved, hidden photo": ({"published": False}, False),
    "approved, no preview yet": ({"preview": "queued"}, False),
    "approved, old watermark": ({"watermark": WATERMARK_VERSION + 1}, False),
    "approved for an older roster": ({"revision": 7}, False),
    "no longer active": ({"active": False}, False),
    "rejected": ({"decision": "rejected", "evidence": "face"}, False),
    "waiting for review": ({"decision": "candidate"}, False),
    "found by face": ({"decision": "candidate", "evidence": "face"}, True),
    "bib on a person": ({"decision": "candidate", "evidence": "bib"}, True),
    "bib on a banner": ({"decision": "candidate", "evidence": "bib", "on_person": False}, False),
    "old evidence": ({"decision": "candidate", "evidence": "bib", "evidence_revision": 1}, False),
    "deleted photo": ({"deleted": True}, False),
}


def gallery_counts(api, race, registrations):
    """What the gallery itself shows each of them."""
    with api.app.state.db.tenant(race.org) as session:
        params = {"org": race.org, "event": race.id, "watermark": WATERMARK_VERSION}
        return {
            one: session.scalar(
                text("SELECT count(*) " + _ELIGIBLE), {**params, "registration": one}
            )
            for one in registrations
        }


def test_having_photos_means_what_it_means_in_the_gallery(api, race, mail):
    runners = {}
    for number, (name, (state, _)) in enumerate(CASES.items()):
        runners[name] = race.runner(f"case{number}@example.invalid", photos=0)
        race.photo(runners[name], **state)
    shown = gallery_counts(api, race, runners.values())
    for name, registration in runners.items():
        assert shown[registration] == int(CASES[name][1]), name
    told = {f"case{n}@example.invalid" for n, case in enumerate(CASES.values()) if case[1]}
    assert status(api, race)["withPhotos"] == status(api, race)["waiting"] == len(told) == 3
    assert send(api, race)["sent"] == 3 and set(mail.told()) == told


def test_every_mix_of_photos_counts_as_it_does_in_the_gallery(api, race, mail):
    """Each runner has several photos in random states, and some photos show two runners."""
    chance = random.Random(6069)
    runners = race.runners((f"mix{n}@example.invalid" for n in range(40)), photos=0)
    with plain() as write:
        for registration in runners:
            for _ in range(chance.randrange(6)):
                race._photo(
                    write,
                    registration,
                    decision=chance.choice(["approved", "candidate", "candidate", "rejected"]),
                    evidence=chance.choice([None, "bib", "bib", "face"]),
                    evidence_revision=int(chance.random() < 0.1),
                    on_person=chance.random() < 0.6,
                    revision=int(chance.random() < 0.1),
                    active=chance.random() < 0.95,
                    published=chance.random() < 0.95,
                    preview=chance.choice(["completed"] * 9 + ["queued"]),
                    watermark=WATERMARK_VERSION + int(chance.random() < 0.1),
                    deleted=chance.random() < 0.05,
                )
        # Photos of two runners, and matches that a bib number and a selfie both support.
        write(
            "INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,id,"
            "registration_id,source_kind,decision,reviewed_by_membership_id,reviewed_at,is_active,"
            "evaluated_revision,validity_reason) "
            "SELECT organization_id,event_id,photo_id,gen_random_uuid(),%s,source_kind,decision,"
            "reviewed_by_membership_id,reviewed_at,is_active,evaluated_revision,validity_reason "
            "FROM marathon.photo_registration_matches WHERE event_id=%s AND registration_id=%s",
            (runners[0], race.id, runners[1]),
        )
        write(
            "INSERT INTO marathon.photo_match_evidence(organization_id,event_id,photo_id,match_id,"
            "registration_id,source_kind,detected_face_id,face_enrollment_id,is_active) "
            "SELECT organization_id,event_id,photo_id,id,registration_id,'face',gen_random_uuid(),"
            "gen_random_uuid(),true FROM marathon.photo_registration_matches "
            "WHERE event_id=%s AND registration_id=ANY(%s)",
            (race.id, runners[:5]),
        )
    shown = {one: count for one, count in gallery_counts(api, race, runners).items() if count}
    found = photo_emails._find(api.app.state.context, race.org, race.id, None)
    assert {letter.registration_id: letter.photos for letter in found} == shown
    assert 10 < len(shown) < 40 and max(shown.values()) > 1
    assert status(api, race)["withPhotos"] == len(shown)


CROWD = """
CREATE TEMP TABLE runner ON COMMIT DROP AS
  SELECT gen_random_uuid() AS id, n FROM generate_series(0,499) n;
CREATE TEMP TABLE photo ON COMMIT DROP AS
  SELECT gen_random_uuid() AS id, gen_random_uuid() AS match, gen_random_uuid() AS bib, n
  FROM generate_series(0,1999) n;
INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,email_normalized)
  SELECT id,%(org)s,%(event)s,n::text,'crowd' || n || '@example.invalid' FROM runner;
INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,original_object_key,
    original_sha256,byte_size,mime_type,width_px,height_px,publication_status,published_at)
  SELECT id,%(org)s,%(event)s,gen_random_uuid(),'synthetic/' || id,sha256(uuid_send(id)),1000,
    'image/jpeg',6000,4000,'published',now() FROM photo;
INSERT INTO marathon.photo_processing_jobs(organization_id,event_id,photo_id,job_kind,status,
    started_at,finished_at)
  SELECT %(org)s,%(event)s,id,'preview','completed',now(),now() FROM photo;
INSERT INTO marathon.photo_variants(organization_id,event_id,photo_id,variant_kind,
    private_object_key,width_px,height_px,watermark_version)
  SELECT %(org)s,%(event)s,id,kind,'synthetic/' || kind || id,960,640,%(watermark)s
  FROM photo CROSS JOIN (VALUES ('thumbnail'),('watermarked_preview')) AS kinds(kind);
INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,id,
    registration_id,source_kind,decision,reviewed_by_membership_id,reviewed_at,is_active,
    evaluated_revision,validity_reason)
  SELECT %(org)s,%(event)s,p.id,p.match,r.id,'manual','candidate',gen_random_uuid(),now(),true,0,
    'evidence_valid'
  FROM photo p JOIN runner r ON r.n = p.n %% 500;
INSERT INTO marathon.photo_match_evidence(organization_id,event_id,photo_id,match_id,
    registration_id,source_kind,detected_bib_id,is_active)
  SELECT %(org)s,%(event)s,p.id,p.match,r.id,'bib',p.bib,true
  FROM photo p JOIN runner r ON r.n = p.n %% 500;
INSERT INTO marathon.detected_bib_placements(organization_id,event_id,photo_id,detected_bib_id,
    on_person)
  SELECT %(org)s,%(event)s,id,bib,true FROM photo
"""


def test_a_new_event_that_postgresql_has_not_analysed_is_counted_quickly(
    api, race, mail, monkeypatch
):
    """Right after an upload. Plans made without statistics once took 22 seconds here."""
    monkeypatch.setattr(photo_emails, "READ_SECONDS", 2)
    params = {"org": race.org, "event": race.id, "watermark": WATERMARK_VERSION}
    with plain() as write:
        for statement in CROWD.split(";\n"):
            write(statement, params)
    view = status(api, race)
    assert (view["withPhotos"], view["waiting"]) == (500, 500)
    assert send(api, race) == answer(40, told=40, finished=False)
    assert "We found 4 photos of you" in mail[0].text_body


def test_nothing_is_counted_while_no_email_can_go_out(api, races, mail, monkeypatch):
    """The event's page asks for the status whenever it is opened."""
    monkeypatch.setattr(photo_emails, "_whole_event", None)  # calling it would fail
    race = races()
    race.runner("one@example.invalid")
    for change, state in (
        (None, "off"),
        ("UPDATE marathon.event_reviews SET hidden_at=now() WHERE event_id=%s", "not_open"),
    ):
        if change:
            sql(change, (race.id,))
        assert api.get(url(race), headers=headers()).json() == {
            "state": state,
            "sent": 0,
            "lastSentAt": None,
            "leftToday": 0,
            "counts": None,
        }
        assert send(api, race) == answer(told=0, finished=False, stopped=state)


def test_switched_on_just_now_is_not_finished(api, race, mail, monkeypatch):
    """Off when we looked and on a moment later: nobody was looked up, so ask again."""
    race.runner("one@example.invalid")
    with monkeypatch.context() as patch:
        patch.setattr(photo_emails, "_reads", lambda state: False)
        assert send(api, race) == answer(told=0, finished=False)
    assert send(api, race) == answer(1, told=1)


def test_few_events_are_counted_at_once(api, race, mail, monkeypatch):
    """Each count holds a database connection, and sign-in needs those."""
    race.runner("one@example.invalid")
    monkeypatch.setattr(photo_emails, "READ_WAIT_SECONDS", 0.01)
    assert photo_emails.READING.acquire(blocking=False)
    assert photo_emails.READING.acquire(blocking=False)
    try:
        assert api.get(url(race), headers=headers()).status_code == 503
        assert press(api, race).status_code == 503
        assert api.get("/health/ready").status_code == 200
    finally:
        photo_emails.READING.release()
        photo_emails.READING.release()
    assert status(api, race)["waiting"] == 1 and mail == [] and rows(race) == []


def test_shared_and_stopped_addresses_are_left_out(api, race, races, mail):
    race.runner("shared@example.invalid")
    race.runner("shared@example.invalid")
    race.runner("stops@example.invalid")
    race.runner("fine@example.invalid")
    send(api, race)
    assert mail.told() == ["fine@example.invalid", "stops@example.invalid"]
    message = next(m for m in mail if m.to == "stops@example.invalid")
    assert api.post(STOP, json={"token": stop_link(message)}, headers=ORIGIN).status_code == 204
    # For every organizer, and asking twice is fine.
    assert api.post(STOP, json={"token": stop_link(message)}, headers=ORIGIN).status_code == 204
    other = races(ORG_B, "owner-b")
    other.runner("stops@example.invalid")
    other.runner("fine@example.invalid")
    view = status(api, other)
    assert (view["withPhotos"], view["waiting"], view["leftOut"]) == (2, 1, 1)
    assert send(api, other)["sent"] == 1 and mail[-1].to == "fine@example.invalid"
    view = status(api, race)
    assert (view["sent"], view["waiting"], view["leftOut"]) == (2, 0, 2)


@pytest.mark.parametrize(
    ("change", "state"),
    [
        ("UPDATE marathon.events SET status='review' WHERE id=%s", "not_open"),
        ("UPDATE marathon.event_reviews SET hidden_at=now() WHERE event_id=%s", "not_open"),
        (
            "UPDATE marathon.event_reviews SET listing_status='pending' WHERE event_id=%s",
            "not_approved",
        ),
        (
            "UPDATE marathon.event_reviews SET listing_status='rejected', "
            "listing_reason='test_event' WHERE event_id=%s",
            "not_approved",
        ),
    ],
)
def test_only_runners_of_an_open_and_approved_event(api, race, mail, change, state):
    race.runner("one@example.invalid")
    sql(change, (race.id,))
    assert status(api, race)["state"] == state
    assert send(api, race)["stopped"] == state
    assert mail == [] and rows(race) == []


def test_only_the_events_own_managers(api, race, mail):
    race.runner("one@example.invalid")
    sql(
        "INSERT INTO marathon.event_staff_assignments"
        "(id,organization_id,event_id,membership_id,event_role) "
        "SELECT %s,organization_id,%s,id,'photographer' FROM marathon.organization_memberships "
        "WHERE role='photographer' AND organization_id=%s",
        (uuid4(), race.id, ORG_A),
    )
    try:
        for token, expected in (("photographer-a", 403), ("owner-b", 404), ("stranger", 404)):
            assert api.get(url(race), headers=headers(token)).status_code == expected
            assert press(api, race, token=token).status_code == expected
        assert api.get(url(race)).status_code == 401
        membership = "UPDATE marathon.organization_memberships SET status=%s WHERE user_id=%s"
        owner = UUID("11000000-0000-4000-8000-000000000001")
        with plain() as write:
            write(membership, ("revoked", owner))
        assert api.get(url(race), headers=headers()).status_code in {403, 404}
        assert press(api, race).status_code in {403, 404}
        with plain() as write:
            write(membership, ("active", owner))
    finally:
        sql("DELETE FROM marathon.event_staff_assignments WHERE event_id=%s", (race.id,))
    assert mail == [] and rows(race) == []


# When something goes wrong ----------------------------------------------------------------


def test_a_failed_address_does_not_stop_the_others_and_can_be_tried_again(api, race, mail, caplog):
    for name in ("bad", "one", "two"):
        race.runner(f"{name}@example.invalid")
    mail.refuse = {"bad@example.invalid"}
    with caplog.at_level(logging.DEBUG):
        assert send(api, race) == answer(2, 1, told=2)
    assert "example.invalid" not in caplog.text and "Lahore" not in caplog.text
    view = status(api, race)
    assert (view["failed"], view["canRetry"], view["waiting"]) == (1, 1, 0)
    assert send(api, race) == answer(told=2)  # only when asked
    for attempt in (2, 3):
        assert send(api, race, retry=True)["failed"] == 1
        assert rows(race)[0][:2] == ("failed", attempt)
    view = status(api, race)
    assert (view["failed"], view["canRetry"]) == (1, 0)
    mail.refuse = set()
    assert send(api, race, retry=True) == answer(told=2) and len(mail) == 2

    race.runner("late@example.invalid")
    mail.refuse = {"late@example.invalid"}
    assert send(api, race)["failed"] == 1
    mail.refuse = set()
    assert send(api, race, retry=True)["sent"] == 1 and mail[-1].to == "late@example.invalid"
    # Every try again that reached anybody is on record, also right after the run it follows.
    retries = sql(
        "SELECT safe_metadata->>'retry' FROM marathon.audit_events "
        "WHERE event_id=%s AND action='photo_emails.requested'",
        (race.id,),
    )
    assert sorted(retries) == [("false",), ("true",), ("true",), ("true",)]


def test_three_failures_in_a_row_stop_the_run_and_the_rest_still_wait(api, race, mail):
    race.runners(f"r{n}@example.invalid" for n in range(10))
    mail.refuse = {"*"}
    assert send(api, race) == answer(0, 3, told=0, finished=False, stopped="trouble")
    view = status(api, race)
    assert (view["waiting"], view["failed"], view["canRetry"]) == (7, 3, 3)
    # Only what was tried counts against the day.
    assert api.get(SETTING, headers=headers("platform-admin")).json()["usedToday"] == 3
    mail.refuse = set()
    assert send(api, race)["sent"] == 7 and send(api, race, retry=True)["sent"] == 3
    assert len(set(mail.told())) == len(mail) == 10


def test_a_batch_stops_in_time_and_the_next_one_carries_on(api, race, mail, monkeypatch):
    race.runners(f"r{n}@example.invalid" for n in range(8))
    monkeypatch.setattr(photo_emails, "SEND_SECONDS", 0.15)
    mail.delay = 0.06
    first = send(api, race)
    assert 1 <= first["sent"] < 8 and not first["finished"] and first["stopped"] is None
    assert status(api, race)["waiting"] == 8 - first["sent"]
    mail.delay = 0
    monkeypatch.setattr(photo_emails, "SEND_SECONDS", 8)
    assert send(api, race) == answer(8 - first["sent"], told=8)
    assert len(set(mail.told())) == len(mail) == 8


def test_an_email_whose_outcome_is_unknown_is_sent_again_only_when_asked(
    api, race, mail, monkeypatch
):
    race.runner("one@example.invalid")
    race.runner("two@example.invalid")
    write = photo_emails._write
    monkeypatch.setattr(photo_emails, "_write", lambda *given: False)
    assert send(api, race) == answer(1, told=1, finished=False, stopped="trouble")
    monkeypatch.setattr(photo_emails, "_write", write)
    view = status(api, race)
    assert (view["sending"], view["unsure"], view["waiting"]) == (1, 0, 1)
    # That email counts towards what was agreed: it may have gone out.
    assert send(api, race, up_to=1) == answer(told=0)
    assert send(api, race)["sent"] == 1  # the other runner
    nobody = answer(told=1)
    assert send(api, race) == nobody and send(api, race, retry=True) == nobody
    sql(
        "UPDATE marathon.photo_emails SET updated_at=now()-interval '6 minutes' WHERE event_id=%s",
        (race.id,),
    )
    view = status(api, race)
    assert (view["sending"], view["unsure"], view["canRetry"]) == (0, 1, 1)
    assert send(api, race) == nobody
    assert send(api, race, retry=True, up_to=2) == answer(1, told=2) and len(mail) == 3


def test_a_lost_answer_is_unsure_and_is_sent_again_only_when_asked(api, race, mail):
    for name in ("lost", "fine"):
        race.runner(f"{name}@example.invalid")
    mail.lose = {"lost@example.invalid"}
    assert send(api, race) == answer(1, 0, 1, told=1)
    view = status(api, race)
    assert (view["sent"], view["unsure"], view["failed"], view["canRetry"]) == (1, 1, 0, 1)
    assert rows(race) == [("sent", 1, 1), ("unsure", 1, 1)]
    assert send(api, race) == answer(told=1) and len(mail) == 2
    mail.lose = set()
    assert send(api, race, retry=True) == answer(1, told=2)
    assert mail.told().count("lost@example.invalid") == 2


def test_a_refused_retry_does_not_settle_what_became_of_the_first_email(api, race, mail):
    """The first may have arrived, so the next question has to warn of a second one again."""
    race.runner("one@example.invalid")
    mail.lose = {"one@example.invalid"}
    assert send(api, race) == answer(0, 0, 1, told=0)
    mail.lose, mail.refuse = set(), {"one@example.invalid"}
    assert send(api, race, retry=True) == answer(0, 0, 1, told=0)
    view = status(api, race)
    assert (view["unsure"], view["failed"], view["canRetry"]) == (1, 0, 1)
    # A first email that was refused is settled: it did not go out.
    race.runner("two@example.invalid")
    mail.refuse = {"two@example.invalid"}
    assert send(api, race) == answer(0, 1, 0, told=0)
    assert send(api, race, retry=status(api, race)["asOf"]) == answer(1, 1, 0, told=1)


def test_trying_again_leaves_whoever_it_did_not_reach_as_they_were(api, race, mail, monkeypatch):
    for n in range(4):
        race.runner(f"lost{n}@example.invalid")
        race.runner(f"bad{n}@example.invalid")
    mail.lose = {f"lost{n}@example.invalid" for n in range(4)}
    mail.refuse = {f"bad{n}@example.invalid" for n in range(4)}
    monkeypatch.setattr(photo_emails, "FAILURES_IN_A_ROW", 100)
    assert send(api, race) == answer(0, 4, 4, told=0)
    mail.lose = mail.refuse = set()
    limit(api, 8 + 3)  # eight were used above
    view = status(api, race)
    assert (view["canRetry"], view["leftToday"]) == (8, 3)
    again = send(api, race, retry=True)
    assert again == answer(3, told=3, finished=False)
    view = status(api, race)
    assert view["sent"] == 3 and view["unsure"] + view["failed"] == 5
    # The five are still told apart, so the page warns of a second email for the right number.
    kept = {address for address in mail.told() if mail.told().count(address) > 1}
    assert view["unsure"] == 4 - len(kept) and view["sending"] == 0
    # And when a batch ends before the first email, all of them. The same yes still covers them.
    limit(api, 1000)
    seen = status(api, race)["asOf"]
    monkeypatch.setattr(photo_emails, "SEND_SECONDS", 0)
    assert send(api, race, retry=seen) == answer(told=3, finished=False, stopped="trouble")
    after = status(api, race)
    assert (after["unsure"], after["failed"]) == (view["unsure"], view["failed"])
    monkeypatch.setattr(photo_emails, "SEND_SECONDS", 8)
    assert send(api, race, retry=seen) == answer(5, told=8)


def test_one_yes_is_for_one_more_try_of_each(api, race, mail, monkeypatch):
    """Also when there are more of them than a batch holds, and some go wrong again."""
    monkeypatch.setattr(photo_emails, "FAILURES_IN_A_ROW", 100)
    race.runners(f"r{n}@example.invalid" for n in range(50))
    mail.lose = {f"r{n}@example.invalid" for n in range(50)}
    assert send(api, race) == answer(0, 0, 40, told=0, finished=False)
    assert send(api, race) == answer(0, 0, 10, told=0)
    seen = status(api, race)
    assert (seen["unsure"], seen["canRetry"]) == (50, 50)
    mail.clear()
    mail.lose = {f"r{n}@example.invalid" for n in range(0, 50, 10)}
    batches = [send(api, race, retry=seen["asOf"], up_to=50) for _ in range(3)]
    assert [batch["finished"] for batch in batches] == [False, True, True]
    assert [sum(batch[key] for batch in batches) for key in ("sent", "failed", "unsure")] == [
        45,
        0,
        5,
    ]
    assert len(set(mail.told())) == len(mail) == 50
    # Another yes, for the five that are left.
    seen = status(api, race)
    assert (seen["sent"], seen["canRetry"]) == (45, 5)
    mail.lose = set()
    assert send(api, race, retry=seen["asOf"]) == answer(5, told=50)


def test_an_email_that_became_unsure_after_the_question_waits_for_another_yes(api, race, mail):
    """The question warned of no second email, so the yes to it must not send one."""
    race.runner("died@example.invalid")
    race.runner("refused@example.invalid")
    mail.refuse = {"refused@example.invalid"}
    assert send(api, race) == answer(1, 1, told=1)
    # One has been going out for a little over five minutes. The organizer was asked ten seconds
    # ago, when it had not been that long yet.
    since = """UPDATE marathon.photo_emails SET status=%s, updated_at=now()-make_interval(secs=>%s)
        WHERE event_id=%s AND status=%s"""
    sql(since, ("sending", 305, race.id, "sent"))
    sql(since, ("failed", 240, race.id, "failed"))
    asked = sql("SELECT now()-interval '10 seconds'")[0][0].isoformat()
    mail.clear()
    mail.refuse = set()
    assert send(api, race, retry=asked) == answer(1, told=1)
    assert mail.told() == ["refused@example.invalid"]
    seen = status(api, race)
    assert (seen["unsure"], seen["canRetry"]) == (1, 1)
    assert send(api, race, retry=seen["asOf"]) == answer(1, told=2)
    assert mail.told() == ["died@example.invalid", "refused@example.invalid"]


def test_a_moment_that_has_not_come_reaches_no_email_that_is_going_out(api, race, mail):
    race.runner("one@example.invalid")
    send(api, race)
    sql(
        "UPDATE marathon.photo_emails SET status='sending', updated_at=now() WHERE event_id=%s",
        (race.id,),
    )
    assert send(api, race, retry="2999-01-01T00:00:00Z") == answer(told=0) and len(mail) == 1


def test_whoever_changed_while_we_were_looking_gets_no_email(api, race, mail, monkeypatch):
    """Looking through a big event takes a moment, and the rest of the site goes on meanwhile."""
    left, moved, _, _ = race.runners(
        f"{name}@example.invalid" for name in ("left", "moved", "stopped", "fine")
    )
    find = photo_emails._find

    def look(*args, **given):
        found = find(*args, **given)
        with plain() as write:
            write("UPDATE marathon.registrations SET status='withdrawn' WHERE id=%s", (left,))
            write(
                "UPDATE marathon.registrations SET email_normalized='new@example.invalid' "
                "WHERE id=%s",
                (moved,),
            )
            write(
                "SELECT marathon.stop_photo_emails(sha256("
                "'fotosho photo emails:stopped@example.invalid'))"
            )
        return found

    monkeypatch.setattr(photo_emails, "_find", look)
    assert send(api, race) == answer(1, told=1)
    assert mail.told() == ["fine@example.invalid"] and len(rows(race)) == 1
    assert status(api, race)["waiting"] == 1  # the corrected address


def test_two_admins_at_once_never_tell_a_runner_twice(api, race, mail):
    race.runners(f"r{n}@example.invalid" for n in range(60))
    mail.delay = 0.002

    def run(_):
        codes = []
        for _ in range(12):
            response = press(api, race)
            codes.append(response.status_code)
            if response.status_code == 200 and response.json()["finished"]:
                break
        return codes

    with ThreadPoolExecutor(3) as pool:
        codes = {code for got in pool.map(run, range(3)) for code in got}
    while not send(api, race)["finished"]:
        pass
    assert codes <= {200, 429}  # a third press at the same moment is asked to wait
    assert len(mail) == 60 and len(set(mail.told())) == 60
    assert rows(race) == [("sent", 1, 1)] * 60


def test_a_third_run_at_once_is_asked_to_wait(api, race, mail):
    race.runner("one@example.invalid")
    assert photo_emails.SENDING.acquire(blocking=False)
    assert photo_emails.SENDING.acquire(blocking=False)
    try:
        assert press(api, race).status_code == 429
    finally:
        photo_emails.SENDING.release()
        photo_emails.SENDING.release()
    assert mail == [] and send(api, race)["sent"] == 1


def test_a_run_of_many_batches_reaches_everyone_and_leaves_one_audit_row(api, race, mail):
    race.runners(f"r{n}@example.invalid" for n in range(76))
    race.runners((f"none{n}@example.invalid" for n in range(150)), photos=0)
    answers = []
    while not answers or not answers[-1]["finished"]:
        answers.append(send(api, race))
    assert [a["sent"] for a in answers] == [40, 36]
    assert len(set(mail.told())) == len(mail) == 76
    audit = sql(
        "SELECT actor_user_id, resource_type, resource_id, safe_metadata::text "
        "FROM marathon.audit_events WHERE event_id=%s AND action='photo_emails.requested'",
        (race.id,),
    )
    assert audit == [
        (UUID("11000000-0000-4000-8000-000000000001"), "event", race.id, '{"retry": false}')
    ]


# The email and its stop link --------------------------------------------------------------


def test_the_email_says_what_it_should(api, races, mail):
    limit(api, 10)
    race = races(name="Lahore <b>Night</b>\n Run & Ride")
    race.runner("one@example.invalid", photos=2)
    send(api, race)
    (message,) = mail
    name = "Lahore <b>Night</b> Run & Ride"
    assert message.subject == f"Your {name} photos are ready"
    assert message.reply_to == "hello@fotosho.co" and message.once
    link = f"http://localhost:3000/events/{race.id}"
    for part in (
        f"We found 2 photos of you from {name}.",
        link,
        "6-digit code",
        "Synthetic A",
        "open this link and press the button",
    ):
        assert part in message.text_body
    assert "<b>" not in message.html_body and "&lt;b&gt;Night&lt;/b&gt;" in message.html_body
    assert f'href="{link}"' in message.html_body and "<img" not in message.html_body
    token = stop_link(message)
    assert f"/emails/stop?t={token}" in message.html_body
    assert dict(message.headers) == {
        "List-Unsubscribe": f"<http://localhost:3000/api/email-stop?t={token}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    assert all(ord(c) < 127 for _, value in message.headers for c in value)
    assert "example.invalid" not in repr(message) and token not in repr(message)
    # The link names a hash, never the address, the runner or the event.
    for secret in ("one@example", str(race.id)):
        assert secret not in token


def test_one_photo_reads_well(api, race, mail):
    race.runner("one@example.invalid")
    send(api, race)
    assert "We found 1 photo of you from Lahore Run." in mail[0].text_body


def test_only_a_link_we_signed_stops_emails(api, race, mail, settings):
    race.runner("one@example.invalid")
    send(api, race)
    token = stop_link(mail[0])
    version, key, signature = token.split(".")
    guessed = photo_emails.stop_token(b"", photo_emails.decode(key))
    credentials = Credentials(settings)
    session, _ = credentials.issue(ORG_A, race.id, uuid4())
    auth = ParticipantAuth(api.app.state.db, credentials)
    handle = auth.encode_handle(auth._new_handle(race.id))
    flipped = signature[:-2] + ("A" if signature[-2] != "A" else "B") + signature[-1]
    for bad in (
        "x",
        "a.b.c",
        "....",
        f"{version}.{key}",
        f"{version}.{key}.{flipped}",
        f"{version}.{key}.",
        f"{version}.other.{key}.{signature}",
        f"v1.{key}.{signature}",
        f"{version}.{key[:-4]}.{signature}",
        guessed,
        session,
        handle,
    ):
        assert api.post(STOP, json={"token": bad}, headers=ORIGIN).status_code in {404, 422}, bad
    assert sql("SELECT count(*) FROM marathon.photo_email_stops")[0][0] == 0
    assert api.post(STOP, json={"token": token}).status_code == 403  # not from the website
    assert api.post(STOP, json={"token": token}, headers=ORIGIN).status_code == 204
    # A stop link is no session, and a sign-in handle stays one.
    api.cookies.set("participant_session", token, path="/v1/participant")
    assert api.get("/v1/participant/me").status_code == 401
    api.cookies.clear()


def test_changing_the_signing_key_breaks_no_link_already_sent(settings, seeded, api, race, mail):
    race.runner("one@example.invalid")
    send(api, race)
    keys = {"another": SecretStr("n" * 48)}
    changed = settings.model_copy(update={"locator_keys": keys, "locator_active_kid": "another"})
    app = create_app(changed, verifier=TestVerifier(), email_sender=mail)
    with TestClient(app, base_url="https://testserver") as client:
        body = {"token": stop_link(mail[0])}
        assert client.post(STOP, json=body, headers=ORIGIN).status_code == 204
    assert sql("SELECT count(*) FROM marathon.photo_email_stops")[0][0] == 1


def ses(settings, client=None):
    config = settings.model_copy(update={"email_sender_address": "no-reply@example.invalid"})
    return SesEmailSender(config, client)


def test_ses_is_handed_such_an_email_once_even_when_its_answer_gets_lost(settings, monkeypatch):
    """A real client against a provider that takes each request and hangs up without an answer."""
    taken = []
    with socket.create_server(("127.0.0.1", 0)) as server:
        address = f"http://127.0.0.1:{server.getsockname()[1]}"

        def provider():
            while True:
                try:
                    connection, _ = server.accept()
                except OSError:
                    return
                with connection:
                    taken.append(connection.recv(65536))

        threading.Thread(target=provider, daemon=True).start()
        client = boto3.client
        monkeypatch.setattr(
            boto3,
            "client",
            lambda *a, **given: client(
                *a,
                **given,
                endpoint_url=address,
                aws_access_key_id="synthetic",
                aws_secret_access_key="synthetic",
            ),
        )
        email_sender._ses_client.cache_clear()
        try:
            with pytest.raises(EmailOutcomeUnknown):
                ses(settings).send(EmailMessage("a@example.invalid", "S", "t", once=True))
        finally:
            email_sender._ses_client.cache_clear()
    assert len(taken) == 1


def refusal(code):
    return aws.ClientError({"ResponseMetadata": {"HTTPStatusCode": code}}, "SendEmail")


@pytest.mark.parametrize(
    ("error", "unknown"),
    [
        (refusal(400), False),
        (refusal(429), False),
        (refusal(500), True),
        (refusal(503), True),
        (aws.EndpointConnectionError(endpoint_url="x"), False),
        (aws.ConnectTimeoutError(endpoint_url="x"), False),
        (aws.NoCredentialsError(), False),
        (aws.ReadTimeoutError(endpoint_url="x"), True),
        (aws.ConnectionClosedError(endpoint_url="x"), True),
        (aws.SSLError(endpoint_url="x", error="x"), True),
        (RuntimeError("a@example.invalid"), True),
    ],
)
def test_only_an_email_that_certainly_was_not_accepted_counts_as_failed(settings, error, unknown):
    class Ses:
        def send_email(self, **request):
            raise error

    with pytest.raises(EmailDeliveryError) as caught:
        ses(settings, Ses()).send(EmailMessage("a@example.invalid", "S", "t", once=True))
    assert (caught.type is EmailOutcomeUnknown) == unknown and "invalid" not in str(caught.value)
    # Sign-in codes keep their one kind of failure.
    with pytest.raises(EmailDeliveryError) as caught:
        ses(settings, Ses()).send(EmailMessage("a@example.invalid", "S", "t"))
    assert caught.type is EmailDeliveryError


def test_ses_gets_the_html_and_headers_only_when_given(settings):
    class Ses:
        requests: list[dict] = []

        def send_email(self, **request):
            self.requests.append(request)

    sender = ses(settings, Ses())
    extra = (("List-Unsubscribe", "<https://example.invalid/x>"),)
    sender.send(EmailMessage("a@example.invalid", "S", "t", html_body="<p>t</p>", headers=extra))
    sender.send(EmailMessage("a@example.invalid", "S", "t"))
    full, plain = (request["Content"]["Simple"] for request in Ses.requests)
    assert full["Body"] == {
        "Text": {"Data": "t", "Charset": "UTF-8"},
        "Html": {"Data": "<p>t</p>", "Charset": "UTF-8"},
    }
    assert full["Headers"] == [{"Name": "List-Unsubscribe", "Value": "<https://example.invalid/x>"}]
    assert plain.keys() == {"Subject", "Body"} and plain["Body"].keys() == {"Text"}
    for bad in ("a\r\nBcc: x@example.invalid", "a\nb", "é", ""):
        with pytest.raises(ValueError):
            EmailMessage("a@example.invalid", "S", "t", headers=(("X-Test", bad),))
