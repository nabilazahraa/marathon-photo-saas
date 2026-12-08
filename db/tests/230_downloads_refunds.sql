-- 0023 downloads and refunds: grant, RLS and guard assertions (read-only).
BEGIN;
DO $test$
DECLARE r text;
BEGIN
  IF (SELECT version_num FROM public.alembic_version) < '0023' THEN
    RAISE EXCEPTION 'downloads and refunds require migration 0023';
  END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
      WHERE oid = 'marathon.refund_lines'::regclass)
    OR NOT has_table_privilege('marathon_app_role', 'marathon.refund_lines', 'SELECT,INSERT')
    OR has_table_privilege('marathon_app_role', 'marathon.refund_lines', 'DELETE,TRUNCATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.refund_lines', 'UPDATE')
  THEN RAISE EXCEPTION 'refund line authority wrong'; END IF;
  FOREACH r IN ARRAY ARRAY['marathon_worker_role','marathon_public_role',
      'marathon_identity_role','marathon_platform_auditor'] LOOP
    IF has_any_column_privilege(r, 'marathon.refund_lines', 'SELECT,INSERT,UPDATE')
      OR has_table_privilege(r, 'marathon.refund_lines', 'DELETE,TRUNCATE')
    THEN RAISE EXCEPTION '% granted on refund lines', r; END IF;
  END LOOP;
  IF NOT EXISTS (SELECT FROM pg_trigger WHERE tgname = 'refund_line_guard' AND NOT tgisinternal)
  THEN RAISE EXCEPTION 'refund line guard missing'; END IF;
  -- Downloads last until the gallery closes: the guard requires a published event.
  IF (SELECT prosrc FROM pg_proc WHERE oid = 'marathon.validate_download_event()'::regprocedure)
     NOT LIKE '%ev.status = ''published''%'
  THEN RAISE EXCEPTION 'download guard does not require an open gallery'; END IF;
END;
$test$;

-- Missing tenant context denies reads and writes.
SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
  IF EXISTS (SELECT FROM marathon.refund_lines)
  THEN RAISE EXCEPTION 'refund lines visible without tenant context'; END IF;
  BEGIN
    INSERT INTO marathon.refund_lines(organization_id, event_id, refund_id, order_id,
      order_item_id, amount_minor)
      VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), gen_random_uuid(),
        gen_random_uuid(), 1);
    RAISE EXCEPTION 'refund line insert accepted without tenant context';
  EXCEPTION WHEN insufficient_privilege OR invalid_parameter_value OR foreign_key_violation
    THEN NULL;
  END;
END;
$test$;
RESET ROLE;
ROLLBACK;
