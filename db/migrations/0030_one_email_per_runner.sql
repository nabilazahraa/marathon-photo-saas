-- 0030 P4-010: one email, one runner per event. Forward only; frozen v0.2 and migrations
-- 0001-0029 are unchanged.
--
-- Runners now sign in with their roster email alone (owner decision, 11 December 2026), so
-- an email must name exactly one registration of the event. The API checks this at roster
-- import (in the file and against the roster), at commit, when a runner is added by hand
-- and when staff correct an email; this constraint is the backstop for concurrent writes.
--
-- A privacy-deleted registration (status 'deleted') does not hold its email. Withdrawn and
-- disputed ones do, since an import can make them active again.
--
-- DEFERRABLE INITIALLY IMMEDIATE: checked at the end of each statement, not per row, so a
-- roster import that moves emails between two runners in one UPDATE is accepted when the
-- result is valid.
--
-- An existing roster that already shares an email between runners stops this migration
-- with a message that names no email; correct those rosters and run it again.

DO $$
DECLARE
  shared integer;
BEGIN
  SELECT count(*) INTO shared FROM (
    SELECT 1 FROM marathon.registrations
    WHERE status <> 'deleted'
    GROUP BY organization_id, event_id, email_normalized
    HAVING count(*) > 1
  ) duplicates;
  IF shared > 0 THEN
    RAISE EXCEPTION 'migration 0030: % roster email(s) are shared by more than one runner of an event; give each runner their own email, then migrate again', shared
      USING ERRCODE = '23P01';
  END IF;
END
$$;

ALTER TABLE marathon.registrations
  ADD CONSTRAINT registrations_one_email_per_event
  EXCLUDE USING btree (organization_id WITH =, event_id WITH =, email_normalized WITH =)
  WHERE (status <> 'deleted')
  DEFERRABLE INITIALLY IMMEDIATE;
