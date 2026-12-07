-- 0026 face settings: the single definer writer and its narrow authority (read-only).
BEGIN;
DO $test$
DECLARE f regprocedure;
BEGIN
  -- Probe the feature, not the version: migrations merge out of number order.
  f := to_regprocedure('marathon.set_event_face_features(uuid,uuid,boolean,boolean,text)');
  IF f IS NULL THEN
    RAISE EXCEPTION 'face settings require migration 0026';
  END IF;
  IF NOT (SELECT prosecdef FROM pg_proc WHERE oid = f) THEN
    RAISE EXCEPTION 'face settings writer must be SECURITY DEFINER';
  END IF;
  IF (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid = f) <> 'marathon_face_settings' THEN
    RAISE EXCEPTION 'face settings writer has the wrong owner';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid = f
      AND proconfig @> ARRAY['search_path=pg_catalog, marathon, pg_temp']) THEN
    RAISE EXCEPTION 'face settings writer search_path not pinned';
  END IF;
  IF has_function_privilege('public', f, 'EXECUTE')
    OR NOT has_function_privilege('marathon_app_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_worker_role', f, 'EXECUTE') THEN
    RAISE EXCEPTION 'face settings writer has the wrong callers';
  END IF;
  -- The owner role can do nothing on its own and bypasses nothing.
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_face_settings'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole))
    OR has_schema_privilege('marathon_face_settings', 'marathon', 'CREATE') THEN
    RAISE EXCEPTION 'unsafe face settings authority';
  END IF;
  IF has_table_privilege('marathon_face_settings', 'marathon.event_face_attestations', 'DELETE')
    OR has_table_privilege('marathon_face_settings', 'marathon.event_ai_configs', 'DELETE')
    OR has_column_privilege('marathon_face_settings', 'marathon.event_ai_configs',
         'collection_deletion_requested_at', 'UPDATE')
    OR has_column_privilege('marathon_face_settings', 'marathon.event_ai_configs',
         'provider', 'UPDATE')
    OR has_column_privilege('marathon_face_settings', 'marathon.event_ai_configs',
         'face_collection_reference', 'UPDATE')
    OR has_column_privilege('marathon_face_settings', 'marathon.event_face_attestations',
         'attestation_version', 'UPDATE') THEN
    RAISE EXCEPTION 'face settings authority too broad';
  END IF;
  -- The API still writes neither table directly (0016 and 0019 boundaries).
  IF has_table_privilege('marathon_app_role', 'marathon.event_ai_configs', 'INSERT')
    OR has_table_privilege('marathon_app_role', 'marathon.event_ai_configs', 'UPDATE')
    OR has_table_privilege('marathon_app_role', 'marathon.event_face_attestations', 'INSERT')
    OR has_table_privilege('marathon_app_role', 'marathon.event_face_attestations', 'UPDATE')
  THEN RAISE EXCEPTION 'API writes face settings directly'; END IF;
END;
$test$;
ROLLBACK;
