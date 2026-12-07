-- 0019 P4-003 face search step 1: authority, grant and RLS assertions (read-only).
BEGIN;
DO $test$
DECLARE t text;
BEGIN
  IF (SELECT version_num FROM public.alembic_version) < '0019' THEN
    RAISE EXCEPTION 'face search requires migration 0019';
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_face_retention'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole))
    OR has_schema_privilege('marathon_face_retention', 'marathon', 'CREATE')
  THEN RAISE EXCEPTION 'face retention authority unsafe'; END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
      WHERE oid = 'marathon.event_face_attestations'::regclass)
  THEN RAISE EXCEPTION 'event_face_attestations must force RLS'; END IF;
  -- No service may write an attestation until P4-004 adds the organizer path.
  FOREACH t IN ARRAY ARRAY['marathon_app_role','marathon_worker_role','marathon_public_role',
      'marathon_identity_role'] LOOP
    IF has_any_column_privilege(t, 'marathon.event_face_attestations', 'INSERT,UPDATE')
      OR has_table_privilege(t, 'marathon.event_face_attestations', 'DELETE,TRUNCATE')
      OR has_any_column_privilege(t, 'marathon.event_ai_configs', 'INSERT,UPDATE')
    THEN RAISE EXCEPTION 'face configuration write granted to %', t; END IF;
  END LOOP;
  IF has_any_column_privilege('marathon_app_role', 'marathon.detected_faces', 'INSERT,UPDATE')
  THEN RAISE EXCEPTION 'API may not write detected faces'; END IF;
  IF (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled = 'O' AND
      tgfoid = 'marathon.guard_attested_face_index()'::regprocedure AND
      tgrelid IN ('marathon.detected_faces'::regclass,
                  'marathon.photo_processing_jobs'::regclass) AND tgqual IS NOT NULL) <> 2
  THEN RAISE EXCEPTION 'attested face index guards missing'; END IF;
  IF has_table_privilege('marathon_public_role', 'marathon.event_face_attestations', 'SELECT')
    OR has_table_privilege('marathon_identity_role', 'marathon.event_face_attestations', 'SELECT')
  THEN RAISE EXCEPTION 'attestation read too broad'; END IF;
  FOREACH t IN ARRAY ARRAY['list_face_retention_scopes(integer)',
      'request_face_data_deletion(uuid)', 'confirm_face_collection_deleted(uuid)'] LOOP
    IF NOT has_function_privilege('marathon_worker_role', 'marathon.' || t, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', 'marathon.' || t, 'EXECUTE')
      OR has_function_privilege('marathon_public_role', 'marathon.' || t, 'EXECUTE')
      OR has_function_privilege('marathon_identity_role', 'marathon.' || t, 'EXECUTE')
      OR (SELECT pg_get_userbyid(proowner) FROM pg_proc
          WHERE oid = ('marathon.' || t)::regprocedure) <> 'marathon_face_retention'
      OR NOT (SELECT prosecdef FROM pg_proc WHERE oid = ('marathon.' || t)::regprocedure)
    THEN RAISE EXCEPTION 'face retention function exposure wrong: %', t; END IF;
  END LOOP;
  IF (SELECT prosecdef FROM pg_proc
      WHERE oid = 'marathon.event_face_data_state(uuid,uuid)'::regprocedure)
  THEN RAISE EXCEPTION 'face data state must run with invoker rights'; END IF;
  -- The definer's cross-tenant visibility is read-only and limited to these tables.
  IF (SELECT count(*) FROM pg_policy WHERE polname = 'face_retention_scopes'
      AND polcmd = 'r' AND polroles = ARRAY['marathon_face_retention'::regrole::oid]) <> 4
    OR EXISTS (SELECT FROM pg_policy WHERE polname = 'face_retention_scopes' AND polcmd <> 'r')
  THEN RAISE EXCEPTION 'face retention policies wrong'; END IF;
END; $test$;
ROLLBACK;
