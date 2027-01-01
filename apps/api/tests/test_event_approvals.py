"""P6-067: approval of first events, banners and logos, and hiding one event, over the API."""

import os
from uuid import uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_A, ORG_B, TestVerifier
from fastapi.testclient import TestClient
from test_admin import ADMIN_USER as ADMIN
from test_events import JPEG, PNG, headers
from test_foundation import stub_sign_in

from marathon_api.email_sender import InMemoryEmailSender
from marathon_api.main import create_app

SEEDED = [EVENT_A, EVENT_B, EVENT_OTHER]
QUEUE = "/v1/admin/approvals"
EVENT_V, IMAGE_V = "0" * 32, "0" * 16  # well-formed versions of nothing


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def mail(settings):
    return InMemoryEmailSender(settings)


@pytest.fixture
def api(settings, seeded, tmp_path, mail):
    created_admin = not sql("SELECT 1 FROM marathon.app_users WHERE auth_subject='platform-admin'")
    if created_admin:
        sql(
            "INSERT INTO marathon.app_users(id,auth_subject,email_normalized) "
            "VALUES (%s,'platform-admin','platform-admin@example.invalid')",
            (ADMIN,),
        )
        sql("INSERT INTO marathon.platform_admins(user_id) VALUES (%s)", (ADMIN,))
    sql("DELETE FROM marathon.participant_auth_rate_limits")
    app = create_app(
        settings.model_copy(update={"branding_storage_dir": str(tmp_path)}),
        verifier=TestVerifier(),
        email_sender=mail,
    )
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    created = "SELECT id FROM marathon.events WHERE id <> ALL(%s)"
    sql("DELETE FROM marathon.participant_sessions WHERE event_id=%s", (EVENT_A,))
    sql(f"DELETE FROM marathon.audit_events WHERE event_id IN ({created})", (SEEDED,))
    sql(f"DELETE FROM marathon.event_staff_assignments WHERE event_id IN ({created})", (SEEDED,))
    sql("DELETE FROM marathon.events WHERE id <> ALL(%s)", (SEEDED,))
    sql(
        "UPDATE marathon.events SET status='draft', published_at=NULL, "
        "logo_object_key=NULL, cover_object_key=NULL"
    )
    sql("DELETE FROM marathon.event_reviews")


def new_event(api, *, publish=True, org=ORG_A, token="owner-a", name="First Run"):
    body = {
        "id": str(uuid4()),
        "organizationId": str(org),
        "name": name,
        "slug": f"appr-{uuid4().hex[:8]}",
        "startsAt": "2027-02-01T04:00:00Z",
    }
    assert api.post("/v1/organizer/events", json=body, headers=headers(token)).status_code == 201
    if publish:
        set_status(api, body["id"], "published", token)
    return body["id"]


def set_status(api, event_id, status, token="owner-a"):
    path = f"/v1/organizer/events/{event_id}/status"
    response = api.post(path, json={"status": status}, headers=headers(token))
    assert response.status_code == 200, response.text
    return response.json()


def upload(api, event_id, kind, data=PNG, content_type="image/png"):
    response = api.put(
        f"/v1/organizer/events/{event_id}/branding/{kind}",
        content=data,
        headers={**headers(), "Content-Type": content_type},
    )
    assert response.status_code == 200, response.text
    return response.json()


def waiting(api, event_id):
    response = api.get(QUEUE, headers=headers("platform-admin"))
    assert response.status_code == 200, response.text
    assert "branding/" not in response.text
    return next((i for i in response.json()["items"] if i["eventId"] == event_id), None)


def decide(api, event_id, part, version, *, reason=None, note=None, token="platform-admin"):
    body = {"versions": {part: version}, "approve": reason is None}
    if reason:
        body["reason"] = reason
    if note is not None:
        body["note"] = note
    return api.post(f"{QUEUE}/{event_id}/decisions", json=body, headers=headers(token))


def listed(api, event_id):
    return event_id in [i["id"] for i in api.get("/v1/events").json()["items"]]


def review(api, event_id):
    return api.get(f"/v1/organizer/events/{event_id}", headers=headers()).json()["review"]


def hide(api, event_id, hidden, token="platform-admin"):
    return api.put(
        f"/v1/admin/events/{event_id}/visibility", json={"hidden": hidden}, headers=headers(token)
    )


def test_a_first_event_waits_then_is_listed(api, mail):
    event_id = new_event(api)
    assert not listed(api, event_id)
    assert api.get(f"/v1/events/{event_id}").status_code == 200  # opens by its link
    assert review(api, event_id)["listing"]["status"] == "pending"
    notice = mail.sent[-1]
    assert notice.to == "hello@fotosho.co" and "First Run" in notice.subject

    row = waiting(api, event_id)
    assert (row["organizationName"], row["ownerEmail"]) == ("Synthetic A", "a@example.invalid")
    assert row["logoVersion"] is None and row["coverVersion"] is None
    # What the admin saw has changed: refused, nothing decided.
    api.patch(f"/v1/organizer/events/{event_id}", json={"name": "Renamed"}, headers=headers())
    assert decide(api, event_id, "event", row["listingVersion"]).status_code == 409
    assert not listed(api, event_id)

    row = waiting(api, event_id)
    answer = decide(api, event_id, "event", row["listingVersion"])
    assert (answer.status_code, answer.json()) == (200, {"ownerEmailed": True})
    assert listed(api, event_id) and waiting(api, event_id) is None
    told = mail.sent[-1]
    assert told.to == "a@example.invalid" and told.subject.startswith("Approved")
    assert f"/dashboard/o/{ORG_A}/events/{event_id}" in told.text_body
    assert decide(api, event_id, "event", row["listingVersion"]).status_code == 409

    # The next event of a checked organization needs no approval.
    assert listed(api, new_event(api, name="Second Run"))


def test_a_refused_event_says_why_and_comes_back_when_corrected(api, mail):
    event_id = new_event(api)
    row = waiting(api, event_id)
    note = "Please use the race's real name.\nThank you."
    assert (
        decide(
            api, event_id, "event", row["listingVersion"], reason="test_event", note=note
        ).status_code
        == 200
    )
    listing = review(api, event_id)["listing"]
    assert (listing["status"], listing["reason"], listing["note"]) == (
        "rejected",
        "test_event",
        note,
    )
    # The reason and the note are for managers, not for assigned photographers.
    assigned = sql(
        "INSERT INTO marathon.event_staff_assignments"
        "(id,organization_id,event_id,membership_id,event_role) "
        "SELECT %s,organization_id,%s,id,'photographer' FROM marathon.organization_memberships "
        "WHERE role='photographer' AND organization_id=%s RETURNING id",
        (uuid4(), event_id, ORG_A),
    )
    assert assigned
    path = "/v1/organizer/events"
    for seen in (
        api.get(f"{path}/{event_id}", headers=headers("photographer-a")).json(),
        next(
            e
            for e in api.get(
                path, params={"organizationId": str(ORG_A)}, headers=headers("photographer-a")
            ).json()["items"]
            if e["id"] == event_id
        ),
    ):
        assert seen["review"]["listing"]["status"] == "rejected"
        listing = seen["review"]["listing"]
        assert (listing["reason"], listing["note"]) == (None, None)
    assert note in mail.sent[-1].text_body and "test event" in mail.sent[-1].text_body
    assert waiting(api, event_id) is None and not listed(api, event_id)
    corrected = api.patch(
        f"/v1/organizer/events/{event_id}", json={"name": "City Run"}, headers=headers()
    )
    assert corrected.json()["review"]["listing"] == {
        "status": "pending",
        "reason": None,
        "note": None,
        "earlierPublic": False,
    }
    assert waiting(api, event_id)["name"] == "City Run"


def test_a_line_break_counts_once_in_a_note(api):
    event_id = new_event(api)
    version = waiting(api, event_id)["listingVersion"]
    refuse = lambda note: (
        decide(  # noqa: E731
            api, event_id, "event", version, reason="test_event", note=note
        ).status_code
    )
    assert refuse("x" * 501) == 422
    assert refuse("\r\n".join(["x" * 24] * 20)) == 200  # 499 characters, 518 as sent
    assert review(api, event_id)["listing"]["note"] == "\n".join(["x" * 24] * 20)


def test_a_banner_is_public_only_once_approved(api, tmp_path):
    event_id = new_event(api)
    decide(api, event_id, "event", waiting(api, event_id)["listingVersion"])
    files = lambda: sorted(p.name for p in tmp_path.rglob("cover-*"))  # noqa: E731
    public = f"/v1/events/{event_id}/branding/cover"
    admin_image = f"{QUEUE}/{event_id}/images/cover"

    assert upload(api, event_id, "cover")["review"]["cover"]["status"] == "pending"
    assert api.get(public).status_code == 404
    assert api.get(f"/v1/events/{event_id}").json()["hasCover"] is False
    assert listed(api, event_id)
    seen = api.get(admin_image, headers=headers("platform-admin"))
    assert seen.status_code == 200 and seen.content[:4] == PNG[:4]
    assert (
        api.get(admin_image, params={"current": True}, headers=headers("platform-admin"))
    ).status_code == 404
    first = waiting(api, event_id)["coverVersion"]
    assert decide(api, event_id, "cover", first).status_code == 200
    assert api.get(public).content[:4] == PNG[:4]
    assert api.get(f"/v1/events/{event_id}").json()["coverVersion"] == first

    # A new banner waits; runners keep the approved one, and its file stays.
    state = upload(api, event_id, "cover", JPEG, "image/jpeg")["review"]["cover"]
    assert (state["status"], state["earlierPublic"]) == ("pending", True)
    assert api.get(public).content[:4] == PNG[:4] and len(files()) == 2
    row = waiting(api, event_id)
    assert row["currentCoverVersion"] == first
    assert decide(api, event_id, "cover", first).status_code == 409  # not the one that waits
    refused = decide(api, event_id, "cover", row["coverVersion"], reason="quality")
    assert refused.status_code == 200
    state = review(api, event_id)["cover"]
    assert (state["status"], state["reason"], state["earlierPublic"]) == (
        "rejected",
        "quality",
        True,
    )
    assert api.get(public).content[:4] == PNG[:4]

    # Its replacement is approved: the refused and the replaced files are gone.
    upload(api, event_id, "cover", JPEG, "image/jpeg")
    assert len(files()) == 2
    assert decide(api, event_id, "cover", waiting(api, event_id)["coverVersion"]).status_code == 200
    assert api.get(public).content[:3] == JPEG[:3] and len(files()) == 1

    # Removing takes the waiting and the public one away together.
    upload(api, event_id, "cover")
    removed = api.delete(f"/v1/organizer/events/{event_id}/branding/cover", headers=headers())
    assert removed.json()["review"]["cover"]["status"] == "none"
    assert api.get(public).status_code == 404 and files() == []


def test_a_draft_image_waits_only_once_the_event_is_published(api, mail):
    event_id = new_event(api, publish=False)
    upload(api, event_id, "logo")
    assert waiting(api, event_id) is None and mail.sent == []
    set_status(api, event_id, "published")
    row = waiting(api, event_id)
    assert row["listingVersion"] and row["logoVersion"]
    assert "- event\n- logo" in mail.sent[-1].text_body
    upload(api, event_id, "cover")  # at most one notice an hour for one event
    assert len(mail.sent) == 1
    # Taken back: nothing waits, and the admin cannot decide about a draft.
    set_status(api, event_id, "draft")
    assert waiting(api, event_id) is None
    assert decide(api, event_id, "logo", row["logoVersion"]).status_code == 409


def test_a_hidden_event_is_gone_for_runners_until_shown(api, settings):
    set_date = "UPDATE marathon.events SET starts_at=now(), status='published', published_at=now()"
    sql(f"{set_date} WHERE id=%s", (EVENT_A,))
    event_id = str(EVENT_A)
    stub_sign_in(api, settings)
    assert api.get("/v1/participant/me").status_code == 200

    assert hide(api, event_id, True).json() == {"hidden": True}
    assert api.get("/v1/participant/me").status_code == 401
    assert api.get(f"/v1/events/{event_id}").status_code == 404
    assert not listed(api, event_id)
    assert review(api, event_id)["hidden"] is True
    # Publishing again does not undo it.
    set_status(api, event_id, "draft")
    set_status(api, event_id, "published")
    assert api.get(f"/v1/events/{event_id}").status_code == 404
    row = next(
        i
        for i in api.get("/v1/admin/events", headers=headers("platform-admin")).json()["items"]
        if i["id"] == event_id
    )
    assert row["hidden"] is True
    detail = api.get(f"/v1/admin/events/{event_id}", headers=headers("platform-admin")).json()
    assert detail["event"]["hidden"] is True

    assert hide(api, event_id, False).json() == {"hidden": False}
    assert api.get(f"/v1/events/{event_id}").status_code == 200
    assert api.get("/v1/participant/me").status_code == 200


def test_only_platform_admins_may_look_decide_or_hide(api):
    event_id = new_event(api)
    upload(api, event_id, "cover")
    row = waiting(api, event_id)
    for token in ("owner-a", "owner-b", "photographer-a"):
        assert api.get(QUEUE, headers=headers(token)).status_code == 403
        assert decide(api, event_id, "event", row["listingVersion"], token=token).status_code == 403
        assert hide(api, event_id, True, token=token).status_code == 403
        image = api.get(f"{QUEUE}/{event_id}/images/cover", headers=headers(token))
        assert image.status_code == 403
    assert api.get(QUEUE).status_code == 401
    assert hide(api, str(uuid4()), True).status_code == 404
    assert decide(api, str(uuid4()), "event", "0" * 32).status_code == 404
    assert not listed(api, event_id)


@pytest.mark.parametrize(
    "body",
    [
        {"versions": {"event": EVENT_V}, "approve": False},
        {"versions": {"event": EVENT_V}, "approve": False, "reason": "quality"},
        {"versions": {"cover": IMAGE_V}, "approve": False, "reason": "test_event"},
        {
            "versions": {"event": EVENT_V, "cover": IMAGE_V},
            "approve": False,
            "reason": "unsuitable",
        },
        {"versions": {"event": EVENT_V}, "approve": True, "reason": "test_event"},
        {"versions": {"event": EVENT_V}, "approve": True, "note": "hello"},
        {
            "versions": {"event": EVENT_V},
            "approve": False,
            "reason": "test_event",
            "note": "x" * 501,
        },
        {"versions": {"banner": IMAGE_V}, "approve": True},
        {"versions": {"cover": EVENT_V}, "approve": True},
        {"versions": {}, "approve": True},
    ],
)
def test_a_malformed_decision_is_refused(api, body):
    response = api.post(
        f"{QUEUE}/{uuid4()}/decisions", json=body, headers=headers("platform-admin")
    )
    assert response.status_code == 422


def test_an_event_and_its_images_are_approved_together_or_not_at_all(api, mail):
    event_id = new_event(api, publish=False)
    upload(api, event_id, "cover")
    set_status(api, event_id, "published")
    row = waiting(api, event_id)
    versions = {"event": row["listingVersion"], "cover": row["coverVersion"]}

    def approve(sent):
        return api.post(
            f"{QUEUE}/{event_id}/decisions",
            json={"versions": sent, "approve": True},
            headers=headers("platform-admin"),
        ).status_code

    assert approve({**versions, "cover": IMAGE_V}) == 409
    assert not listed(api, event_id)  # the event alone was not approved
    before = len(mail.sent)
    assert approve(versions) == 200
    assert listed(api, event_id)
    assert api.get(f"/v1/events/{event_id}").json()["hasCover"] is True
    assert len(mail.sent) == before + 1  # one email about both
    assert "your event and banner" in mail.sent[-1].subject


def test_a_failed_email_never_undoes_or_blocks_the_change(api, mail, monkeypatch, caplog):
    def fail(message):
        raise RuntimeError(message.to)

    monkeypatch.setattr(mail, "send", fail)
    event_id = new_event(api)
    answer = decide(api, event_id, "event", waiting(api, event_id)["listingVersion"])
    assert (answer.status_code, answer.json()) == (200, {"ownerEmailed": False})
    assert listed(api, event_id)
    assert "example.invalid" not in caplog.text and "hello@" not in caplog.text


def test_an_organization_never_checks_for_another(api):
    decide(api, a := new_event(api), "event", waiting(api, a)["listingVersion"])
    b = new_event(api, org=ORG_B, token="owner-b", name="B Run")
    assert listed(api, a) and not listed(api, b)
