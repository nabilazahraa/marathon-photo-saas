\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
INSERT INTO marathon.platform_admins(user_id) VALUES ('11000000-0000-4000-8000-000000000001');
DO $test$ DECLARE f text; r text; t text; BEGIN
  IF (SELECT version_num FROM public.alembic_version)NOT IN ('0014','0015','0016','0017','0018') THEN
    RAISE EXCEPTION 'failed-job migration missing'; END IF;
  IF EXISTS(SELECT FROM pg_roles WHERE rolname='marathon_failed_job_resolver' AND
    (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS(SELECT FROM pg_auth_members WHERE member='marathon_failed_job_resolver'::regrole
      OR roleid='marathon_failed_job_resolver'::regrole)
  THEN RAISE EXCEPTION 'unsafe failed-job authority'; END IF;
  FOREACH f IN ARRAY ARRAY['lock_failed_job_admin(uuid)',
    'admin_list_failed_jobs(uuid,integer,text,uuid)','admin_retry_failed_job(uuid,text,uuid)'] LOOP
    IF NOT EXISTS(SELECT FROM pg_proc WHERE oid=to_regprocedure('marathon.'||f)
      AND prosecdef AND proowner='marathon_failed_job_resolver'::regrole
      AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp']
      AND NOT EXISTS(SELECT FROM aclexplode(proacl) WHERE grantee=0))
    THEN RAISE EXCEPTION 'unsafe failed-job function'; END IF;
    IF EXISTS(SELECT FROM pg_proc p,LATERAL aclexplode(p.proacl) a
      WHERE p.oid=to_regprocedure('marathon.'||f) AND
        (a.grantee NOT IN ('marathon_failed_job_resolver'::regrole,
          CASE WHEN f='lock_failed_job_admin(uuid)' THEN 'marathon_upload_cleanup'::regrole
            ELSE 'marathon_identity_role'::regrole END) OR a.is_grantable))
    THEN RAISE EXCEPTION 'excess failed-job execution grant'; END IF;
    FOREACH r IN ARRAY ARRAY['marathon_app_role','marathon_worker_role','marathon_public_role'] LOOP
      IF has_function_privilege(r,'marathon.'||f,'EXECUTE') THEN
        RAISE EXCEPTION 'unauthorized failed-job execute'; END IF;
    END LOOP;
    IF has_function_privilege('marathon_identity_role','marathon.'||f,'EXECUTE')
      IS DISTINCT FROM (f<>'lock_failed_job_admin(uuid)') THEN
      RAISE EXCEPTION 'identity execution scope'; END IF;
  END LOOP;
  FOREACH t IN ARRAY ARRAY['photo_processing_jobs','photo_validation_jobs','job_publications',
    'bib_rematch_pages','upload_cleanup_jobs','photo_upload_sessions','platform_admins',
    'platform_audit_events'] LOOP
    IF NOT EXISTS(SELECT FROM pg_class WHERE oid=to_regclass('marathon.'||t)
      AND relrowsecurity AND relforcerowsecurity) THEN RAISE EXCEPTION 'RLS missing'; END IF;
    IF has_any_column_privilege('marathon_identity_role','marathon.'||t,'SELECT,UPDATE')
      OR has_table_privilege('marathon_failed_job_resolver','marathon.'||t,'DELETE,TRUNCATE')
    THEN RAISE EXCEPTION 'broad direct privileges'; END IF;
  END LOOP;
  IF has_schema_privilege('marathon_failed_job_resolver','marathon','CREATE')
    OR has_column_privilege('marathon_failed_job_resolver','marathon.upload_cleanup_jobs','status','UPDATE')
    OR has_column_privilege('marathon_failed_job_resolver','marathon.photo_processing_jobs','status','UPDATE')
    OR has_column_privilege('marathon_failed_job_resolver','marathon.photo_upload_sessions','object_key','SELECT')
    OR has_column_privilege('marathon_failed_job_resolver','marathon.photo_validation_jobs','source_filename','SELECT')
    OR has_any_column_privilege('marathon_failed_job_resolver','marathon.photos','SELECT')
    OR has_any_column_privilege('marathon_failed_job_resolver','marathon.registrations','SELECT')
    OR has_function_privilege('marathon_identity_role','marathon.retry_upload_cleanup(uuid,uuid)','EXECUTE')
    OR has_function_privilege('marathon_failed_job_resolver',
      'marathon.retry_upload_cleanup(uuid,uuid)','EXECUTE')
  THEN RAISE EXCEPTION 'failed-job authority too broad'; END IF;
  IF NOT EXISTS(SELECT FROM pg_proc WHERE oid=
    'marathon.admin_recover_upload_cleanup(uuid,uuid,uuid)'::regprocedure
    AND prosecdef AND proowner='marathon_upload_cleanup'::regrole
    AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp']
    AND NOT EXISTS(SELECT FROM aclexplode(proacl) WHERE grantee=0))
  THEN RAISE EXCEPTION 'internal recovery bridge unsafe'; END IF;
  IF EXISTS(SELECT FROM pg_proc p,LATERAL aclexplode(p.proacl) a
    WHERE p.oid='marathon.admin_recover_upload_cleanup(uuid,uuid,uuid)'::regprocedure
      AND (a.grantee NOT IN ('marathon_upload_cleanup'::regrole,
        'marathon_failed_job_resolver'::regrole) OR a.is_grantable))
  THEN RAISE EXCEPTION 'excess recovery bridge grant'; END IF;
  FOREACH r IN ARRAY ARRAY['marathon_identity_role','marathon_app_role',
    'marathon_worker_role','marathon_public_role'] LOOP
    IF has_function_privilege(r,'marathon.admin_recover_upload_cleanup(uuid,uuid,uuid)','EXECUTE')
    THEN RAISE EXCEPTION 'internal bridge exposed'; END IF;
  END LOOP;
END; $test$;
SET LOCAL ROLE marathon_identity_role;
SELECT count(*) FROM marathon.admin_list_failed_jobs('11000000-0000-4000-8000-000000000001');
DO $test$ BEGIN
  BEGIN
    PERFORM marathon.admin_list_failed_jobs(NULL);
    RAISE EXCEPTION 'anonymous administrator accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  BEGIN
    PERFORM marathon.lock_failed_job_admin(gen_random_uuid());
    RAISE EXCEPTION 'internal guard exposed';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END; $test$;
RESET ROLE;
SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id','',true);
DO $test$ BEGIN
  IF EXISTS(SELECT FROM marathon.photo_processing_jobs) OR EXISTS(SELECT FROM marathon.photos)
  THEN RAISE EXCEPTION 'missing tenant scope exposed data'; END IF;
END; $test$;
RESET ROLE;
ROLLBACK;
