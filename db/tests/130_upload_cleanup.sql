\set ON_ERROR_STOP on
BEGIN;
DO $test$ DECLARE f text; role_name text; BEGIN
  IF (SELECT version_num FROM public.alembic_version)NOT IN ('0013','0014','0015','0016','0017','0018') THEN
    RAISE EXCEPTION 'cleanup migration missing'; END IF;
  IF (SELECT count(*) FROM pg_class WHERE oid IN ('marathon.upload_cleanup_jobs'::regclass,
      'marathon.upload_batch_cleanup_state'::regclass) AND relrowsecurity AND relforcerowsecurity)<>2 THEN RAISE EXCEPTION 'cleanup RLS missing'; END IF;
  FOREACH role_name IN ARRAY ARRAY['marathon_worker_role','marathon_app_role',
      'marathon_identity_role','marathon_public_role'] LOOP
    IF has_any_column_privilege(role_name,'marathon.upload_cleanup_jobs','SELECT,INSERT,UPDATE')
      OR has_table_privilege(role_name,'marathon.upload_cleanup_jobs','DELETE,TRUNCATE')
    OR has_any_column_privilege(role_name,'marathon.upload_batch_cleanup_state','SELECT,INSERT,UPDATE')
      OR has_table_privilege(role_name,'marathon.upload_batch_cleanup_state','DELETE,TRUNCATE')
    THEN RAISE EXCEPTION 'direct cleanup rights'; END IF;
  END LOOP;
  FOREACH f IN ARRAY ARRAY['prepare_upload_cleanup(uuid,integer)','claim_upload_cleanup(uuid,uuid)',
      'lock_upload_cleanup(uuid,uuid,uuid)','finish_upload_cleanup(uuid,uuid,uuid,text)',
      'retry_upload_cleanup(uuid,uuid)','upload_original_referenced(uuid,uuid)'] LOOP
    IF NOT has_function_privilege('marathon_worker_role','marathon.'||f,'EXECUTE') OR
      has_function_privilege('marathon_app_role','marathon.'||f,'EXECUTE') OR
      has_function_privilege('marathon_public_role','marathon.'||f,'EXECUTE') OR
      NOT EXISTS(SELECT FROM pg_proc WHERE oid=to_regprocedure('marathon.'||f)
        AND prosecdef AND proowner='marathon_upload_cleanup'::regrole
        AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp'])
    THEN RAISE EXCEPTION 'cleanup interface unsafe'; END IF;
  END LOOP;
  IF has_any_column_privilege('marathon_worker_role','marathon.photo_upload_sessions','UPDATE') OR
    has_column_privilege('marathon_worker_role','marathon.photo_upload_sessions',
      'provider_multipart_upload_id','SELECT') OR
    has_any_column_privilege('marathon_worker_role','marathon.photo_upload_batches','UPDATE') OR
    has_any_column_privilege('marathon_upload_cleanup','marathon.registrations','SELECT') OR
    has_schema_privilege('marathon_upload_cleanup','marathon','CREATE')
  THEN RAISE EXCEPTION 'cleanup authority too broad'; END IF;
END; $test$;
SET LOCAL ROLE marathon_worker_role;
SELECT set_config('marathon.organization_id','',true);
DO $test$ BEGIN
  BEGIN
    PERFORM marathon.prepare_upload_cleanup('00000000-0000-4000-8000-000000000001',1);
    RAISE EXCEPTION 'missing scope accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  IF EXISTS(SELECT FROM marathon.lock_upload_cleanup(gen_random_uuid(),gen_random_uuid(),gen_random_uuid()))
  THEN RAISE EXCEPTION 'missing scope leaked'; END IF;
END; $test$;
RESET ROLE;
ROLLBACK;
