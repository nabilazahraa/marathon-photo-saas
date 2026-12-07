-- 0020 registration email change: challenge foreign key and insert guard (read-only).
BEGIN;
DO $test$
BEGIN
  -- Probe the feature, not the version: migrations merge out of number order.
  IF to_regprocedure('marathon.participant_challenge_email_current()') IS NULL THEN
    RAISE EXCEPTION 'registration email change requires migration 0020';
  END IF;
  -- No foreign key may tie a challenge to the registration's email any more...
  IF EXISTS (
    SELECT 1 FROM pg_constraint con
    JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey)
    WHERE con.conrelid = 'marathon.participant_auth_challenges'::regclass
      AND con.contype = 'f' AND a.attname = 'sent_to_email_normalized')
  THEN RAISE EXCEPTION 'challenge email foreign key still present'; END IF;
  -- ...but every challenge still belongs to a registration of its own event and tenant.
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'participant_auth_challenges_registration_fkey'
      AND conrelid = 'marathon.participant_auth_challenges'::regclass
      AND confrelid = 'marathon.registrations'::regclass AND contype = 'f')
  THEN RAISE EXCEPTION 'challenge registration foreign key missing'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgrelid = 'marathon.participant_auth_challenges'::regclass
      AND tgname = 'participant_challenge_email_current' AND tgenabled = 'O'
      -- Row-level, BEFORE, on INSERT and UPDATE (tgtype bits 1, 2, 4 and 16).
      AND tgtype & 1 = 1 AND tgtype & 2 = 2 AND tgtype & 4 = 4 AND tgtype & 16 = 16)
  THEN RAISE EXCEPTION 'challenge email guard trigger missing'; END IF;
  -- The guard runs as the caller, so it sees registrations only through the caller's RLS.
  IF (SELECT prosecdef FROM pg_proc
      WHERE oid = 'marathon.participant_challenge_email_current()'::regprocedure)
  THEN RAISE EXCEPTION 'challenge email guard must not be SECURITY DEFINER'; END IF;
  IF has_function_privilege('public', 'marathon.participant_challenge_email_current()', 'EXECUTE')
  THEN RAISE EXCEPTION 'challenge email guard executable by PUBLIC'; END IF;
  -- Still no tenant role deletes challenges or sessions.
  IF has_table_privilege('marathon_app_role', 'marathon.participant_auth_challenges', 'DELETE,TRUNCATE')
    OR has_table_privilege('marathon_app_role', 'marathon.participant_sessions', 'DELETE,TRUNCATE')
  THEN RAISE EXCEPTION 'API may delete sign-in records'; END IF;
END;
$test$;
ROLLBACK;
