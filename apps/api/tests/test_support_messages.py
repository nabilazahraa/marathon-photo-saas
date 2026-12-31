"""P6-063 help message form, on real PostgreSQL. Nothing is sent: the sender is a fake."""

import logging
from uuid import uuid4

import pytest
from conftest import EVENT_A, TestVerifier
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.exc import OperationalError
from test_participant_otp import (  # noqa: F401 - otp_world is a fixture
    EVENT_DRAFT,
    ORIGIN,
    BrokenSender,
    Outbox,
    otp_world,
    owner,
)

from marathon_api import participant_auth
from marathon_api.main import create_app
from marathon_api.routers import support
from marathon_api.schemas_support import SupportMessageRequest

URL = "/v1/support/messages"
EMAIL = "visitor@example.invalid"
BODY = {"email": EMAIL, "topic": "payment", "message": "I paid but there is no download."}


def client(settings, sender, **headers):
    app = create_app(settings, verifier=TestVerifier(), email_sender=sender)
    return TestClient(app, base_url="https://testserver", headers={"Origin": ORIGIN} | headers)


@pytest.fixture
def outbox():
    return Outbox()


@pytest.fixture
def web(settings, otp_world, outbox):  # noqa: F811
    with client(settings, outbox) as c:
        yield c


def test_a_message_goes_only_to_the_help_address_with_the_sender_as_reply_to(web, outbox):
    body = BODY | {
        "eventId": str(EVENT_A),
        "eventName": "ignored when the id is known",
        "bibNumber": "0042",
        "orderReference": "FS-1234",
    }
    response = web.post(URL, json=body)
    assert response.status_code == 204 and response.content == b""
    assert len(outbox) == 1
    message = outbox[0].message
    assert message.to == "hello@fotosho.co" and message.reply_to == EMAIL
    assert message.subject == "Help form: Payment or download"
    with owner() as conn:
        name = conn.execute("SELECT name FROM marathon.events WHERE id=%s", (EVENT_A,)).fetchone()[
            0
        ]
    assert f"Event: {name} ({EVENT_A})" in message.text_body
    assert "ignored when" not in message.text_body
    for expected in ("not checked", "0042", "FS-1234", EMAIL, BODY["message"]):
        assert expected in message.text_body.replace("Nothing below is checked", "not checked")


def test_an_unpublished_or_unknown_event_is_not_named(web, outbox):
    for event_id in (EVENT_DRAFT, uuid4()):
        assert web.post(URL, json=BODY | {"eventId": str(event_id)}).status_code == 204
        assert "Event" not in outbox[-1].message.text_body
        assert "Draft" not in outbox[-1].message.text_body


def test_the_message_still_goes_when_the_event_cannot_be_looked_up(web, outbox, monkeypatch):
    class Broken:
        def connect(self):
            raise OperationalError("SELECT", {}, Exception("down"))

        def dispose(self):
            pass

    monkeypatch.setattr(web.app.state.context.db, "public", Broken())
    assert web.post(URL, json=BODY | {"eventId": str(EVENT_A)}).status_code == 204
    assert (
        BODY["message"] in outbox[0].message.text_body
        and "Event" not in outbox[0].message.text_body
    )


def test_a_typed_event_is_marked_as_typed(web, outbox):
    assert web.post(URL, json=BODY | {"eventName": "Sea View 10K"}).status_code == 204
    assert "Event (typed by the sender): Sea View 10K" in outbox[0].message.text_body


@pytest.mark.parametrize(
    "change",
    [
        {"email": "visitor"},
        {"email": "a@example.invalid, b@example.invalid"},
        {"email": "Name <a@example.invalid>"},
        {"email": "a@example.invalid\r\nBcc: b@example.invalid"},
        {"email": "a@example.invalid\n.b"},
        {"email": "vis\u00eftor@example.invalid"},
        {"email": "a" * 250 + "@example.invalid"},
        {"topic": "refund me"},
        {"message": " \n\t "},
        {"message": "\x00\x07"},
        {"message": "x" * 4001},
        {"eventName": "Race\nOrder (sent by the page): 1"},
        {"bibNumber": "1\u2028From: x"},
        {"orderReference": "x" * 65},
        {"eventId": "not-a-uuid"},
        {"to": "someone@example.invalid"},
    ],
)
def test_bad_input_is_refused_and_sends_nothing(web, outbox, change):
    assert web.post(URL, json=BODY | change).status_code == 422
    assert outbox == []


def test_control_characters_are_dropped_from_the_message():
    kept = SupportMessageRequest.model_validate(
        BODY | {"message": "one\r\ntwo\x00\x1b[2J\u202ethree"}
    )
    assert kept.message == "one\ntwo[2Jthree"
    with pytest.raises(ValidationError):
        SupportMessageRequest.model_validate({"email": EMAIL, "topic": "other"})


def test_pasted_spaces_and_joiners_are_kept_readable():
    typed = {
        "message": "Rs\u00a0500\u3000paid \u0645\u06cc\u200c\u0631\u0648\u062f",
        "eventName": "Karachi\u00a0Marathon",
        "bibNumber": "\u00a0",
    }
    kept = SupportMessageRequest.model_validate(BODY | typed)
    assert kept.message == "Rs 500 paid \u0645\u06cc\u200c\u0631\u0648\u062f"
    assert kept.event_name == "Karachi Marathon" and kept.bib_number is None
    with pytest.raises(ValidationError):
        SupportMessageRequest.model_validate(BODY | {"message": "\u200c \u200d"})


def test_other_origins_are_refused(settings, otp_world, outbox):  # noqa: F811
    for origin in ("https://elsewhere.invalid", ""):
        with client(settings, outbox, Origin=origin) as c:
            assert c.post(URL, json=BODY).status_code == 403
    assert outbox == []


def test_one_source_is_limited_whatever_email_it_types(web, outbox):
    for n in range(support.SOURCE_MESSAGES_PER_HOUR):
        assert web.post(URL, json=BODY | {"email": f"v{n}@example.invalid"}).status_code == 204
    assert web.post(URL, json=BODY | {"email": "new@example.invalid"}).status_code == 429
    assert len(outbox) == support.SOURCE_MESSAGES_PER_HOUR


@pytest.fixture
def proxied(settings, otp_world, outbox):  # noqa: F811
    secret = "synthetic-proxy-secret-for-tests-0123456789"
    config = settings.model_copy(update={"participant_proxy_secret": SecretStr(secret)})
    with client(config, outbox, **{"X-Marathon-Proxy-Secret": secret}) as c:
        yield c


def test_one_email_is_limited_from_many_sources(proxied, outbox):
    def send(n, email=EMAIL):
        return proxied.post(
            URL, json=BODY | {"email": email}, headers={"X-Marathon-Client-Source": f"192.0.2.{n}"}
        ).status_code

    for n in range(support.EMAIL_MESSAGES_PER_HOUR):
        assert send(n, EMAIL.upper() if n % 2 else EMAIL) == 204
    assert send(100) == 429
    assert send(101, "other@example.invalid") == 204


def test_all_senders_together_are_limited(proxied, outbox, monkeypatch):
    monkeypatch.setattr(support, "TOTAL_MESSAGES_PER_HOUR", 3)
    codes = [
        proxied.post(
            URL,
            json=BODY | {"email": f"t{n}@example.invalid"},
            headers={"X-Marathon-Client-Source": f"198.51.100.{n}"},
        ).status_code
        for n in range(5)
    ]
    assert codes == [204, 204, 204, 429, 429] and len(outbox) == 3


def test_the_help_form_does_not_use_up_sign_in_limits(web, outbox, monkeypatch):
    # Below the number of help messages, so counting them together would refuse the code.
    monkeypatch.setattr(participant_auth, "SOURCE_REQUESTS_PER_HOUR", 2)
    monkeypatch.setattr(participant_auth, "EMAIL_REQUESTS_PER_HOUR", 2)
    for _ in range(support.SOURCE_MESSAGES_PER_HOUR + 1):
        web.post(URL, json=BODY)
    answer = web.post(
        "/v1/participant/auth/challenges",
        json={"eventId": str(EVENT_A), "registeredEmail": EMAIL},
    )
    assert answer.status_code == 202


def test_a_failed_delivery_is_reported_and_never_logged(settings, otp_world, caplog):  # noqa: F811
    with caplog.at_level(logging.DEBUG), client(settings, BrokenSender()) as c:
        response = c.post(URL, json=BODY)
    assert response.status_code == 503
    for private in (EMAIL, BODY["message"], "provider said no", "hello@"):
        assert private not in caplog.text and private not in response.text


def test_without_a_sender_the_form_is_unavailable(settings, otp_world):  # noqa: F811
    with client(settings, None) as c:
        c.app.state.context = type(c.app.state.context)(
            **{**vars(c.app.state.context), "email_sender": None}
        )
        assert c.post(URL, json=BODY).status_code == 503
