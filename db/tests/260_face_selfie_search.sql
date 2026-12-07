-- 0026 P4-003 step 2: authority, grant and lifecycle assertions (read-only).
BEGIN;
SET LOCAL search_path = pg_catalog;
DO $test$
DECLARE t text;
BEGIN
  -- Lineage-independent: reserved numbers are identifiers, not a merge order.
  IF to_regprocedure('marathon.contribute_face_search_match(uuid,uuid,numeric)') IS NULL THEN
    RAISE EXCEPTION 'face selfie search requires migration 0026';
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_face_search'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole))
    OR has_schema_privilege('marathon_face_search', 'marathon', 'CREATE')
    OR has_schema_privilege('marathon_face_retention', 'marathon', 'CREATE')
  THEN RAISE EXCEPTION 'face search authority unsafe'; END IF;
  -- The search definer has tenant-scoped reads only: no cross-tenant policy.
  IF EXISTS (SELECT FROM pg_policy WHERE 'marathon_face_search'::regrole = ANY(polroles))
  THEN RAISE EXCEPTION 'face search definer must not hold a cross-tenant policy'; END IF;
  -- API: column-limited writes on the consent ledger, enrollments and searches.
  IF has_table_privilege('marathon_app_role', 'marathon.participant_consent_events', 'INSERT')
    OR has_column_privilege('marathon_app_role', 'marathon.participant_consent_events',
      'proof_object_key', 'INSERT')
    OR has_column_privilege('marathon_app_role', 'marathon.participant_consent_events',
      'consent_version', 'INSERT')
    OR has_table_privilege('marathon_app_role', 'marathon.face_enrollments', 'INSERT')
    OR has_table_privilege('marathon_app_role', 'marathon.face_enrollments', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.face_enrollments',
      'provider_deleted_at', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.face_enrollments',
      'provider_face_reference', 'INSERT')
    OR has_table_privilege('marathon_app_role', 'marathon.face_search_requests', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.face_search_requests',
      'match_threshold', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.face_search_requests',
      'query_object_key', 'INSERT')
  THEN RAISE EXCEPTION 'API face write rights too broad'; END IF;
  -- Worker and identity still hold no consent or enrollment rights.
  FOREACH t IN ARRAY ARRAY['marathon_worker_role', 'marathon_identity_role',
      'marathon_public_role'] LOOP
    IF has_any_column_privilege(t, 'marathon.face_enrollments', 'SELECT,INSERT,UPDATE')
      OR has_any_column_privilege(t, 'marathon.participant_consent_events', 'SELECT,INSERT')
      OR has_any_column_privilege(t, 'marathon.face_search_requests', 'SELECT,INSERT,UPDATE')
    THEN RAISE EXCEPTION 'face consent or enrollment rights granted to %', t; END IF;
  END LOOP;
  -- Definer exposure: the search contribution to the API only; deletion to the worker.
  IF NOT has_function_privilege('marathon_app_role',
      'marathon.contribute_face_search_match(uuid,uuid,numeric)', 'EXECUTE')
    OR has_function_privilege('marathon_worker_role',
      'marathon.contribute_face_search_match(uuid,uuid,numeric)', 'EXECUTE')
    OR has_function_privilege('marathon_public_role',
      'marathon.contribute_face_search_match(uuid,uuid,numeric)', 'EXECUTE')
    OR has_function_privilege('marathon_app_role',
      'marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric)', 'EXECUTE')
    OR (SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE oid =
      'marathon.contribute_face_search_match(uuid,uuid,numeric)'::regprocedure)
      <> 'marathon_face_search'
  THEN RAISE EXCEPTION 'face search contribution exposure wrong'; END IF;
  FOREACH t IN ARRAY ARRAY['pending_face_enrollment_deletions(uuid,integer)',
      'confirm_face_enrollment_deleted(uuid,uuid[])', 'list_face_retention_scopes(integer)',
      'request_face_data_deletion(uuid)', 'confirm_face_collection_deleted(uuid)'] LOOP
    IF NOT has_function_privilege('marathon_worker_role', 'marathon.' || t, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', 'marathon.' || t, 'EXECUTE')
      OR has_function_privilege('marathon_public_role', 'marathon.' || t, 'EXECUTE')
      OR (SELECT pg_get_userbyid(proowner) FROM pg_proc
          WHERE oid = ('marathon.' || t)::regprocedure) <> 'marathon_face_retention'
      OR NOT (SELECT prosecdef FROM pg_proc WHERE oid = ('marathon.' || t)::regprocedure)
    THEN RAISE EXCEPTION 'face deletion function exposure wrong: %', t; END IF;
  END LOOP;
  IF (SELECT count(*) FROM pg_policy WHERE polname = 'face_retention_enrollment_scopes'
      AND polrelid = 'marathon.face_enrollments'::regclass AND polcmd = 'r'
      AND polroles = ARRAY['marathon_face_retention'::regrole::oid]) <> 1
    OR EXISTS (SELECT FROM pg_policy WHERE polname = 'face_retention_enrollment_scopes'
      AND polcmd <> 'r')
  THEN RAISE EXCEPTION 'face enrollment retention policy wrong'; END IF;
  -- Lifecycle guards present and enabled.
  IF (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled = 'O' AND (
      (tgrelid = 'marathon.face_enrollments'::regclass AND tgfoid =
        'marathon.guard_face_enrollment_lifecycle()'::regprocedure)
      OR (tgrelid = 'marathon.face_search_requests'::regclass AND tgfoid =
        'marathon.guard_face_search_lifecycle()'::regprocedure))) <> 2
  THEN RAISE EXCEPTION 'face lifecycle guards missing'; END IF;
END; $test$;
ROLLBACK;
