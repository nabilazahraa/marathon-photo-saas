-- 0017 photo deletion: authority, grant and RLS assertions (read-only).
BEGIN;
DO $test$
DECLARE t text;
BEGIN
  IF (SELECT version_num FROM public.alembic_version) NOT IN ('0017','0018') THEN
    RAISE EXCEPTION 'photo deletion requires migration 0017';
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'marathon_photo_deletion'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole))
    OR has_schema_privilege('marathon_photo_deletion', 'marathon', 'CREATE')
  THEN RAISE EXCEPTION 'photo deletion authority unsafe'; END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
      WHERE oid = 'marathon.photo_deletions'::regclass)
  THEN RAISE EXCEPTION 'photo_deletions must force RLS'; END IF;
  -- No tenant, worker or participant role may delete, rewrite or truncate tombstones.
  FOREACH t IN ARRAY ARRAY['marathon_app_role','marathon_worker_role','marathon_public_role',
      'marathon_identity_role'] LOOP
    IF has_table_privilege(t, 'marathon.photo_deletions', 'DELETE,TRUNCATE')
      OR has_any_column_privilege(t, 'marathon.photo_deletions', 'UPDATE')
      OR has_table_privilege(t, 'marathon.photos', 'DELETE,TRUNCATE')
      OR has_table_privilege(t, 'marathon.photo_variants', 'DELETE,TRUNCATE')
      OR has_table_privilege(t, 'marathon.photo_usage_events', 'DELETE,TRUNCATE,UPDATE')
    THEN RAISE EXCEPTION 'tenant delete or tombstone rewrite granted to %', t; END IF;
  END LOOP;
  IF NOT has_column_privilege('marathon_app_role', 'marathon.photo_deletions', 'photo_id', 'INSERT')
    OR has_column_privilege('marathon_app_role', 'marathon.photo_deletions', 'purge_status', 'INSERT')
    OR has_column_privilege('marathon_app_role', 'marathon.photo_deletions', 'deleted_at', 'INSERT')
    OR has_any_column_privilege('marathon_worker_role', 'marathon.photo_deletions', 'INSERT')
    OR has_any_column_privilege('marathon_public_role', 'marathon.photo_deletions', 'INSERT')
  THEN RAISE EXCEPTION 'tombstone insert authority wrong'; END IF;
  IF has_function_privilege('marathon_app_role',
      'marathon.admin_reverse_photo_usage(uuid,uuid,text)', 'EXECUTE')
    OR has_function_privilege('marathon_worker_role',
      'marathon.admin_reverse_photo_usage(uuid,uuid,text)', 'EXECUTE')
    OR has_function_privilege('marathon_public_role',
      'marathon.admin_reverse_photo_usage(uuid,uuid,text)', 'EXECUTE')
    OR NOT has_function_privilege('marathon_identity_role',
      'marathon.admin_reverse_photo_usage(uuid,uuid,text)', 'EXECUTE')
  THEN RAISE EXCEPTION 'platform reversal exposure wrong'; END IF;
  FOREACH t IN ARRAY ARRAY['marathon.claim_photo_purge(uuid,uuid)',
      'marathon.lock_photo_purge(uuid,uuid,uuid)',
      'marathon.finish_photo_purge(uuid,uuid,uuid,text)'] LOOP
    IF NOT has_function_privilege('marathon_worker_role', t, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', t, 'EXECUTE')
      OR has_function_privilege('marathon_public_role', t, 'EXECUTE')
      OR has_function_privilege('marathon_identity_role', t, 'EXECUTE')
    THEN RAISE EXCEPTION 'purge function exposure wrong: %', t; END IF;
  END LOOP;
  -- Hidden everywhere: one restrictive policy per photo-scoped table for API/participants.
  FOREACH t IN ARRAY ARRAY['photos','photo_variants','photo_processing_jobs',
      'photo_registration_matches','photo_match_evidence','photo_bib_evaluations',
      'photo_bib_snapshots','detected_bibs','detected_faces','bib_rematch_jobs',
      'photo_variant_uploads'] LOOP
    IF NOT EXISTS (SELECT FROM pg_policies WHERE schemaname = 'marathon' AND tablename = t
        AND policyname = 'deleted_photo_hidden' AND permissive = 'RESTRICTIVE'
        AND roles @> ARRAY['marathon_app_role','marathon_public_role']::name[]
        AND NOT roles && ARRAY['marathon_worker_role']::name[])
    THEN RAISE EXCEPTION 'deleted photo not hidden on %', t; END IF;
  END LOOP;
  -- Commerce rows stay visible after deletion (owner decision, 4 Dec 2026).
  IF EXISTS (SELECT FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename IN ('order_items','download_entitlements','download_events')
      AND policyname = 'deleted_photo_hidden')
  THEN RAISE EXCEPTION 'commerce rows must stay visible'; END IF;
  -- Definer functions: SECURITY DEFINER, owned by the NOLOGIN authority, fixed search_path,
  -- no PUBLIC execute.
  FOREACH t IN ARRAY ARRAY['claim_photo_purge(uuid,uuid)','lock_photo_purge(uuid,uuid,uuid)',
      'finish_photo_purge(uuid,uuid,uuid,text)','list_photo_purge_scopes(integer)',
      'admin_reverse_photo_usage(uuid,uuid,text)'] LOOP
    IF NOT EXISTS (SELECT FROM pg_proc WHERE oid = to_regprocedure('marathon.' || t)
        AND prosecdef AND proowner = 'marathon_photo_deletion'::regrole
        AND proconfig = ARRAY['search_path=pg_catalog, marathon, pg_temp']
        AND NOT EXISTS (SELECT FROM aclexplode(proacl) WHERE grantee = 0))
    THEN RAISE EXCEPTION 'unsafe photo deletion function %', t; END IF;
  END LOOP;
  IF has_function_privilege('marathon_app_role', 'marathon.list_photo_purge_scopes(integer)',
      'EXECUTE')
    OR NOT has_function_privilege('marathon_worker_role',
      'marathon.list_photo_purge_scopes(integer)', 'EXECUTE')
  THEN RAISE EXCEPTION 'purge scope listing exposure wrong'; END IF;
  -- Ledger: worker insert-only on identity columns; nobody updates or deletes it.
  IF NOT has_column_privilege('marathon_worker_role', 'marathon.photo_variant_uploads',
      'object_key', 'INSERT')
    OR has_any_column_privilege('marathon_worker_role', 'marathon.photo_variant_uploads',
      'SELECT,UPDATE')
    OR has_table_privilege('marathon_worker_role', 'marathon.photo_variant_uploads',
      'DELETE,TRUNCATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.photo_variant_uploads',
      'SELECT,INSERT,UPDATE')
  THEN RAISE EXCEPTION 'variant ledger authority wrong'; END IF;
  IF NOT EXISTS (SELECT FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'photo_usage_events' AND policyname = 'reversal_requires_platform_admin'
      AND permissive = 'RESTRICTIVE' AND cmd = 'INSERT')
  THEN RAISE EXCEPTION 'reversed usage not confined to platform reversal'; END IF;
  IF NOT EXISTS (SELECT FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'photos' AND policyname = 'photo_deletion_no_update'
      AND permissive = 'RESTRICTIVE' AND cmd = 'UPDATE' AND with_check = 'false')
  THEN RAISE EXCEPTION 'photo lock policy must refuse updates'; END IF;
END; $test$;

-- Behavioural reversal refusal for an accepted photo is in apps/api/tests/test_photo_deletion.py
-- (v0.2's own trigger rejects a never-accepted photo before RLS is reached).
SET LOCAL ROLE marathon_worker_role;
SELECT set_config('marathon.organization_id', '00000000-0000-4000-8000-000000000001', true);
DO $test$ BEGIN
  BEGIN
    PERFORM marathon.claim_photo_purge('00000000-0000-4000-8000-000000000002', NULL);
    RAISE EXCEPTION 'purge claim without token accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END; $test$;
RESET ROLE;
ROLLBACK;
