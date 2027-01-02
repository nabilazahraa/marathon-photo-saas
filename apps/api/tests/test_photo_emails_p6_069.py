"""P6-069: the "photos ready" email, on real PostgreSQL through restricted LOGINs and RLS.

Nothing is sent: the sender is a fake. Photos, previews and matches are written straight into
the disposable database in the states the gallery tells apart; who counts as having photos is
compared with the gallery's own query.
"""

import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import ORG_A, ORG_B, TestVerifier, approve_events
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from test_admin import ADMIN_USER
from test_events import headers

from marathon_api import photo_emails
from marathon_api.email_sender import EmailDeliveryError, EmailMessage, SesEmailSender
from marathon_api.main import create_app
from marathon_api.participant import Credentials
from marathon_api.participant_auth import ParticipantAuth
from marathon_api.routers.participant_gallery import ELIGIBLE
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
    """Keeps messages, refusing the addresses in `refuse`."""

    def __init__(self):
        super().__init__()
        self.refuse: set[str] = set()
        self.delay = 0.0

    def send(self, message: EmailMessage) -> None:
        time.sleep(self.delay)
        if message.to in self.refuse or "*" in self.refuse:
            raise EmailDeliveryError()
        self.append(message)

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
        on_person=True,
        revision=0,
        active=True,
        published=True,
        preview="completed",
        watermark=WATERMARK_VERSION,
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
            "is_active) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,true)",
            (*scope, match, registration, evidence, None if face else bib, face, face),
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
    response = api.get(url(race), headers=headers(race.token))
    assert response.status_code == 200, response.text
    return response.json()


def send(api, race, *, retry=False, token=None):
    response = api.post(
        f"{url(race)}/batches", json={"retry": retry}, headers=headers(token or race.token)
    )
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


DONE = {"sent": 0, "failed": 0, "finished": True, "stopped": None}


# The switch -------------------------------------------------------------------------------


def test_nothing_goes_out_until_a_platform_admin_sets_a_number(api, races, mail):
    race = races()
    race.runner("one@example.invalid")
    assert status(api, race)["state"] == "off"
    assert send(api, race) == {"sent": 0, "failed": 0, "finished": False, "stopped": "off"}
    for token in ("owner-a", "photographer-a", "stranger"):
        assert limit(api, 5, token).status_code == 403
        assert api.get(SETTING, headers=headers(token)).status_code == 403
    for bad in (-1, 20001, "5x", None):
        assert limit(api, bad).status_code == 422
    assert mail == [] and rows(race) == []
    answer = limit(api, 5)
    assert (answer.status_code, answer.json()) == (200, {"dailyLimit": 5, "usedToday": 0})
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
    assert send(api, first) == {"sent": 2, "failed": 0, "finished": True, "stopped": None}
    # One is left today: one runner is told, the other waits for tomorrow.
    assert send(api, second) == {"sent": 1, "failed": 0, "finished": False, "stopped": None}
    assert send(api, second)["stopped"] == "daily_limit"
    view = status(api, second)
    assert (view["state"], view["sent"], view["waiting"]) == ("daily_limit", 1, 1)
    sql("UPDATE marathon.photo_email_settings SET used_on = used_on - 1")
    assert send(api, second)["sent"] == 1 and len(mail) == 4


# Who is told ------------------------------------------------------------------------------


def test_each_runner_with_photos_is_told_once(api, race, mail):
    one = race.runner("one@example.invalid", photos=1)
    three = race.runner("three@example.invalid", photos=3)
    race.runner("none@example.invalid", photos=0)
    race.runner("left@example.invalid", status="withdrawn")
    assert status(api, race) == {
        "state": "ready",
        "runners": 3,
        "withPhotos": 2,
        "waiting": 2,
        "sending": 0,
        "sent": 0,
        "failed": 0,
        "unsure": 0,
        "canRetry": 0,
        "leftOut": 0,
        "lastSentAt": None,
    }
    assert send(api, race) == {"sent": 2, "failed": 0, "finished": True, "stopped": None}
    assert mail.told() == ["one@example.invalid", "three@example.invalid"]
    after = status(api, race)
    assert (after["waiting"], after["sent"]) == (0, 2) and after["lastSentAt"]

    # Not again: not on a second press, for more photos, or when the runner is added again.
    # (`plain`: a real roster change also has the photos matched again, and no worker runs here.)
    race.photo(one)
    assert send(api, race) == DONE and send(api, race, retry=True) == DONE
    with plain() as write:
        write("UPDATE marathon.registrations SET status='deleted' WHERE id=%s", (one,))
    race.runner("one@example.invalid")
    assert status(api, race)["waiting"] == 0 and send(api, race) == DONE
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
}


def test_having_photos_means_what_it_means_in_the_gallery(api, race, mail):
    db = api.app.state.db
    runners = {}
    for number, (name, (state, _)) in enumerate(CASES.items()):
        runners[name] = race.runner(f"case{number}@example.invalid", photos=0)
        race.photo(runners[name], **state)
    with db.tenant(race.org) as session:
        for name, registration in runners.items():
            shown = session.scalar(
                text("SELECT count(*) " + ELIGIBLE),
                {
                    "org": race.org,
                    "event": race.id,
                    "registration": registration,
                    "watermark": WATERMARK_VERSION,
                },
            )
            assert shown == int(CASES[name][1]), name
    told = {f"case{n}@example.invalid" for n, case in enumerate(CASES.values()) if case[1]}
    assert status(api, race)["withPhotos"] == status(api, race)["waiting"] == len(told) == 3
    assert send(api, race)["sent"] == 3 and set(mail.told()) == told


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
            body = {"retry": False}
            answer = api.post(f"{url(race)}/batches", json=body, headers=headers(token))
            assert answer.status_code == expected
        assert api.get(url(race)).status_code == 401
    finally:
        sql("DELETE FROM marathon.event_staff_assignments WHERE event_id=%s", (race.id,))
    assert mail == [] and rows(race) == []


# When something goes wrong ----------------------------------------------------------------


def test_a_failed_address_does_not_stop_the_others_and_can_be_tried_again(api, race, mail, caplog):
    for name in ("bad", "one", "two"):
        race.runner(f"{name}@example.invalid")
    mail.refuse = {"bad@example.invalid"}
    with caplog.at_level(logging.DEBUG):
        assert send(api, race) == {"sent": 2, "failed": 1, "finished": True, "stopped": None}
    assert "example.invalid" not in caplog.text and "Lahore" not in caplog.text
    view = status(api, race)
    assert (view["failed"], view["canRetry"], view["waiting"]) == (1, 1, 0)
    assert send(api, race) == DONE  # only when asked
    for attempt in (2, 3):
        assert send(api, race, retry=True)["failed"] == 1
        assert rows(race)[0][:2] == ("failed", attempt)
    view = status(api, race)
    assert (view["failed"], view["canRetry"]) == (1, 0)
    mail.refuse = set()
    assert send(api, race, retry=True) == DONE and len(mail) == 2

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
    assert send(api, race) == {"sent": 0, "failed": 3, "finished": False, "stopped": "trouble"}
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
    assert send(api, race) == {**DONE, "sent": 8 - first["sent"]}
    assert len(set(mail.told())) == len(mail) == 8


def test_an_email_whose_outcome_is_unknown_is_sent_again_only_when_asked(
    api, race, mail, monkeypatch
):
    race.runner("one@example.invalid")
    race.runner("two@example.invalid")
    write = photo_emails._write
    monkeypatch.setattr(
        photo_emails, "_write", lambda *a, tried: False if tried else write(*a, tried=tried)
    )
    assert send(api, race) == {"sent": 1, "failed": 0, "finished": False, "stopped": "trouble"}
    monkeypatch.setattr(photo_emails, "_write", write)
    view = status(api, race)
    assert (view["sending"], view["unsure"], view["waiting"]) == (1, 0, 1)
    assert send(api, race)["sent"] == 1  # the other runner
    assert send(api, race) == DONE and send(api, race, retry=True) == DONE
    sql(
        "UPDATE marathon.photo_emails SET updated_at=now()-interval '6 minutes' WHERE event_id=%s",
        (race.id,),
    )
    view = status(api, race)
    assert (view["sending"], view["unsure"], view["canRetry"]) == (0, 1, 1)
    assert send(api, race) == DONE
    assert send(api, race, retry=True)["sent"] == 1 and len(mail) == 3


def test_two_admins_at_once_never_tell_a_runner_twice(api, race, mail):
    race.runners(f"r{n}@example.invalid" for n in range(60))
    mail.delay = 0.002

    def press(_):
        answers = []
        for _ in range(12):
            body = {"retry": False}
            answer = api.post(f"{url(race)}/batches", json=body, headers=headers())
            answers.append(answer.status_code)
            if answer.status_code == 200 and answer.json()["finished"]:
                break
        return answers

    with ThreadPoolExecutor(3) as pool:
        codes = {code for answers in pool.map(press, range(3)) for code in answers}
    while not send(api, race)["finished"]:
        pass
    assert codes <= {200, 503}  # a third press at the same moment is asked to wait
    assert len(mail) == 60 and len(set(mail.told())) == 60
    assert rows(race) == [("sent", 1, 1)] * 60


def test_a_busy_sender_is_a_503(api, race, mail):
    race.runner("one@example.invalid")
    assert photo_emails.SENDING.acquire(blocking=False)
    assert photo_emails.SENDING.acquire(blocking=False)
    try:
        answer = api.post(f"{url(race)}/batches", json={}, headers=headers())
        assert answer.status_code == 503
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
    assert message.reply_to == "hello@fotosho.co"
    link = f"http://localhost:3000/events/{race.id}"
    for part in (f"We found 2 photos of you from {name}.", link, "6-digit code", "Synthetic A"):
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
    version, kid, key, signature = token.split(".")
    credentials = Credentials(settings)
    session, _ = credentials.issue(ORG_A, race.id, uuid4())
    auth = ParticipantAuth(api.app.state.db, credentials)
    handle = auth.encode_handle(auth._new_handle(race.id))
    flipped = signature[:-2] + ("A" if signature[-2] != "A" else "B") + signature[-1]
    for bad in (
        "x",
        "a.b.c",
        "....",
        f"{version}.{kid}.{key}",
        f"{version}.{kid}.{key}.{flipped}",
        f"{version}.other.{key}.{signature}",
        f"v1.{kid}.{key}.{signature}",
        f"{version}.{kid}.{key[:-4]}.{signature}",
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


def test_a_link_signed_with_an_earlier_key_still_works(settings, seeded, api, race, mail):
    race.runner("one@example.invalid")
    send(api, race)
    token = stop_link(mail[0])
    keys = {**settings.locator_keys, "next": SecretStr("n" * 48)}
    rotated = settings.model_copy(update={"locator_keys": keys, "locator_active_kid": "next"})
    app = create_app(rotated, verifier=TestVerifier(), email_sender=mail)
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post(STOP, json={"token": token}, headers=ORIGIN).status_code == 204
    assert sql("SELECT count(*) FROM marathon.photo_email_stops")[0][0] == 1


def test_ses_gets_the_html_and_headers_only_when_given(settings):
    class Ses:
        requests: list[dict] = []

        def send_email(self, **request):
            self.requests.append(request)

    config = settings.model_copy(update={"email_sender_address": "no-reply@example.invalid"})
    sender = SesEmailSender(config, Ses())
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
