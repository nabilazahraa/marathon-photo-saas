-- 0028 face enrollment clearances: tenant isolation, immutability, narrow grants (read-only).
BEGIN;
DO $test$
DECLARE t regclass; f regprocedure;
BEGIN
  -- Probe the feature, not the version: migrations merge out of number order.
  t := to_regclass('marathon.face_enrollment_clearances');
  IF t IS NULL THEN
    RAISE EXCEPTION 'face enrollment clearances require migration 0028';
  END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid = t) THEN
    RAISE EXCEPTION 'face enrollment clearances must force row level security';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'face_enrollment_clearances' AND policyname = 'tenant_isolation'
      AND cmd = 'ALL' AND roles = '{public}') THEN
    RAISE EXCEPTION 'face enrollment clearances need the tenant policy';
  END IF;
  IF (SELECT count(*) FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'face_enrollment_clearances') <> 1 THEN
    RAISE EXCEPTION 'face enrollment clearances have an extra policy';
  END IF;
  -- Read by the API, written only by the definer, never edited or removed by anyone.
  IF NOT has_table_privilege('marathon_app_role', t, 'SELECT')
    OR has_any_column_privilege('marathon_app_role', t, 'INSERT')
    OR has_column_privilege('marathon_face_settings', t, 'cleared_at', 'INSERT')
    OR has_any_column_privilege('marathon_face_settings', t, 'UPDATE')
    OR has_table_privilege('marathon_face_settings', t, 'DELETE')
    OR has_table_privilege('marathon_app_role', t, 'UPDATE')
    OR has_table_privilege('marathon_app_role', t, 'DELETE')
    OR has_table_privilege('marathon_app_role', t, 'TRUNCATE')
    OR has_any_column_privilege('marathon_worker_role', t, 'SELECT,INSERT,UPDATE')
    OR has_any_column_privilege('marathon_public_role', t, 'SELECT,INSERT,UPDATE')
    OR has_any_column_privilege('marathon_identity_role', t, 'SELECT,INSERT,UPDATE')
    OR has_table_privilege('public', t, 'SELECT') THEN
    RAISE EXCEPTION 'face enrollment clearances have the wrong grants';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = t
      AND tgname = 'guard_face_enrollment_clearance' AND tgenabled = 'O') THEN
    RAISE EXCEPTION 'face enrollment clearance guard missing';
  END IF;
  f := to_regprocedure('marathon.record_face_enrollment_clearances(uuid,uuid,uuid,text)');
  IF f IS NULL OR NOT (SELECT prosecdef FROM pg_proc WHERE oid = f)
    OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid = f) <> 'marathon_face_settings'
    OR NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid = f
      AND proconfig @> ARRAY['search_path=pg_catalog, marathon, pg_temp']) THEN
    RAISE EXCEPTION 'clearance writer must be a pinned definer owned by marathon_face_settings';
  END IF;
  IF has_function_privilege('public', f, 'EXECUTE')
    OR NOT has_function_privilege('marathon_app_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_worker_role', f, 'EXECUTE') THEN
    RAISE EXCEPTION 'clearance writer has the wrong callers';
  END IF;
  IF has_schema_privilege('marathon_face_settings', 'marathon', 'CREATE') THEN
    RAISE EXCEPTION 'clearance writer owner kept CREATE on the schema';
  END IF;
END; $test$;
ROLLBACK;
