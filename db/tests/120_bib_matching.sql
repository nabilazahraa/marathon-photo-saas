\set ON_ERROR_STOP on
BEGIN;
DO $test$
BEGIN
  IF (SELECT version_num FROM public.alembic_version) NOT IN ('0012','0013','0014','0015','0016','0017','0018')
    OR NOT EXISTS(SELECT 1 FROM pg_constraint WHERE
      conrelid='marathon.photo_registration_matches'::regclass AND conname='logical_photo_registration_match')
  THEN RAISE EXCEPTION 'matching migration missing'; END IF;
  IF (SELECT count(*) FROM pg_class WHERE relnamespace='marathon'::regnamespace
      AND relname IN ('bib_rematch_state','bib_rematch_pages','bib_rematch_jobs','photo_match_evidence',
        'photo_match_validity_events','photo_bib_snapshots','photo_bib_evaluations')
      AND relrowsecurity AND relforcerowsecurity)<>7
  THEN RAISE EXCEPTION 'matching tables must force RLS'; END IF;
  IF has_table_privilege('marathon_worker_role','marathon.photo_match_evidence','INSERT,UPDATE,DELETE,TRUNCATE')
    OR has_table_privilege('marathon_worker_role','marathon.photo_match_validity_events','INSERT,UPDATE,DELETE,TRUNCATE')
    OR has_column_privilege('marathon_worker_role','marathon.photo_registration_matches','is_active','UPDATE')
    OR has_schema_privilege('marathon_bib_matching','marathon','CREATE')
    OR has_column_privilege('marathon_bib_matching','marathon.registrations','email_normalized','SELECT')
    OR has_table_privilege('marathon_bib_matching','marathon.photo_registration_matches','DELETE')
  THEN RAISE EXCEPTION 'matching authority too broad'; END IF;
  IF has_function_privilege('marathon_app_role',
      'marathon.schedule_bib_rematch_page(uuid,uuid,integer)','EXECUTE')
    OR has_function_privilege('marathon_public_role',
      'marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric)','EXECUTE')
  THEN RAISE EXCEPTION 'matching function exposed'; END IF;
END; $test$;
SET LOCAL ROLE marathon_worker_role;
SELECT set_config('marathon.organization_id','',true);
DO $test$ BEGIN
  IF EXISTS(SELECT FROM marathon.photo_match_evidence) OR EXISTS(SELECT FROM marathon.bib_rematch_pages)
  THEN RAISE EXCEPTION 'matching missing context leaked'; END IF;
  BEGIN
    PERFORM marathon.lock_bib_event('00000000-0000-4000-8000-000000000001');
    RAISE EXCEPTION 'missing context function accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END; $test$;
RESET ROLE;
ROLLBACK;
