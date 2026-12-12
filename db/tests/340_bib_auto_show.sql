-- 0034 bib auto-show: detected_bib_placements is tenant-isolated, hidden for deleted photos,
-- insert-only for the worker and read-only for the API; photo_purchasable stays an invoker
-- function with a pinned search path that only the API may call. Behaviour is tested in
-- apps/api/tests/test_bib_auto_show_p4_012.py and test_bib_auto_show_gallery_p4_012.py.
BEGIN;
DO $test$
DECLARE f regprocedure; t regclass;
BEGIN
  f := to_regprocedure('marathon.photo_purchasable(uuid,uuid,uuid,uuid)');
  t := to_regclass('marathon.detected_bib_placements');
  -- Probe the feature, not the version: migrations merge out of number order.
  IF f IS NULL OR t IS NULL
    OR position('detected_bib_placements' IN (SELECT prosrc FROM pg_proc WHERE oid = f)) = 0 THEN
    RAISE EXCEPTION 'bib auto-show requires migration 0034';
  END IF;
  IF (SELECT prosecdef FROM pg_proc WHERE oid = f)
    OR NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid = f
      AND proconfig @> ARRAY['search_path=pg_catalog, pg_temp']) THEN
    RAISE EXCEPTION 'photo_purchasable must stay SECURITY INVOKER with a pinned search path';
  END IF;
  IF has_function_privilege('public', f, 'EXECUTE')
    OR NOT has_function_privilege('marathon_app_role', f, 'EXECUTE') THEN
    RAISE EXCEPTION 'photo_purchasable has the wrong callers';
  END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid = t) THEN
    RAISE EXCEPTION 'detected_bib_placements must force row level security';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'detected_bib_placements' AND policyname = 'tenant_isolation'
      AND permissive = 'PERMISSIVE')
    OR NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'detected_bib_placements' AND policyname = 'deleted_photo_hidden'
      AND permissive = 'RESTRICTIVE'
      AND roles @> ARRAY['marathon_app_role', 'marathon_public_role']::name[]) THEN
    RAISE EXCEPTION 'detected_bib_placements is missing its tenant or deleted-photo policy';
  END IF;
  IF NOT has_table_privilege('marathon_worker_role', t, 'INSERT')
    OR NOT has_table_privilege('marathon_worker_role', t, 'SELECT')
    OR has_table_privilege('marathon_worker_role', t, 'UPDATE,DELETE,TRUNCATE')
    OR NOT has_table_privilege('marathon_app_role', t, 'SELECT')
    OR has_table_privilege('marathon_app_role', t, 'INSERT,UPDATE,DELETE,TRUNCATE')
    OR has_table_privilege('marathon_public_role', t, 'SELECT,INSERT,UPDATE,DELETE')
    OR has_table_privilege('marathon_identity_role', t, 'SELECT,INSERT,UPDATE,DELETE')
    OR has_table_privilege('public', t, 'SELECT,INSERT,UPDATE,DELETE')
    OR NOT has_table_privilege('marathon_bib_matching', t, 'SELECT')
    OR has_table_privilege('marathon_bib_matching', t, 'INSERT,UPDATE,DELETE,TRUNCATE') THEN
    RAISE EXCEPTION 'detected_bib_placements has the wrong grants';
  END IF;
END; $test$;
ROLLBACK;
