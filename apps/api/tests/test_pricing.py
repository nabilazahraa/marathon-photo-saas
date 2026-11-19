"""Pricing and usage/allowance visibility (P2-011) through the scoped app LOGIN role."""

import os
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import EVENT_A, EVENT_OTHER, ORG_A

BILLING_USER = UUID("11000000-0000-4000-8000-0000000000b1")
BILLING_MEMBERSHIP = UUID("12000000-0000-4000-8000-0000000000b1")
OWNER_A_MEMBERSHIP = UUID("12000000-0000-4000-8000-000000000001")
PRICING = f"/v1/organizer/events/{EVENT_A}/pricing"
USAGE = f"/v1/organizer/events/{EVENT_A}/usage"


def headers(token="owner-a"):
    return {"Authorization": f"Bearer {token}"}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


@pytest.fixture
def billing_client(client):
    sql("DELETE FROM marathon.event_fee_contracts WHERE event_id = %s", (EVENT_A,))
    sql(
        "INSERT INTO marathon.app_users(id, auth_subject, email_normalized) "
        "VALUES (%s, 'billing-a', 'billing-a@example.invalid') ON CONFLICT DO NOTHING",
        (BILLING_USER,),
    )
    sql(
        "INSERT INTO marathon.organization_memberships(id, organization_id, user_id, role, status) "
        "VALUES (%s, %s, %s, 'billing', 'active') ON CONFLICT DO NOTHING",
        (BILLING_MEMBERSHIP, ORG_A, BILLING_USER),
    )
    sql(
        "INSERT INTO marathon.event_staff_assignments"
        "(organization_id, event_id, membership_id, event_role) VALUES (%s, %s, %s, 'viewer') "
        "ON CONFLICT DO NOTHING",
        (ORG_A, EVENT_A, BILLING_MEMBERSHIP),
    )
    yield client
    sql("DELETE FROM marathon.photo_usage_events")
    sql("DELETE FROM marathon.photos WHERE event_id = %s", (EVENT_A,))
    sql("DELETE FROM marathon.photo_upload_batches WHERE event_id = %s", (EVENT_A,))
    sql("DELETE FROM marathon.photo_products")
    sql("DELETE FROM marathon.event_fee_contracts WHERE event_id = %s", (EVENT_A,))
    sql(
        "DELETE FROM marathon.event_staff_assignments WHERE membership_id = %s",
        (BILLING_MEMBERSHIP,),
    )
    sql("DELETE FROM marathon.organization_memberships WHERE id = %s", (BILLING_MEMBERSHIP,))


def price_audits():
    return sql(
        "SELECT count(*) FROM marathon.audit_events WHERE event_id=%s AND action='price.changed'",
        (EVENT_A,),
    )[0][0]


def test_billing_access(billing_client):
    for path in [PRICING, USAGE]:
        assert billing_client.get(path, headers=headers("photographer-a")).status_code == 403
        assert billing_client.get(path, headers=headers("owner-b")).status_code == 404
        assert billing_client.get(path, headers=headers("stranger")).status_code == 404
        assert billing_client.get(path, headers=headers("billing-a")).status_code == 200
        other = path.replace(str(EVENT_A), str(EVENT_OTHER))
        assert billing_client.get(other, headers=headers("billing-a")).status_code == 403
    body = {"singlePhoto": {"priceMinor": 100, "currency": "PKR"}}
    assert (
        billing_client.put(PRICING, json=body, headers=headers("photographer-a")).status_code == 403
    )
    assert billing_client.put(PRICING, json=body, headers=headers("billing-a")).status_code == 200
    # Billing members never gain roster access.
    roster = f"/v1/organizer/events/{EVENT_A}/registrations"
    assert billing_client.get(roster, headers=headers("billing-a")).status_code == 403


def test_price_changes_keep_history(billing_client):
    audits_before = price_audits()
    assert billing_client.get(PRICING, headers=headers()).json() == {"items": []}
    single = {"singlePhoto": {"priceMinor": 30000, "currency": "PKR"}}
    assert len(billing_client.put(PRICING, json=single, headers=headers()).json()["items"]) == 1
    both = {
        "singlePhoto": {"priceMinor": 35000, "currency": "PKR"},
        "allEventPhotos": {"priceMinor": 90000, "currency": "PKR"},
    }
    items = {
        i["productKind"]: i
        for i in billing_client.put(PRICING, json=both, headers=headers()).json()["items"]
    }
    assert items["single_photo"]["priceMinor"] == "35000"
    assert items["all_event_photos"]["priceMinor"] == "90000"
    billing_client.put(PRICING, json=both, headers=headers())  # unchanged: no new rows
    assert sql(
        "SELECT product_kind, count(*), count(*) FILTER (WHERE active) "
        "FROM marathon.photo_products "
        "WHERE event_id=%s GROUP BY product_kind ORDER BY product_kind",
        (EVENT_A,),
    ) == [("all_event_photos", 1, 1), ("single_photo", 2, 1)]

    removed = billing_client.put(PRICING, json={"singlePhoto": None}, headers=headers()).json()
    assert [i["productKind"] for i in removed["items"]] == ["all_event_photos"]
    for bad in [
        {},
        {"singlePhoto": {"priceMinor": 1, "currency": "pkr"}},
        {"singlePhoto": {"priceMinor": -1, "currency": "PKR"}},
        {"photoPack": {"priceMinor": 1, "currency": "PKR"}},
    ]:
        assert billing_client.put(PRICING, json=bad, headers=headers()).status_code == 422
    assert price_audits() - audits_before == 4


def test_usage_and_allowance(billing_client):
    empty = billing_client.get(USAGE, headers=headers()).json()
    assert empty["feeContract"] is None and empty["overagePhotoCount"] is None
    assert empty["acceptedPhotoCount"] == 0 and empty["registeredParticipantCount"] == 1

    sql(
        "INSERT INTO marathon.event_fee_contracts(organization_id, event_id, "
        "participant_tier_limit, registered_participant_count, fixed_fee_minor, "
        "included_unique_photo_count, "
        "per_extra_photo_minor, currency) VALUES (%s, %s, 1000, 1, 100, 1, 5, 'PKR')",
        (ORG_A, EVENT_A),
    )
    batch = uuid4()
    sql(
        "INSERT INTO marathon.photo_upload_batches(id, organization_id, event_id, "
        "uploader_membership_id, status) VALUES (%s, %s, %s, %s, 'completed')",
        (batch, ORG_A, EVENT_A, OWNER_A_MEMBERSHIP),
    )
    photos = [uuid4() for _ in range(3)]
    for index, photo in enumerate(photos):
        sql(
            "INSERT INTO marathon.photos(id, organization_id, event_id, upload_batch_id, "
            "original_object_key, original_sha256, byte_size, mime_type, width_px, height_px) "
            "VALUES (%s, %s, %s, %s, %s, %s, 10, 'image/jpeg', 10, 10)",
            (photo, ORG_A, EVENT_A, batch, f"synthetic/{photo}.jpg", bytes([index]) * 32),
        )
        sql(
            "INSERT INTO marathon.photo_usage_events(organization_id, event_id, photo_id, "
            "usage_kind, photo_delta) VALUES (%s, %s, %s, 'accepted_original', 1)",
            (ORG_A, EVENT_A, photo),
        )
    sql(
        "INSERT INTO marathon.photo_usage_events(organization_id, event_id, photo_id, usage_kind, "
        "photo_delta) VALUES (%s, %s, %s, 'reversed_original', -1)",
        (ORG_A, EVENT_A, photos[0]),
    )
    usage = billing_client.get(USAGE, headers=headers("billing-a")).json()
    assert usage["acceptedPhotoCount"] == 2
    assert usage["feeContract"]["includedUniquePhotoCount"] == 1
    assert usage["feeContract"]["status"] == "draft"
    assert (usage["includedPhotosRemaining"], usage["overagePhotoCount"]) == (0, 1)
    assert usage["estimatedOverageMinor"] == "5"
    assert "objectKey" not in str(usage) and "synthetic/" not in str(usage)

    # Exercise serialization after real bigint reads and integer overage arithmetic.
    maximum = 9_223_372_036_854_775_807
    sql(
        "UPDATE marathon.event_fee_contracts SET fixed_fee_minor=%s, "
        "per_extra_photo_minor=%s, included_unique_photo_count=0 WHERE event_id=%s",
        (maximum, maximum, EVENT_A),
    )
    usage = billing_client.get(USAGE, headers=headers("billing-a")).json()
    assert usage["feeContract"]["fixedFeeMinor"] == str(maximum)
    assert usage["feeContract"]["perExtraPhotoMinor"] == str(maximum)
    assert usage["estimatedOverageMinor"] == str(2 * maximum)
    from test_contract_v0_4 import assert_valid, response_schema

    assert_valid(response_schema("get", "/organizer/events/{eventId}/usage", 200), usage)


@pytest.mark.parametrize(
    "minor", [0, 1, 12345, 54321, 9_007_199_254_740_993, 9_223_372_036_854_775_807]
)
def test_price_response_preserves_exact_supported_bigint(billing_client, minor):
    from test_contract_v0_4 import assert_valid, response_schema

    body = {"singlePhoto": {"priceMinor": minor, "currency": "PKR"}}
    response = billing_client.put(PRICING, json=body, headers=headers())
    assert response.status_code == 200
    assert response.json()["items"][0]["priceMinor"] == str(minor)
    result = billing_client.get(PRICING, headers=headers()).json()
    assert result["items"][0]["priceMinor"] == str(minor)
    assert_valid(response_schema("get", "/organizer/events/{eventId}/pricing", 200), result)
    assert sql(
        "SELECT price_minor FROM marathon.photo_products WHERE event_id=%s AND active",
        (EVENT_A,),
    ) == [(minor,)]
    assert (
        billing_client.put(
            PRICING,
            json={"singlePhoto": {"priceMinor": 9_223_372_036_854_775_808, "currency": "PKR"}},
            headers=headers(),
        ).status_code
        == 422
    )
