-- P6-065: disposable database only. Catalog, grants and RLS; all fixtures roll back.
BEGIN;
DO $test$
DECLARE r text; f record;
BEGIN
  IF to_regclass('marathon.daily_statistics') IS NULL THEN RAISE EXCEPTION '0039 required'; END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
          WHERE oid = 'marathon.daily_statistics'::regclass) THEN
    RAISE EXCEPTION 'daily_statistics needs forced RLS'; END IF;
  -- Totals only: a new column must be a deliberate, reviewed decision.
  IF (SELECT array_agg(attname::text ORDER BY attnum) FROM pg_attribute
      WHERE attrelid = 'marathon.daily_statistics'::regclass AND attnum > 0 AND NOT attisdropped)
     <> ARRAY['day','metric','event_id','source','total'] THEN
    RAISE EXCEPTION 'daily_statistics holds more than totals'; END IF;
  FOREACH r IN ARRAY ARRAY['marathon_app_role','marathon_worker_role','marathon_public_role',
    'marathon_identity_role'] LOOP
    IF has_table_privilege(r, 'marathon.daily_statistics', 'SELECT,INSERT,UPDATE,DELETE')
      OR has_any_column_privilege(r, 'marathon.daily_statistics', 'SELECT,INSERT,UPDATE') THEN
      RAISE EXCEPTION '% reaches daily_statistics directly', r; END IF;
  END LOOP;
  IF has_table_privilege('marathon_platform_admin_resolver', 'marathon.daily_statistics', 'DELETE')
    OR has_column_privilege('marathon_platform_admin_resolver', 'marathon.daily_statistics',
      'event_id', 'UPDATE')
    OR has_column_privilege('marathon_platform_admin_resolver', 'marathon.orders',
      'order_reference', 'SELECT')
    OR has_column_privilege('marathon_platform_admin_resolver', 'marathon.orders',
      'registration_id', 'SELECT') THEN
    RAISE EXCEPTION 'the definer holds more than it needs'; END IF;
  FOR f IN SELECT p.oid, p.proname, p.prosecdef, p.proconfig, p.proacl, p.proowner FROM pg_proc p
    WHERE p.oid IN ('marathon.count_statistic(text,uuid,text)'::regprocedure,
      'marathon.admin_statistics(uuid,integer,uuid)'::regprocedure) LOOP
    IF pg_get_userbyid(f.proowner) <> 'marathon_platform_admin_resolver' OR NOT f.prosecdef
      OR NOT ('search_path=pg_catalog, marathon, pg_temp' = ANY (f.proconfig))
      OR EXISTS (SELECT 1 FROM aclexplode(coalesce(f.proacl, acldefault('f', f.proowner))) a
                 WHERE a.grantee = 0)
      OR has_function_privilege('marathon_worker_role', f.oid, 'EXECUTE')
      OR has_function_privilege('marathon_public_role', f.oid, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', f.oid, 'EXECUTE')
        <> (f.proname = 'count_statistic')
      OR has_function_privilege('marathon_identity_role', f.oid, 'EXECUTE')
        <> (f.proname = 'admin_statistics')
    THEN RAISE EXCEPTION 'unsafe statistics function %', f.proname; END IF;
  END LOOP;
END; $test$;
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
  PERFORM marathon.admin_statistics('99000000-0000-4000-8000-000000000001', 30);
  RAISE EXCEPTION 'unauthorized statistics';
EXCEPTION WHEN insufficient_privilege THEN NULL;
END; $test$;
RESET ROLE;
SET LOCAL ROLE marathon_app_role;
DO $test$
DECLARE bad record;
BEGIN
  IF NOT marathon.count_statistic('visit', NULL, 'unknown')
    OR NOT marathon.count_statistic('visit', NULL, 'unknown') THEN
    RAISE EXCEPTION 'visit not counted'; END IF;
  IF marathon.count_statistic('gallery', '99000000-0000-4000-8000-000000000002', NULL) THEN
    RAISE EXCEPTION 'counted an unknown event'; END IF;
  FOR bad IN SELECT * FROM (VALUES ('page', 'unknown'), ('visit', 'someone'), ('visit', NULL),
    ('gallery', NULL), (NULL, 'unknown')) AS v(metric, source) LOOP
    BEGIN
      PERFORM marathon.count_statistic(bad.metric, NULL, bad.source);
      RAISE EXCEPTION 'counted % from %', bad.metric, bad.source;
    EXCEPTION WHEN check_violation OR not_null_violation THEN NULL;
    END;
  END LOOP;
END; $test$;
RESET ROLE;
DO $test$
BEGIN
  IF (SELECT array_agg(total ORDER BY total) FROM marathon.daily_statistics
      WHERE metric = 'visit' AND source = 'unknown'
        AND day = (now() AT TIME ZONE 'Asia/Karachi')::date) <> ARRAY[2::bigint] THEN
    RAISE EXCEPTION 'two visits must make one row of two'; END IF;
END; $test$;
ROLLBACK;
