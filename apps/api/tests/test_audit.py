from uuid import UUID, uuid4

import pytest
from conftest import EVENT_A, ORG_A, ORG_B
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from marathon_api.audit import record_audit, safe_metadata

OWNER_A = UUID("11000000-0000-4000-8000-000000000001")


@pytest.mark.parametrize(
    "value",
    [
        "runner@example.invalid",  # email
        "Runner A",  # free text / names
        "org-a/event-a/a.jpg",  # object key
        "0042 duplicated",  # bib in prose
        "A" * 10,  # uppercase
        "x" * 65,  # too long
        1.5,  # floats
        None,
        ["list"],
    ],
)
def test_metadata_rejects_unsafe_values(value):
    with pytest.raises(ValueError):
        safe_metadata({"field": value})  # type: ignore[dict-item]


def test_metadata_rejects_unsafe_keys_and_size():
    for key in ["Email", "has space", "x" * 41, "1st", ""]:
        with pytest.raises(ValueError):
            safe_metadata({key: True})
    with pytest.raises(ValueError):
        safe_metadata({f"k{i}": i for i in range(17)})


def test_metadata_accepts_identifiers_and_tokens():
    member = uuid4()
    assert safe_metadata(
        {"from": "draft", "to": "published", "count": 3, "ok": True, "membershipId": member}
    ) == {"from": "draft", "to": "published", "count": 3, "ok": True, "membershipId": str(member)}
    assert safe_metadata(None) == {}


def test_record_audit_rejects_unsafe_action_before_database():
    for action, resource in [("Event Published", "event"), ("event", "event"), ("e.x", "Ev")]:
        with pytest.raises(ValueError):
            record_audit(
                None,  # type: ignore[arg-type]
                organization_id=ORG_A,
                actor_user_id=None,
                action=action,
                resource_type=resource,
            )


def test_audit_written_in_tenant_and_isolated(client):
    db = client.app.state.db
    with db.tenant(ORG_A) as session:
        audit_id = record_audit(
            session,
            organization_id=ORG_A,
            actor_user_id=OWNER_A,
            action="event.published",
            resource_type="event",
            resource_id=EVENT_A,
            event_id=EVENT_A,
            metadata={"from": "draft", "to": "published"},
        )
    with db.tenant(ORG_A) as session:
        row = session.execute(
            text("SELECT action, safe_metadata FROM marathon.audit_events WHERE id=:id"),
            {"id": audit_id},
        ).one()
        assert row.action == "event.published"
        assert row.safe_metadata == {"from": "draft", "to": "published"}
    with db.tenant(ORG_B) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM marathon.audit_events WHERE id=:id"), {"id": audit_id}
            )
            == 0
        )


def test_audit_cannot_cross_tenants_or_be_rewritten(client):
    db = client.app.state.db
    with pytest.raises(DBAPIError), db.tenant(ORG_A) as session:
        record_audit(
            session,
            organization_id=ORG_B,
            actor_user_id=OWNER_A,
            action="event.published",
            resource_type="event",
        )
    with pytest.raises(DBAPIError), Session(db.app) as session, session.begin():
        record_audit(
            session,
            organization_id=ORG_A,
            actor_user_id=OWNER_A,
            action="event.published",
            resource_type="event",
        )
    with pytest.raises(DBAPIError), db.tenant(ORG_A) as session:
        session.execute(text("UPDATE marathon.audit_events SET action='event.hidden'"))
