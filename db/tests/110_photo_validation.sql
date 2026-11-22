\set ON_ERROR_STOP on
BEGIN;
DO $test$
BEGIN
  IF (SELECT count(*) FROM pg_class WHERE oid IN ('marathon.photo_validation_jobs'::regclass,
      'marathon.job_publications'::regclass) AND relrowsecurity AND relforcerowsecurity)<>2
  THEN RAISE EXCEPTION 'validation tables must force RLS'; END IF;
  IF has_any_column_privilege('marathon_worker_role','marathon.app_users','SELECT')
    OR has_any_column_privilege('marathon_worker_role','marathon.organizations','SELECT')
    OR has_column_privilege('marathon_worker_role','marathon.registrations','email_normalized','SELECT')
    OR has_column_privilege('marathon_worker_role','marathon.photo_upload_sessions',
                           'provider_multipart_upload_id','SELECT')
    OR has_any_column_privilege('marathon_worker_role','marathon.photo_upload_batches','UPDATE')
    OR has_column_privilege('marathon_worker_role','marathon.photo_validation_jobs','source_filename','UPDATE')
    OR has_column_privilege('marathon_worker_role','marathon.job_publications','purpose','UPDATE')
    OR has_any_column_privilege('marathon_worker_role','marathon.photo_validation_jobs','INSERT')
  THEN RAISE EXCEPTION 'validation worker privileges are too broad'; END IF;
  IF NOT has_function_privilege('marathon_worker_role','marathon.lock_validation_scope(uuid)','EXECUTE')
    OR has_function_privilege('marathon_app_role','marathon.lock_validation_scope(uuid)','EXECUTE')
    OR has_function_privilege('marathon_public_role','marathon.lock_validation_scope(uuid)','EXECUTE')
  THEN RAISE EXCEPTION 'validation function privileges are unsafe'; END IF;
END;
$test$;
SET LOCAL ROLE marathon_worker_role;
SELECT set_config('marathon.organization_id','',true);
DO $test$
BEGIN
  IF EXISTS(SELECT FROM marathon.photo_validation_jobs) OR EXISTS(SELECT FROM marathon.job_publications)
    OR marathon.lock_validation_scope('00000000-0000-4000-8000-000000000001')
  THEN RAISE EXCEPTION 'missing tenant context must deny validation access'; END IF;
END;
$test$;
RESET ROLE;
ROLLBACK;
