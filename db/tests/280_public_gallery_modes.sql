\set ON_ERROR_STOP on
-- 0029 public gallery modes: the public role learns only which published events of active
-- organizations are prepaid.
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql

DO $test$
DECLARE f regprocedure;
BEGIN
  -- Probe the feature, not the version: migrations merge out of number order.
  f := to_regprocedure('marathon.public_event_prepaid(uuid[])');
  IF f IS NULL THEN
    RAISE EXCEPTION 'public gallery modes require migration 0029';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
      WHERE p.oid = f AND p.prosecdef AND p.provolatile = 's'
        AND p.proconfig @> ARRAY['search_path=pg_catalog, marathon, pg_temp']
        AND r.rolname = 'marathon_public_directory_resolver') THEN
    RAISE EXCEPTION 'public_event_prepaid must be a pinned definer owned by the resolver';
  END IF;
  IF NOT has_function_privilege('marathon_public_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_app_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_identity_role', f, 'EXECUTE')
    OR has_function_privilege('marathon_worker_role', f, 'EXECUTE')
    OR has_function_privilege('public', f, 'EXECUTE') THEN
    RAISE EXCEPTION 'public_event_prepaid has the wrong callers';
  END IF;
  IF pg_get_function_result(f) <> 'TABLE(event_id uuid)' THEN
    RAISE EXCEPTION 'public_event_prepaid returns more than event ids';
  END IF;
  -- The resolver reads three columns through one narrow policy and can write nothing.
  IF NOT has_column_privilege('marathon_public_directory_resolver',
        'marathon.event_gallery_settings', 'prepaid', 'SELECT')
    OR has_column_privilege('marathon_public_directory_resolver',
        'marathon.event_gallery_settings', 'updated_at', 'SELECT')
    OR has_any_column_privilege('marathon_public_directory_resolver',
        'marathon.event_gallery_settings', 'INSERT,UPDATE')
    OR has_table_privilege('marathon_public_directory_resolver',
        'marathon.event_gallery_settings', 'DELETE,TRUNCATE')
    OR has_any_column_privilege('marathon_public_role',
        'marathon.event_gallery_settings', 'SELECT,INSERT,UPDATE') THEN
    RAISE EXCEPTION 'gallery settings grants widened';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
      AND tablename = 'event_gallery_settings' AND policyname = 'public_directory_gallery_settings'
      AND cmd = 'SELECT' AND permissive = 'PERMISSIVE'
      AND roles = ARRAY['marathon_public_directory_resolver']::name[]
      AND with_check IS NULL) THEN
    RAISE EXCEPTION 'resolver gallery settings policy wrong';
  END IF;
END; $test$;

-- Events in Org A (active): published paid prepaid (a3), published paid not prepaid (a4),
-- published free with a stale prepaid flag (a5), draft prepaid (a1), archived prepaid (a2).
-- Org E is pending (e2 published prepaid); Org B is suspended (Marathon B prepaid).
INSERT INTO marathon.organizations(id, name, slug, status)
VALUES ('10000000-0000-4000-8000-0000000000e1', 'Org E', 'org-e', 'pending');
INSERT INTO marathon.events(id, organization_id, name, slug, status, published_at, gallery_mode) VALUES
 ('13000000-0000-4000-8000-0000000000a1','10000000-0000-4000-8000-000000000001','Draft','draft','draft',NULL,'paid'),
 ('13000000-0000-4000-8000-0000000000a2','10000000-0000-4000-8000-000000000001','Old','old','archived',now(),'paid'),
 ('13000000-0000-4000-8000-0000000000a3','10000000-0000-4000-8000-000000000001','Prepaid','prepaid','published',now(),'paid'),
 ('13000000-0000-4000-8000-0000000000a4','10000000-0000-4000-8000-000000000001','Paid','paid','published',now(),'paid'),
 ('13000000-0000-4000-8000-0000000000a5','10000000-0000-4000-8000-000000000001','Free','free','published',now(),'free'),
 ('13000000-0000-4000-8000-0000000000e2','10000000-0000-4000-8000-0000000000e1','Pending','pending','published',now(),'paid');
INSERT INTO marathon.event_gallery_settings(organization_id, event_id, prepaid) VALUES
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-0000000000a1',true),
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-0000000000a2',true),
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-0000000000a3',true),
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-0000000000a4',false),
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-0000000000a5',true),
 ('10000000-0000-4000-8000-0000000000e1','13000000-0000-4000-8000-0000000000e2',true),
 ('10000000-0000-4000-8000-000000000002','13000000-0000-4000-8000-000000000002',true);
UPDATE marathon.events SET status = 'published', published_at = now()
 WHERE id = '13000000-0000-4000-8000-000000000002';
UPDATE marathon.organizations SET status = 'suspended'
 WHERE id = '10000000-0000-4000-8000-000000000002';

-- The public principal never has a tenant setting (the fixtures leave one).
SELECT set_config('marathon.organization_id', '', true);
SET LOCAL ROLE marathon_public_role;
DO $test$
DECLARE got uuid[]; padded uuid[];
BEGIN
  SELECT coalesce(array_agg(event_id ORDER BY event_id), '{}') INTO got
  FROM marathon.public_event_prepaid(ARRAY[
    '13000000-0000-4000-8000-0000000000a1','13000000-0000-4000-8000-0000000000a2',
    '13000000-0000-4000-8000-0000000000a3','13000000-0000-4000-8000-0000000000a4',
    '13000000-0000-4000-8000-0000000000a5','13000000-0000-4000-8000-0000000000e2',
    '13000000-0000-4000-8000-000000000002']::uuid[]);
  IF got <> ARRAY['13000000-0000-4000-8000-0000000000a3']::uuid[] THEN
    RAISE EXCEPTION 'unexpected prepaid events: %', got;
  END IF;
  IF EXISTS (SELECT 1 FROM marathon.public_event_prepaid(NULL))
    OR EXISTS (SELECT 1 FROM marathon.public_event_prepaid('{}')) THEN
    RAISE EXCEPTION 'empty input returned rows';
  END IF;
  -- Only the first 100 ids are considered.
  SELECT array_agg(gen_random_uuid()) INTO padded FROM generate_series(1, 100);
  IF EXISTS (SELECT 1 FROM marathon.public_event_prepaid(
      padded || '13000000-0000-4000-8000-0000000000a3'::uuid)) THEN
    RAISE EXCEPTION 'more than 100 ids considered';
  END IF;
  IF (SELECT count(*) FROM marathon.public_event_prepaid(
      '13000000-0000-4000-8000-0000000000a3'::uuid || padded)) <> 1 THEN
    RAISE EXCEPTION 'first id not considered';
  END IF;
  -- A two-dimensional array is refused, so the cap cannot be bypassed.
  IF EXISTS (SELECT 1 FROM marathon.public_event_prepaid(
      ARRAY[padded || '13000000-0000-4000-8000-0000000000a3'::uuid])) THEN
    RAISE EXCEPTION 'two-dimensional array read';
  END IF;
  -- A caller with a tenant setting is refused (inside the definer the tenant policy would
  -- also match for the resolver).
  PERFORM set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);
  BEGIN
    PERFORM 1 FROM marathon.public_event_prepaid(
      ARRAY['13000000-0000-4000-8000-0000000000a3']::uuid[]);
    RAISE EXCEPTION 'caller tenant setting accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
  PERFORM set_config('marathon.organization_id', '', true);
  IF (SELECT count(*) FROM marathon.public_event_prepaid(
      ARRAY['13000000-0000-4000-8000-0000000000a3']::uuid[])) <> 1 THEN
    RAISE EXCEPTION 'an empty tenant setting is refused';
  END IF;
END; $test$;
RESET ROLE;

-- The resolver's policy on its own (not through the function's filters): only prepaid rows
-- of published paid events of active organizations.
SET LOCAL ROLE marathon_public_directory_resolver;
DO $test$
DECLARE got uuid[];
BEGIN
  SELECT coalesce(array_agg(event_id ORDER BY event_id), '{}') INTO got
  FROM marathon.event_gallery_settings;
  IF got <> ARRAY['13000000-0000-4000-8000-0000000000a3']::uuid[] THEN
    RAISE EXCEPTION 'resolver policy reads more than prepaid published paid events: %', got;
  END IF;
END; $test$;
RESET ROLE;
ROLLBACK;
