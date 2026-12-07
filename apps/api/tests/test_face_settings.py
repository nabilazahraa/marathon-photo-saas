"""P4-004 part 2: organizer face settings and attestation, on real PostgreSQL with RLS.

Owners and admins turn an event's face indexing and selfie search on or off; turning
indexing on records their attestation, turning it off revokes it for good. Writes go only
through marathon.set_event_face_features (migration 0026).
"""

import os
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from conftest import EVENT_A, EVENT_B, EVENT_OTHER, ORG_A, ORG_B
from sqlalchemy.engine import make_url

from marathon_api.routers.privacy_staff import ATTESTATION_VERSION

OWNER_A = "11000000-0000-4000-8000-000000000001"


def url(event=EVENT_A):
    return f"/v1/organizer/events/{event}/face-settings"


def bearer(user="owner-a"):
    return {"Authorization": f"Bearer {user}"}


def body(indexing=True, search=True, version=ATTESTATION_VERSION):
    return {"indexingEnabled": indexing, "searchEnabled": search, "attestationVersion": version}


def sql(statement, params=()):
    with psycopg.connect(os.environ["MARATHON_TEST_DSN"]) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else None


def app_conninfo():
    u = make_url(os.environ["MARATHON_APP_DSN"])
    return psycopg.conninfo.make_conninfo(
        host=u.host, port=u.port, dbname=u.database, user=u.username, password=u.password
    )


def face_rows(event=EVENT_A):
    config = sql(
        "SELECT provider, face_collection_reference, face_indexing_enabled, face_search_enabled "
        "FROM marathon.event_ai_configs WHERE event_id=%s",
        (event,),
    )
    attestations = sql(
        "SELECT attested_by_user_id::text, attestation_version, revoked_at IS NOT NULL "
        "FROM marathon.event_face_attestations WHERE event_id=%s ORDER BY attested_at",
        (event,),
    )
    return config, attestations


def audits():
    return sql(
        "SELECT safe_metadata FROM marathon.audit_events "
        "WHERE action='event.face_settings_changed' ORDER BY occurred_at"
    )


@pytest.fixture
def face_case(client):
    saved = sql("SELECT id, status, published_at, starts_at FROM marathon.events")
    yield client
    for table in ("event_face_attestations", "event_ai_configs"):
        sql(
            f"DELETE FROM marathon.{table} WHERE event_id = ANY(%s)",
            ([EVENT_A, EVENT_B, EVENT_OTHER],),
        )
    sql("DELETE FROM marathon.audit_events WHERE action='event.face_settings_changed'")
    for event_id, status, published_at, starts_at in saved:
        sql(
            "UPDATE marathon.events SET status=%s, published_at=%s, starts_at=%s WHERE id=%s",
            (status, published_at, starts_at, event_id),
        )


def test_settings_start_off_and_can_be_turned_on(face_case):
    view = face_case.get(url(), headers=bearer())
    assert view.status_code == 200, view.text
    assert view.json() == {
        "indexingEnabled": False,
        "searchEnabled": False,
        "attested": False,
        "attestedAt": None,
        "attestationVersion": None,
        "turnedOffBefore": False,
        "deleteAfter": None,
        "deletionRequested": False,
        "deletionConfirmed": False,
        "canTurnOn": True,
        "currentAttestationVersion": ATTESTATION_VERSION,
    }


def test_owner_turns_on_with_the_attestation_recorded(face_case):
    response = face_case.put(url(), json=body(), headers=bearer())
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["indexingEnabled"] and view["searchEnabled"] and view["attested"]
    assert view["attestationVersion"] == ATTESTATION_VERSION and view["deleteAfter"]
    config, attestations = face_rows()
    assert config == [
        ("aws_rekognition", f"marathon-{ORG_A.hex}-{EVENT_A.hex}", True, True),
    ]
    assert attestations == [(OWNER_A, ATTESTATION_VERSION, False)]
    assert sql(
        "SELECT attested, due FROM marathon.event_face_data_state(%s, %s)", (ORG_A, EVENT_A)
    ) == [(True, False)]
    assert audits() == [
        (
            {
                "indexing_enabled": True,
                "search_enabled": True,
                "attested": True,
                "attestation_revoked": False,
                "attestation_version": ATTESTATION_VERSION,
            },
        )
    ]
    # Repeating the same request changes nothing and adds no audit entry.
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 200
    assert len(face_rows()[1]) == 1 and len(audits()) == 1


def test_search_alone_can_be_switched_without_a_new_attestation(face_case):
    assert face_case.put(url(), json=body(search=False), headers=bearer()).status_code == 200
    assert face_case.put(url(), json=body(search=True, version=None), headers=bearer()).json()[
        "searchEnabled"
    ]
    assert face_case.put(url(), json=body(search=False, version=None), headers=bearer()).json()[
        "indexingEnabled"
    ]
    config, attestations = face_rows()
    assert config[0][2:] == (True, False) and len(attestations) == 1


def test_turning_off_revokes_for_good(face_case):
    face_case.put(url(), json=body(), headers=bearer())
    off = face_case.put(url(), json=body(indexing=False, search=False), headers=bearer())
    assert off.status_code == 200
    view = off.json()
    assert not view["indexingEnabled"] and not view["attested"]
    assert view["turnedOffBefore"] and not view["canTurnOn"]
    config, attestations = face_rows()
    assert config[0][2:] == (False, False)
    assert attestations == [(OWNER_A, ATTESTATION_VERSION, True)]
    # The retention sweep now treats the event's face data as due for deletion.
    assert sql("SELECT due FROM marathon.event_face_data_state(%s, %s)", (ORG_A, EVENT_A)) == [
        (True,)
    ]
    assert audits()[-1][0]["attestation_revoked"] is True
    again = face_case.put(url(), json=body(), headers=bearer())
    assert again.status_code == 409
    assert len(face_rows()[1]) == 1


@pytest.mark.parametrize(
    "payload",
    [
        body(version=None),  # the organizer must confirm the current wording
        body(version="2020-01-01.1"),
        body(indexing=False, search=True),
        {**body(), "extra": 1},
        {"indexingEnabled": True},
        body(version="bad version!"),
    ],
)
def test_invalid_requests_change_nothing(face_case, payload):
    assert face_case.put(url(), json=payload, headers=bearer()).status_code == 422
    assert face_rows() == ([], [])


def test_archived_or_past_events_cannot_be_turned_on(face_case):
    sql(
        "UPDATE marathon.events SET starts_at=%s WHERE id=%s",
        (datetime.now(UTC) - timedelta(days=91), EVENT_A),
    )
    assert not face_case.get(url(), headers=bearer()).json()["canTurnOn"]
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 409
    sql("UPDATE marathon.events SET starts_at=now(), status='archived' WHERE id=%s", (EVENT_A,))
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 409
    assert face_rows() == ([], [])


def test_synthetic_configuration_is_left_alone(face_case):
    sql(
        "INSERT INTO marathon.event_ai_configs(organization_id,event_id,provider,"
        "face_collection_reference) VALUES (%s,%s,'synthetic_p3_015',%s)",
        (ORG_A, EVENT_A, f"synthetic:p3-015:{ORG_A.hex}:{EVENT_A.hex}"),
    )
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 409
    view = face_case.get(url(), headers=bearer()).json()
    assert not view["canTurnOn"] and not view["indexingEnabled"]
    assert face_rows()[0] == [
        ("synthetic_p3_015", f"synthetic:p3-015:{ORG_A.hex}:{EVENT_A.hex}", False, False)
    ]


@pytest.mark.parametrize(
    ("user", "event", "status"),
    [
        ("photographer-a", EVENT_A, 403),  # assigned photographer: no event management
        ("owner-b", EVENT_A, 404),  # another tenant cannot see the event
        ("stranger", EVENT_A, 404),
        ("owner-a", EVENT_B, 404),  # another tenant's event
    ],
)
def test_only_event_managers_may_see_or_change_settings(face_case, user, event, status):
    assert face_case.get(url(event), headers=bearer(user)).status_code == status
    response = face_case.put(url(event), json=body(), headers=bearer(user))
    assert response.status_code == status
    assert face_rows(EVENT_A) == ([], []) and face_rows(EVENT_B) == ([], [])


def test_the_api_role_writes_only_through_the_function(face_case):
    with psycopg.connect(app_conninfo()) as app:
        app.execute("SELECT set_config('marathon.organization_id', %s, false)", (str(ORG_A),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(
                "INSERT INTO marathon.event_face_attestations(organization_id,event_id,"
                "attested_by_user_id,attestation_version) VALUES (%s,%s,%s,'x')",
                (ORG_A, EVENT_A, OWNER_A),
            )
        app.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(
                "INSERT INTO marathon.event_ai_configs(organization_id,event_id,"
                "face_collection_reference,face_indexing_enabled) VALUES (%s,%s,'x',true)",
                (ORG_A, EVENT_A),
            )
        app.rollback()
        # Without tenant context the function refuses.
        app.execute("SELECT set_config('marathon.organization_id', '', false)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(
                "SELECT * FROM marathon.set_event_face_features(%s,%s,true,true,%s)",
                (EVENT_A, OWNER_A, ATTESTATION_VERSION),
            )
        app.rollback()
        # In another tenant the actor has no membership, so the call is refused outright.
        app.execute("SELECT set_config('marathon.organization_id', %s, false)", (str(ORG_B),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(
                "SELECT * FROM marathon.set_event_face_features(%s,%s,true,true,%s)",
                (EVENT_A, OWNER_A, ATTESTATION_VERSION),
            )
        app.rollback()
        app.execute("SELECT set_config('marathon.organization_id', %s, false)", (str(ORG_A),))
        with pytest.raises(psycopg.errors.CheckViolation):
            app.execute(
                "SELECT * FROM marathon.set_event_face_features(%s,%s,false,true,NULL)",
                (EVENT_OTHER, OWNER_A),
            )
    assert face_rows() == ([], []) and face_rows(EVENT_OTHER) == ([], [])


def test_a_later_start_date_cannot_extend_the_deadline(face_case):
    start = datetime.now(UTC).replace(microsecond=0)
    sql("UPDATE marathon.events SET starts_at=%s WHERE id=%s", (start, EVENT_A))
    first = face_case.put(url(), json=body(), headers=bearer()).json()["deleteAfter"]
    assert sql(
        "SELECT face_retention_until FROM marathon.event_ai_configs WHERE event_id=%s", (EVENT_A,)
    ) == [(start + timedelta(days=90),)]
    sql(
        "UPDATE marathon.events SET starts_at=%s WHERE id=%s",
        (start + timedelta(days=365), EVENT_A),
    )
    assert face_case.get(url(), headers=bearer()).json()["deleteAfter"] == first
    # An earlier start still brings the deadline forward.
    sql(
        "UPDATE marathon.events SET starts_at=%s WHERE id=%s",
        (start - timedelta(days=100), EVENT_A),
    )
    view = face_case.get(url(), headers=bearer()).json()
    assert view["deleteAfter"] < first and not view["canTurnOn"]


def test_pausing_search_and_turning_off_work_in_every_state(face_case):
    face_case.put(url(), json=body(), headers=bearer())
    sql("UPDATE marathon.events SET status='archived' WHERE id=%s", (EVENT_A,))
    paused = face_case.put(url(), json=body(search=False, version=None), headers=bearer())
    assert paused.status_code == 200 and not paused.json()["searchEnabled"]
    assert (
        face_case.put(url(), json=body(search=True, version=None), headers=bearer()).status_code
        == 409
    )
    sql(
        "UPDATE marathon.event_ai_configs SET collection_deletion_requested_at=now(),"
        " face_indexing_enabled=false WHERE event_id=%s",
        (EVENT_A,),
    )
    view = face_case.get(url(), headers=bearer()).json()
    assert view["deletionRequested"] and not view["canTurnOn"]
    off = face_case.put(url(), json=body(indexing=False, search=False), headers=bearer())
    assert off.status_code == 200 and face_rows()[1][0][2] is True


def test_deletion_requested_or_foreign_collections_cannot_be_turned_on(face_case):
    sql(
        "INSERT INTO marathon.event_ai_configs(organization_id,event_id,face_collection_reference,"
        "collection_deletion_requested_at) VALUES (%s,%s,%s,now())",
        (ORG_A, EVENT_A, f"marathon-{ORG_A.hex}-{EVENT_A.hex}"),
    )
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 409
    sql("DELETE FROM marathon.event_ai_configs WHERE event_id=%s", (EVENT_A,))
    # A real row under another collection name, switched on without any attestation.
    sql(
        "INSERT INTO marathon.event_ai_configs(organization_id,event_id,face_collection_reference,"
        "face_indexing_enabled,face_search_enabled) VALUES (%s,%s,'legacy-x',true,true)",
        (ORG_A, EVENT_A),
    )
    view = face_case.get(url(), headers=bearer()).json()
    assert not view["indexingEnabled"] and not view["searchEnabled"]
    assert not view["canTurnOn"]
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 409
    assert face_rows()[1] == []
    sql("DELETE FROM marathon.event_ai_configs WHERE event_id=%s", (EVENT_A,))
    # An existing row with no collection name: the function cannot fill it in.
    sql(
        "INSERT INTO marathon.event_ai_configs(organization_id,event_id) VALUES (%s,%s)",
        (ORG_A, EVENT_A),
    )
    assert not face_case.get(url(), headers=bearer()).json()["canTurnOn"]
    assert face_case.put(url(), json=body(), headers=bearer()).status_code == 409


def test_the_actor_must_be_an_active_owner_or_admin(face_case):
    with psycopg.connect(app_conninfo()) as app:
        app.execute("SELECT set_config('marathon.organization_id', %s, false)", (str(ORG_A),))
        for actor in (
            "11000000-0000-4000-8000-000000000003",  # photographer-a
            "11000000-0000-4000-8000-000000000004",  # stranger, no membership
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                app.execute(
                    "SELECT * FROM marathon.set_event_face_features(%s,%s,true,true,%s)",
                    (EVENT_A, actor, ATTESTATION_VERSION),
                )
            app.rollback()
            app.execute("SELECT set_config('marathon.organization_id', %s, false)", (str(ORG_A),))
    assert face_rows() == ([], [])
