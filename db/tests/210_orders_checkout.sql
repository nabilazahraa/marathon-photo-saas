-- 0021 orders and checkout: grant, RLS and immutability assertions (read-only).
BEGIN;
DO $test$
DECLARE t text;
  r text;
BEGIN
  -- Probe the feature, not the version: migrations merge out of number order (P4-004).
  IF to_regclass('marathon.order_snapshots') IS NULL THEN
    RAISE EXCEPTION 'orders and checkout require migration 0021';
  END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
      WHERE oid = 'marathon.event_gallery_settings'::regclass)
    OR has_table_privilege('marathon_app_role', 'marathon.event_gallery_settings', 'DELETE,TRUNCATE')
    OR has_column_privilege('marathon_app_role', 'marathon.event_gallery_settings', 'event_id', 'UPDATE')
    OR has_any_column_privilege('marathon_worker_role', 'marathon.event_gallery_settings', 'SELECT,INSERT,UPDATE')
    OR has_any_column_privilege('marathon_public_role', 'marathon.event_gallery_settings', 'SELECT,INSERT,UPDATE')
  THEN RAISE EXCEPTION 'gallery settings authority wrong'; END IF;
  FOREACH t IN ARRAY ARRAY['marathon.order_snapshots','marathon.order_checkouts'] LOOP
    IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid = t::regclass)
    THEN RAISE EXCEPTION '% must force RLS', t; END IF;
    -- The API may read and insert; nobody may rewrite, delete or truncate a snapshot.
    IF NOT has_table_privilege('marathon_app_role', t, 'SELECT,INSERT')
      OR has_table_privilege('marathon_app_role', t, 'DELETE,TRUNCATE')
      OR has_any_column_privilege('marathon_app_role', t, 'UPDATE')
    THEN RAISE EXCEPTION 'API authority on % wrong', t; END IF;
    FOREACH r IN ARRAY ARRAY['marathon_worker_role','marathon_public_role',
        'marathon_identity_role','marathon_platform_auditor'] LOOP
      IF has_any_column_privilege(r, t, 'SELECT,INSERT,UPDATE')
        OR has_table_privilege(r, t, 'DELETE,TRUNCATE')
      THEN RAISE EXCEPTION '% granted on %', r, t; END IF;
    END LOOP;
  END LOOP;
  IF NOT has_function_privilege('marathon_app_role',
      'marathon.photo_purchasable(uuid,uuid,uuid,uuid)', 'EXECUTE')
    OR has_function_privilege('marathon_public_role',
      'marathon.photo_purchasable(uuid,uuid,uuid,uuid)', 'EXECUTE')
    OR has_function_privilege('marathon_worker_role',
      'marathon.photo_purchasable(uuid,uuid,uuid,uuid)', 'EXECUTE')
    OR (SELECT prosecdef FROM pg_proc
         WHERE oid = 'marathon.photo_purchasable(uuid,uuid,uuid,uuid)'::regprocedure)
  THEN RAISE EXCEPTION 'purchase eligibility function exposure wrong'; END IF;
  IF EXISTS (SELECT FROM pg_attribute WHERE attrelid = 'marathon.events'::regclass
      AND attname = 'prepaid_gallery')
    OR NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname = 'marathon'
      AND indexname = 'one_live_free_event_entitlement')
  THEN RAISE EXCEPTION 'gallery mode or free entitlement guard missing'; END IF;
  FOREACH t IN ARRAY ARRAY['order_snapshot_guard','order_checkout_guard',
      'freeze_snapshotted_order'] LOOP
    IF NOT EXISTS (SELECT FROM pg_trigger WHERE tgname = t AND NOT tgisinternal)
    THEN RAISE EXCEPTION 'trigger % missing', t; END IF;
  END LOOP;
END;
$test$;

-- Missing tenant context denies reads and writes.
SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
  IF EXISTS (SELECT FROM marathon.order_snapshots) OR EXISTS (SELECT FROM marathon.order_checkouts)
  THEN RAISE EXCEPTION 'order rows visible without tenant context'; END IF;
  BEGIN
    INSERT INTO marathon.order_checkouts(organization_id, event_id, order_id)
      VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid());
    RAISE EXCEPTION 'checkout insert accepted without tenant context';
  EXCEPTION WHEN insufficient_privilege OR invalid_parameter_value THEN NULL;
  END;
END;
$test$;
RESET ROLE;
ROLLBACK;
