"""Tenant audit writer (FR-OPS-03).

Audit rows record who did what to which resource, never the data itself. Metadata is
restricted to identifiers, numbers, booleans and short lowercase tokens, so emails,
names, bibs, object keys, tokens and free text are rejected before reaching the table.
Callers write inside the same tenant transaction as the change they audit.
"""

import re
from uuid import UUID, uuid4

from sqlalchemy import func, insert
from sqlalchemy.orm import Session

from marathon_api.models import AuditEvent

ACTION = re.compile(r"^[a-z_]+(\.[a-z_]+)+$")
RESOURCE_TYPE = re.compile(r"^[a-z_]+$")
KEY = re.compile(r"^[a-z][a-zA-Z0-9_]{0,39}$")
TOKEN = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,63}$")
MAX_KEYS = 16

MetadataValue = bool | int | UUID | str


def safe_metadata(metadata: dict[str, MetadataValue] | None) -> dict[str, bool | int | str]:
    if not metadata:
        return {}
    if len(metadata) > MAX_KEYS:
        raise ValueError("Too many audit metadata keys")
    clean: dict[str, bool | int | str] = {}
    for key, value in metadata.items():
        if not KEY.fullmatch(key):
            raise ValueError("Unsafe audit metadata key")
        if isinstance(value, bool | int):
            clean[key] = value
        elif isinstance(value, UUID):
            clean[key] = str(value)
        elif isinstance(value, str) and TOKEN.fullmatch(value):
            clean[key] = value
        else:
            raise ValueError("Unsafe audit metadata value")
    return clean


def record_audit(
    session: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: UUID | None = None,
    event_id: UUID | None = None,
    metadata: dict[str, MetadataValue] | None = None,
    clock_time: bool = False,
) -> UUID:
    """clock_time: stamp the row with the database clock now, not the transaction's start, for
    an event whose order against rows committed while this transaction waited matters."""
    if not ACTION.fullmatch(action) or not RESOURCE_TYPE.fullmatch(resource_type):
        raise ValueError("Unsafe audit action or resource type")
    audit_id = uuid4()
    # Core insert without RETURNING: the app role may insert audit rows, never update them.
    session.execute(
        insert(AuditEvent).values(
            id=audit_id,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            event_id=event_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            safe_metadata=safe_metadata(metadata),
            **({"occurred_at": func.clock_timestamp()} if clock_time else {}),
        )
    )
    return audit_id
