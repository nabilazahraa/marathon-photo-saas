"""Migration 0015: the bib edit trigger refuses rows from another tenant's context."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_upload_workflow import workflow as _workflow  # noqa: F401

INSERT = """INSERT INTO marathon.registrations
    (organization_id,event_id,bib_number,email_normalized)
    VALUES (:org,:event,:bib,:email)"""


def test_bib_trigger_refuses_foreign_tenant_row_before_rls(request):
    w = request.getfixturevalue("_workflow")
    db = w["client"].app.state.context.db  # The API's own least-privilege app LOGIN.
    # A real event in the other tenant: before 0015 the trigger locked it and created
    # its rematch state, and only RLS WITH CHECK rejected the row afterwards.
    with pytest.raises(DBAPIError, match="bib tenant context mismatch"):
        with db.tenant(w["org"]) as session:
            session.execute(
                text(INSERT),
                dict(
                    org=w["foreign"],
                    event=w["foreign_event"],
                    bib="0001",
                    email="guard@example.invalid",
                ),
            )


def test_bib_trigger_allows_same_tenant_rows(request):
    w = request.getfixturevalue("_workflow")
    db = w["client"].app.state.context.db

    class Discard(Exception):
        """Roll back the disposable check so fixture data stays unchanged."""

    with pytest.raises(Discard), db.tenant(w["org"]) as session:
        session.execute(
            text(INSERT),
            dict(org=w["org"], event=w["event"], bib="0002", email="same-tenant@example.invalid"),
        )
        raise Discard


def test_bib_trigger_refuses_unset_tenant_context(request):
    w = request.getfixturevalue("_workflow")
    db = w["client"].app.state.context.db
    # Missing tenant context must deny before any lock or rematch state is created.
    with pytest.raises(DBAPIError, match="bib tenant context mismatch"):
        with Session(db.app) as session, session.begin():
            session.execute(
                text(INSERT),
                dict(org=w["org"], event=w["event"], bib="0003", email="unset@example.invalid"),
            )
