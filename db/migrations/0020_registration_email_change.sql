-- P4-004: let staff correct a registration's email. Baseline v0.2 unchanged.
--
-- v0.2 tied each sign-in challenge to its registration AND the email it was sent to
-- (FOREIGN KEY ... sent_to_email_normalized -> registrations.email_normalized). No tenant
-- role may delete rows, so once a runner had requested a code their email could never be
-- changed. This migration:
-- 1. replaces that foreign key with one on the registration alone, so
--    sent_to_email_normalized stays a true historical record of where each code went;
-- 2. keeps the old insert-time guarantee with a trigger: a new challenge must be sent to
--    the registration's current email (under the caller's own RLS view of registrations).
--    Like the foreign key it replaces, the check locks the registration row (FOR KEY
--    SHARE), so it waits for an uncommitted email change and re-checks the committed
--    email instead of passing on the old one. Only marathon_app_role writes challenges,
--    and it already has UPDATE on registrations, which the lock needs.
-- Changing the email (API, P4-004) also voids open challenges and revokes sessions.

DO $fk$
DECLARE c text;
BEGIN
  SELECT con.conname INTO STRICT c
  FROM pg_constraint con
  WHERE con.conrelid = 'marathon.participant_auth_challenges'::regclass
    AND con.contype = 'f'
    AND con.confrelid = 'marathon.registrations'::regclass
    AND (SELECT array_agg(a.attname::text ORDER BY k.ord)
         FROM unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
         JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum)
      = ARRAY['organization_id','event_id','registration_id','sent_to_email_normalized'];
  EXECUTE format('ALTER TABLE marathon.participant_auth_challenges DROP CONSTRAINT %I', c);
END;
$fk$;

ALTER TABLE marathon.participant_auth_challenges
  ADD CONSTRAINT participant_auth_challenges_registration_fkey
  FOREIGN KEY (organization_id, event_id, registration_id)
  REFERENCES marathon.registrations(organization_id, event_id, id);

CREATE FUNCTION marathon.participant_challenge_email_current() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM 1 FROM marathon.registrations r
  WHERE (r.organization_id, r.event_id, r.id)
      = (NEW.organization_id, NEW.event_id, NEW.registration_id)
    AND r.email_normalized = NEW.sent_to_email_normalized
  FOR KEY SHARE OF r;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'challenge must be sent to the registration email' USING ERRCODE = '23503';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.participant_challenge_email_current() FROM PUBLIC;

CREATE TRIGGER participant_challenge_email_current
  BEFORE INSERT OR UPDATE OF organization_id, event_id, registration_id, sent_to_email_normalized
  ON marathon.participant_auth_challenges
  FOR EACH ROW EXECUTE FUNCTION marathon.participant_challenge_email_current();
