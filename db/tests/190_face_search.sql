-- 0019 P4-003 face search step 1: authority, grant and RLS assertions (read-only).
BEGIN;
-- pg_get_triggerdef omits the schema prefix for schemas on the search_path.
SET LOCAL search_path = pg_catalog;
DO $test$
DECLARE t text;
BEGIN
  -- Lineage-independent: reserved numbers are identifiers, not a merge order.
  IF to_regclass('marathon.event_face_attestations') IS NULL THEN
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
                  'marathon.photo_processing_jobs'::regclass)) <> 2
    OR (pg_get_triggerdef((SELECT oid FROM pg_trigger
      WHERE tgname = 'attested_face_index_job_guard' AND tgrelid = 'marathon.photo_processing_jobs'::regclass
        AND tgfoid = 'marathon.guard_attested_face_index()'::regprocedure))
      ~ 'BEFORE INSERT OR UPDATE OF job_kind, status, organization_id, event_id, photo_id ON marathon\.photo_processing_jobs FOR EACH ROW WHEN \(\(\(new\.job_kind = ''face_index''::text\) AND \(new\.status = ''running''::text\)\)\)') IS NOT TRUE
    OR (pg_get_triggerdef((SELECT oid FROM pg_trigger
      WHERE tgname = 'attested_detected_face_guard' AND tgrelid = 'marathon.detected_faces'::regclass
        AND tgfoid = 'marathon.guard_attested_face_index()'::regprocedure))
      ~ 'BEFORE INSERT OR UPDATE OF provider_face_reference, organization_id, event_id, photo_id ON marathon\.detected_faces FOR EACH ROW WHEN \(\(new\.provider_face_reference IS NOT NULL\)\)') IS NOT TRUE
  THEN RAISE EXCEPTION 'attested face index guards missing or widened'; END IF;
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
