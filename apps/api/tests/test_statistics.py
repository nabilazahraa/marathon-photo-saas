"""P6-065 daily totals: counting from the website and sign-in, and the admin's read."""

# ruff: noqa: F811 -- imported pytest fixtures are resolved by their argument names.

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A, REG_A
from pydantic import SecretStr
from test_admin import (  # noqa: F401 - shared real-PostgreSQL fixtures
    admin_client,
    headers,
    platform_admin,
    provisioner,
    sql,
)
from test_contract_v0_4 import assert_valid, response_schema
from test_participant_otp import (  # noqa: F401 - fixtures
    EVENT_DRAFT,
    otp_client,
    otp_world,
    outbox,
    owner,
    sign_in,
    submit,
    wrong,
)

from marathon_api import statistics

COUNTS = "/v1/statistics/counts"
READ = "/v1/admin/statistics"
TODAY = datetime.now(ZoneInfo("Asia/Karachi")).date()


@pytest.fixture(autouse=True)
def no_totals(seeded):
    sql("DELETE FROM marathon.daily_statistics")
    yield
    sql("DELETE FROM marathon.daily_statistics")


def totals():
    return sql(
        "SELECT metric, event_id, source, total FROM marathon.daily_statistics "
        "ORDER BY metric, event_id, source"
    )


def put(day, metric, event_id, source, total):
    sql(
        "INSERT INTO marathon.daily_statistics VALUES (%s,%s,%s,%s,%s)",
        (day, metric, event_id, source, total),
    )


def read(client, **params):
    response = client.get(READ, params=params, headers=headers())
    assert response.status_code == 200, response.text
    assert_valid(response.json(), response_schema("get", "/admin/statistics", 200))
    return response.json()


def test_the_website_counts_visits_event_pages_and_galleries(otp_client):
    for body in (
        {"kind": "visit", "source": "instagram"},
        {"kind": "visit", "source": "instagram"},
        {"kind": "event_page", "eventId": str(EVENT_A), "source": "instagram"},
        {"kind": "gallery", "eventId": str(EVENT_A)},
    ):
        response = otp_client.post(COUNTS, json=body)
        assert response.status_code == 204 and response.content == b""
        assert "set-cookie" not in response.headers
    assert totals() == [
        ("event_page", EVENT_A, "instagram", 1),
        ("gallery", EVENT_A, None, 1),
        ("visit", None, "instagram", 2),
    ]


def test_an_event_that_is_not_public_answers_the_same_and_counts_nothing(otp_client):
    for event_id in (EVENT_DRAFT, uuid4()):
        body = {"kind": "gallery", "eventId": str(event_id)}
        assert otp_client.post(COUNTS, json=body).status_code == 204
    assert totals() == []


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "visit"},
        {"kind": "visit", "source": "https://example.invalid/?q=runner"},
        {"kind": "visit", "source": "google", "eventId": str(EVENT_A)},
        {"kind": "event_page", "source": "google"},
        {"kind": "gallery", "eventId": str(EVENT_A), "source": "google"},
        {"kind": "sign_in", "eventId": str(EVENT_A)},
        {"kind": "visit", "source": "google", "page": "/events"},
        {"kind": "visit", "source": "google", "total": 50},
    ],
)
def test_nothing_but_the_listed_values_is_accepted(otp_client, body):
    assert otp_client.post(COUNTS, json=body).status_code == 422
    assert totals() == []


def test_another_website_cannot_count(otp_client):
    body = {"kind": "visit", "source": "google"}
    response = otp_client.post(COUNTS, json=body, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert totals() == []


def test_one_address_and_everyone_together_are_capped(otp_client, monkeypatch):
    monkeypatch.setattr(statistics, "SOURCE_COUNTS_PER_HOUR", 2)
    monkeypatch.setattr(statistics, "TOTAL_COUNTS_PER_HOUR", 5)
    secret = "s" * 40
    otp_client.app.state.context.config.participant_proxy_secret = SecretStr(secret)
    try:
        for address in ("192.0.2.1",) * 4 + ("192.0.2.2", "192.0.2.3", "192.0.2.4", "192.0.2.5"):
            response = otp_client.post(
                COUNTS,
                json={"kind": "visit", "source": "unknown"},
                headers={"X-Marathon-Proxy-Secret": secret, "X-Marathon-Client-Source": address},
            )
            assert response.status_code == 204
    finally:
        otp_client.app.state.context.config.participant_proxy_secret = None
    assert totals() == [("visit", None, "unknown", 5)]


def test_the_limit_forgets_addresses_when_the_hour_ends(monkeypatch):
    now = [7200.0]
    monkeypatch.setattr(statistics.time, "time", lambda: now[0])
    monkeypatch.setattr(statistics, "SOURCE_COUNTS_PER_HOUR", 1)
    limiter = statistics.CountLimiter()
    assert limiter.allow("client:192.0.2.1") and not limiter.allow("client:192.0.2.1")
    now[0] += 3600
    assert limiter.allow("client:192.0.2.2")
    assert limiter._sources == {"client:192.0.2.2": 1}


def test_counts_at_the_same_moment_are_all_kept(otp_client):
    db = otp_client.app.state.context.db
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: statistics.count(db, "visit", None, "google"), range(40)))
    assert totals() == [("visit", None, "google", 40)]


def test_a_stuck_total_is_given_up_soon(otp_client, caplog):
    db = otp_client.app.state.context.db
    statistics.count(db, "visit", None, "google")
    with owner() as conn, conn.transaction():
        conn.execute("SELECT 1 FROM marathon.daily_statistics FOR UPDATE")
        started = time.monotonic()
        statistics.count(db, "visit", None, "google")
        assert time.monotonic() - started < 2
    assert "a daily total was not counted" in caplog.text
    assert totals() == [("visit", None, "google", 1)]


def test_a_sign_in_is_counted_once_and_a_wrong_code_is_not(otp_client, outbox):
    handle, code = sign_in(otp_client, outbox)
    assert submit(otp_client, handle, wrong(code)).status_code == 401
    assert totals() == []
    assert submit(otp_client, handle, code).status_code == 204
    assert submit(otp_client, handle, code).status_code == 401
    assert totals() == [("sign_in", EVENT_A, None, 1)]


def test_a_failed_count_never_stops_a_sign_in(otp_client, outbox, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("runner@example.invalid")

    handle, code = sign_in(otp_client, outbox)
    monkeypatch.setattr(statistics, "Session", broken)
    with caplog.at_level(logging.DEBUG):
        assert submit(otp_client, handle, code).status_code == 204
    assert otp_client.get("/v1/participant/me").status_code == 200
    assert totals() == []
    assert "a daily total was not counted" in caplog.text
    assert "runner@example.invalid" not in caplog.text


@pytest.mark.parametrize(
    "token,status", [(None, 401), ("owner-a", 403), ("photographer-a", 403), ("stranger", 403)]
)
def test_only_platform_admins_read_the_totals(admin_client, token, status):
    put(TODAY, "visit", None, "google", 7)
    response = admin_client.get(READ, headers=headers(token) if token else {})
    assert response.status_code == status
    assert "visits" not in response.text


def test_before_anything_is_counted(admin_client):
    data = read(admin_client)
    assert data["countingSince"] is None and data["firstDay"] is None
    assert data["lastDay"] == TODAY.isoformat()
    assert data["days"] == data["events"] == data["choices"] == []
    assert data["visits"] == data["ordersStarted"] == 0


def test_totals_for_the_platform_and_for_one_event(admin_client):
    put(TODAY, "visit", None, "google", 5)
    put(TODAY, "visit", None, "unknown", 4)
    put(TODAY - timedelta(days=2), "visit", None, "google", 3)
    put(TODAY - timedelta(days=40), "visit", None, "google", 100)
    put(TODAY, "event_page", EVENT_A, "google", 6)
    put(TODAY, "event_page", EVENT_OTHER, "facebook", 2)
    put(TODAY, "sign_in", EVENT_A, None, 3)
    put(TODAY, "gallery", EVENT_A, None, 2)

    data = read(admin_client)
    assert data["countingSince"] == (TODAY - timedelta(days=40)).isoformat()
    assert data["firstDay"] == (TODAY - timedelta(days=29)).isoformat()
    assert (data["visits"], data["eventPages"], data["signIns"], data["galleries"]) == (12, 8, 3, 2)
    assert len(data["days"]) == 30
    assert [d["visits"] for d in data["days"][-3:]] == [3, 0, 9]
    assert data["sources"] == {
        "unknown": 4,
        "instagram": 0,
        "google": 8,
        "facebook": 0,
        "other": 0,
    }
    assert [(e["id"], e["visits"], e["signIns"], e["galleries"]) for e in data["events"]] == [
        (str(EVENT_A), 6, 3, 2),
        (str(EVENT_OTHER), 2, 0, 0),
    ]
    assert {c["id"] for c in data["choices"]} == {str(EVENT_A), str(EVENT_OTHER)}

    assert read(admin_client, days=90)["visits"] == 112
    assert len(read(admin_client, days=90)["days"]) == 41  # from the first counted day
    assert len(read(admin_client, days=7)["days"]) == 7

    one = read(admin_client, eventId=str(EVENT_OTHER))
    assert (one["visits"], one["eventPages"], one["signIns"]) == (2, 2, 0)
    assert one["sources"]["facebook"] == 2 and one["sources"]["google"] == 0
    assert [e["id"] for e in one["events"]] == [str(EVENT_OTHER)]
    assert len(one["choices"]) == 2


def test_refused_reads(admin_client):
    for params in ({"days": 8}, {"days": "all"}, {"eventId": "x"}):
        assert admin_client.get(READ, params=params, headers=headers()).status_code == 422
    params = {"eventId": str(uuid4())}
    assert admin_client.get(READ, params=params, headers=headers()).status_code == 404


def test_orders_leave_out_test_mode_free_and_uncounted_days(admin_client):
    accounts = {provider: uuid4() for provider in ("payfast", "test")}
    first_day = TODAY - timedelta(days=3)
    put(first_day, "visit", None, "google", 1)
    midnight = datetime.combine(first_day, datetime.min.time(), ZoneInfo("Asia/Karachi"))
    rows = [
        ("payfast", 500, midnight, True),
        ("payfast", 500, datetime.now(ZoneInfo("Asia/Karachi")), False),
        ("payfast", 0, datetime.now(ZoneInfo("Asia/Karachi")), True),
        ("payfast", 500, midnight - timedelta(seconds=1), True),
        ("test", 500, datetime.now(ZoneInfo("Asia/Karachi")), True),
    ]
    orders = []
    try:
        for provider, account in accounts.items():
            sql(
                "INSERT INTO marathon.merchant_accounts(id,organization_id,provider,"
                "provider_merchant_reference) VALUES (%s,%s,%s,%s)",
                (account, ORG_A, provider, f"p6-065-{account}"),
            )
        for provider, total, created, paid in rows:
            orders.append(uuid4())
            sql(
                "INSERT INTO marathon.orders(id,organization_id,event_id,registration_id,"
                "merchant_account_id,order_reference,currency,total_minor,status,created_at,"
                "paid_at) VALUES (%s,%s,%s,%s,%s,%s,'PKR',%s,%s,%s,%s)",
                (
                    orders[-1],
                    ORG_A,
                    EVENT_A,
                    REG_A,
                    accounts[provider],
                    f"P6065-{orders[-1]}",
                    total,
                    "paid" if paid else "pending",
                    created,
                    created if paid else None,
                ),
            )
        data = read(admin_client)
        assert (data["ordersStarted"], data["ordersPaid"]) == (2, 1)
        assert [(e["id"], e["visits"], e["ordersPaid"]) for e in data["events"]] == [
            (str(EVENT_A), 0, 1)
        ]
        assert read(admin_client, eventId=str(EVENT_OTHER))["ordersStarted"] == 0
        for secret in (str(REG_A), "P6065", "payfast"):
            assert secret not in str(data)
    finally:
        sql("DELETE FROM marathon.orders WHERE id=ANY(%s)", (orders,))
        sql(
            "DELETE FROM marathon.merchant_accounts WHERE id=ANY(%s)",
            (list(accounts.values()),),
        )


def test_deleting_an_event_removes_its_totals(seeded):
    event_id = uuid4()
    sql(
        "INSERT INTO marathon.events(id,organization_id,name,slug) VALUES (%s,%s,'Gone',%s)",
        (event_id, ORG_A, f"gone-{event_id}"),
    )
    put(TODAY, "gallery", event_id, None, 1)
    sql("DELETE FROM marathon.events WHERE id=%s", (event_id,))
    assert totals() == []
