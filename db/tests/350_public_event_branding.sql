\set ON_ERROR_STOP on
-- 0035 public event branding: the public role learns a logo/cover version for published
-- events of active organizations, and the API gets one image's key for such an event only.
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql

DO $test$
DECLARE f regprocedure;
BEGIN
  FOREACH f IN ARRAY ARRAY[
      to_regprocedure('marathon.public_event_branding(uuid[])'),
      to_regprocedure('marathon.public_event_branding_object(uuid,text)')] LOOP
    IF f IS NULL THEN
      RAISE EXCEPTION 'public event branding requires migration 0035';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
        WHERE p.oid = f AND p.prosecdef AND p.provolatile = 's'
          AND p.proconfig @> ARRAY['search_path=pg_catalog, marathon, pg_temp']
          AND r.rolname = 'marathon_public_directory_resolver') THEN
      RAISE EXCEPTION '% must be a pinned definer owned by the resolver', f;
    END IF;
    IF NOT has_function_privilege('marathon_public_role', f, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', f, 'EXECUTE')
      OR has_function_privilege('marathon_identity_role', f, 'EXECUTE')
      OR has_function_privilege('marathon_worker_role', f, 'EXECUTE')
      OR has_function_privilege('public', f, 'EXECUTE') THEN
      RAISE EXCEPTION '% has the wrong callers', f;
    END IF;
  END LOOP;
  IF pg_get_function_result('marathon.public_event_branding(uuid[])'::regprocedure)
      <> 'TABLE(event_id uuid, logo_version text, cover_version text)' THEN
    RAISE EXCEPTION 'public_event_branding returns more than versions';
  END IF;
  -- The resolver gains read of the two key columns only; the public role never reads keys.
  IF NOT has_column_privilege('marathon_public_directory_resolver',
        'marathon.events', 'logo_object_key', 'SELECT')
    OR NOT has_column_privilege('marathon_public_directory_resolver',
        'marathon.events', 'cover_object_key', 'SELECT')
    OR has_column_privilege('marathon_public_directory_resolver',
        'marathon.events', 'created_at', 'SELECT')
    OR has_any_column_privilege('marathon_public_directory_resolver',
        'marathon.events', 'INSERT,UPDATE')
    OR has_column_privilege('marathon_public_role', 'marathon.events', 'logo_object_key',
        'SELECT')
    OR has_column_privilege('marathon_public_role', 'marathon.events', 'cover_object_key',
        'SELECT') THEN
    RAISE EXCEPTION 'event grants widened';
  END IF;
END; $test$;

-- Org A (active): published with logo and cover (b1), published with neither (b2),
-- draft with a logo (b3), archived with a logo (b4). Org E is pending (e3 published with a
-- logo).
INSERT INTO marathon.organizations(id, name, slug, status)
VALUES ('10000000-0000-4000-8000-0000000000e1', 'Org E', 'org-e', 'pending');
INSERT INTO marathon.events(id, organization_id, name, slug, status, published_at,
  logo_object_key, cover_object_key) VALUES
 ('13500000-0000-4000-8000-0000000000b1','10000000-0000-4000-8000-000000000001','Both','both',
  'published',now(),'branding/x/y/logo-1.png','branding/x/y/cover-1.jpg'),
 ('13500000-0000-4000-8000-0000000000b2','10000000-0000-4000-8000-000000000001','None','none',
  'published',now(),NULL,NULL),
 ('13500000-0000-4000-8000-0000000000b3','10000000-0000-4000-8000-000000000001','Draft','draft',
  'draft',NULL,'branding/x/y/logo-3.png',NULL),
 ('13500000-0000-4000-8000-0000000000b4','10000000-0000-4000-8000-000000000001','Old','old',
  'archived',now(),'branding/x/y/logo-4.png',NULL),
 ('13500000-0000-4000-8000-0000000000e3','10000000-0000-4000-8000-0000000000e1','Pend','pend',
  'published',now(),'branding/x/y/logo-5.png',NULL);

SELECT set_config('marathon.organization_id', '', true);
SET LOCAL ROLE marathon_public_role;
DO $test$
DECLARE got text; padded uuid[];
BEGIN
  SELECT string_agg(event_id || ':' || coalesce(logo_version, '-') || ':'
      || coalesce(cover_version, '-'), ',' ORDER BY event_id) INTO got
  FROM marathon.public_event_branding(ARRAY[
    '13500000-0000-4000-8000-0000000000b1','13500000-0000-4000-8000-0000000000b2',
    '13500000-0000-4000-8000-0000000000b3','13500000-0000-4000-8000-0000000000b4',
    '13500000-0000-4000-8000-0000000000e3']::uuid[]);
  IF got <> '13500000-0000-4000-8000-0000000000b1:' || left(md5('branding/x/y/logo-1.png'), 16)
      || ':' || left(md5('branding/x/y/cover-1.jpg'), 16)
      || ',13500000-0000-4000-8000-0000000000b2:-:-' THEN
    RAISE EXCEPTION 'unexpected branding versions: %', got;
  END IF;
  SELECT array_agg(gen_random_uuid()) INTO padded FROM generate_series(1, 100);
  IF EXISTS (SELECT 1 FROM marathon.public_event_branding(
      padded || '13500000-0000-4000-8000-0000000000b1'::uuid))
    OR EXISTS (SELECT 1 FROM marathon.public_event_branding(
      ARRAY[padded || '13500000-0000-4000-8000-0000000000b1'::uuid])) THEN
    RAISE EXCEPTION 'more than 100 ids or a two-dimensional array read';
  END IF;

  IF (SELECT object_key FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000b1', 'cover')) <> 'branding/x/y/cover-1.jpg' THEN
    RAISE EXCEPTION 'published cover not resolved';
  END IF;
  IF EXISTS (SELECT 1 FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000b2', 'logo'))
    OR EXISTS (SELECT 1 FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000b3', 'logo'))
    OR EXISTS (SELECT 1 FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000b4', 'logo'))
    OR EXISTS (SELECT 1 FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000e3', 'logo'))
    OR EXISTS (SELECT 1 FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000b1', 'banner'))
    OR EXISTS (SELECT 1 FROM marathon.public_event_branding_object(
        '13500000-0000-4000-8000-0000000000b1', NULL)) THEN
    RAISE EXCEPTION 'missing, unpublished, inactive or unknown kind resolved';
  END IF;

  PERFORM set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);
  BEGIN
    PERFORM 1 FROM marathon.public_event_branding_object(
      '13500000-0000-4000-8000-0000000000b1', 'logo');
    RAISE EXCEPTION 'caller tenant setting accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
  BEGIN
    PERFORM 1 FROM marathon.public_event_branding(
      ARRAY['13500000-0000-4000-8000-0000000000b1']::uuid[]);
    RAISE EXCEPTION 'caller tenant setting accepted';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
  PERFORM set_config('marathon.organization_id', '', true);
END; $test$;
RESET ROLE;
ROLLBACK;
