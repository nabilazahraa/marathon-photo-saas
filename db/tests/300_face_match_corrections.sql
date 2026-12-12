-- 0030 face match corrections: the rematch definer keeps its owner, pinned search path and
-- callers, and reads clearances only (no writes). Behaviour is tested in
-- apps/api/tests/test_face_match_corrections_p4_010.py.
BEGIN;
DO $test$
DECLARE f regprocedure; t regclass;
BEGIN
  f := to_regprocedure('marathon.refresh_photo_match_validity(uuid,uuid)');
  t := to_regclass('marathon.face_enrollment_clearances');
  -- Probe the feature, not the version: migrations merge out of number order.
  IF f IS NULL OR t IS NULL
    OR position('face_enrollment_clearances' IN (SELECT prosrc FROM pg_proc WHERE oid = f)) = 0 THEN
    RAISE EXCEPTION 'face match corrections require migration 0030';
  END IF;
  IF NOT (SELECT prosecdef FROM pg_proc WHERE oid = f)
    OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid = f) <> 'marathon_bib_matching'
    OR NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid = f
      AND proconfig @> ARRAY['search_path=pg_catalog, marathon, pg_temp']) THEN
    RAISE EXCEPTION 'rematch validity must stay a pinned definer owned by marathon_bib_matching';
  END IF;
  IF has_function_privilege('public', f, 'EXECUTE')
    OR NOT has_function_privilege('marathon_worker_role', f, 'EXECUTE') THEN
    RAISE EXCEPTION 'rematch validity has the wrong callers';
  END IF;
  -- The definer reads the clearance columns it needs and writes nothing there.
  IF NOT has_column_privilege('marathon_bib_matching', t, 'reason', 'SELECT')
    OR NOT has_column_privilege('marathon_bib_matching', t, 'face_enrollment_id', 'SELECT')
    OR has_column_privilege('marathon_bib_matching', t, 'cleared_by_user_id', 'SELECT')
    OR has_any_column_privilege('marathon_bib_matching', t, 'INSERT,UPDATE')
    OR has_table_privilege('marathon_bib_matching', t, 'DELETE,TRUNCATE') THEN
    RAISE EXCEPTION 'rematch definer has the wrong clearance grants';
  END IF;
  IF NOT has_column_privilege('marathon_bib_matching', 'marathon.face_enrollments',
      'consent_event_id', 'SELECT')
    OR has_column_privilege('marathon_bib_matching', 'marathon.face_enrollments',
      'provider_face_reference', 'SELECT')
    OR NOT has_column_privilege('marathon_bib_matching', 'marathon.participant_consent_events',
      'recorded_at', 'SELECT')
    OR has_column_privilege('marathon_bib_matching', 'marathon.participant_consent_events',
      'proof_object_key', 'SELECT') THEN
    RAISE EXCEPTION 'rematch definer has the wrong enrollment or consent grants';
  END IF;
  -- No membership: the bib-matching worker refuses to start with one.
  IF EXISTS (SELECT 1 FROM pg_auth_members WHERE roleid = 'marathon_bib_matching'::regrole
      OR member = 'marathon_bib_matching'::regrole) THEN
    RAISE EXCEPTION 'marathon_bib_matching must have no role memberships';
  END IF;
END; $test$;
ROLLBACK;
