\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql

-- Hardening and grants.
DO $test$
DECLARE f text;
BEGIN
 FOREACH f IN ARRAY ARRAY[
   'marathon.public_list_events(text,timestamptz,timestamptz,timestamptz,uuid,integer)',
   'marathon.public_get_event(uuid)'
 ] LOOP
   IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
     WHERE p.oid = f::regprocedure AND p.prosecdef
       AND p.proconfig @> ARRAY['search_path=marathon, pg_temp']
       AND r.rolname = 'marathon_public_directory_resolver') THEN
     RAISE EXCEPTION 'hardening failed for %', f;
   END IF;
   IF NOT has_function_privilege('marathon_public_role', f, 'EXECUTE')
   OR has_function_privilege('marathon_app_role', f, 'EXECUTE')
   OR has_function_privilege('marathon_identity_role', f, 'EXECUTE')
   OR has_function_privilege('marathon_worker_role', f, 'EXECUTE')
   OR EXISTS (SELECT 1 FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
              WHERE p.oid = f::regprocedure AND a.grantee = 0)
   THEN RAISE EXCEPTION 'unexpected execute grants on %', f; END IF;
   IF pg_get_function_result(f::regprocedure) ~ '(object_key|organization_id|status)'
   THEN RAISE EXCEPTION 'private column in result of %', f; END IF;
 END LOOP;
 -- Defense in depth: the resolver's RLS policies must stay as narrow as the functions'
 -- own filters, so weakening either layer is detected.
 IF (SELECT count(*) FROM pg_policies WHERE schemaname = 'marathon'
       AND 'marathon_public_directory_resolver' = ANY(roles)) <> 4
 -- 0040: every review row, on purpose. A filtered row would read as "no review", which is a
 -- listed event (400 checks the functions and the granted columns).
 OR NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
       AND tablename = 'event_reviews' AND policyname = 'public_directory_reviews'
       AND cmd = 'SELECT' AND roles = ARRAY['marathon_public_directory_resolver']::name[]
       AND qual = 'true')
 -- 0029: prepaid flags of published events of active organizations (280 checks it fully).
 OR NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
       AND tablename = 'event_gallery_settings' AND policyname = 'public_directory_gallery_settings'
       AND cmd = 'SELECT' AND roles = ARRAY['marathon_public_directory_resolver']::name[])
 OR NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
       AND tablename = 'events' AND policyname = 'public_directory_events'
       AND cmd = 'SELECT' AND roles = ARRAY['marathon_public_directory_resolver']::name[]
       AND qual = '(status = ''published''::text)')
 OR NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
       AND tablename = 'organizations' AND policyname = 'public_directory_organizations'
       AND cmd = 'SELECT' AND roles = ARRAY['marathon_public_directory_resolver']::name[]
       AND qual = '(status = ''active''::text)')
 THEN RAISE EXCEPTION 'directory resolver policies widened'; END IF;
 IF has_table_privilege('marathon_public_role','marathon.organizations','SELECT')
 OR has_any_column_privilege('marathon_public_role','marathon.organizations','SELECT')
 THEN RAISE EXCEPTION 'public role can read organizations directly'; END IF;
 IF has_schema_privilege('marathon_public_directory_resolver','marathon','CREATE')
 -- 0035 lets the resolver read the logo and cover keys for its branding functions (350
 -- checks them fully); no other private event column.
 OR has_column_privilege('marathon_public_directory_resolver','marathon.events','created_at','SELECT')
 OR has_table_privilege('marathon_public_directory_resolver','marathon.registrations','SELECT')
 OR has_table_privilege('marathon_public_directory_resolver','marathon.photos','SELECT')
 THEN RAISE EXCEPTION 'directory resolver has excess rights'; END IF;
END;
$test$;

-- Extra events: draft and archived in Org A; dated published events for paging;
-- a published event in a pending organization; Org B is suspended.
INSERT INTO marathon.organizations(id, name, slug, status)
VALUES ('10000000-0000-4000-8000-0000000000e1', 'Org E', 'org-e', 'pending');
INSERT INTO marathon.events(id, organization_id, name, slug, status, published_at, starts_at) VALUES
 ('13000000-0000-4000-8000-0000000000a1','10000000-0000-4000-8000-000000000001',
  'Draft Run','draft-run','draft',NULL,NULL),
 ('13000000-0000-4000-8000-0000000000a2','10000000-0000-4000-8000-000000000001',
  'Old Run','old-run','archived',now(),'2025-01-01'),
 ('13000000-0000-4000-8000-0000000000a3','10000000-0000-4000-8000-000000000001',
  'City 10K','city-10k','published',now(),'2026-12-01'),
 ('13000000-0000-4000-8000-0000000000a4','10000000-0000-4000-8000-000000000001',
  'Hill 50% Race','hill-race','published',now(),'2026-11-01'),
 ('13000000-0000-4000-8000-0000000000e2','10000000-0000-4000-8000-0000000000e1',
  'Pending Org Run','pending-run','published',now(),'2026-12-15');
UPDATE marathon.organizations SET status = 'suspended'
 WHERE id = '10000000-0000-4000-8000-000000000002';

SET LOCAL ROLE marathon_public_role;
DO $test$
DECLARE ids uuid[]; first_row record;
BEGIN
 SELECT array_agg(id ORDER BY ord) INTO ids
 FROM (SELECT id, row_number() OVER () AS ord FROM marathon.public_list_events()) s;
 -- Expected order: dated events newest first, then undated Marathon A.
 IF ids <> ARRAY['13000000-0000-4000-8000-0000000000a3','13000000-0000-4000-8000-0000000000a4',
                 '13000000-0000-4000-8000-000000000001']::uuid[]
 THEN RAISE EXCEPTION 'unexpected public listing: %', ids; END IF;

 SELECT * INTO first_row FROM marathon.public_list_events(p_limit => 1);
 IF first_row.organization_name <> 'Org A' OR first_row.organization_slug <> 'org-a'
 THEN RAISE EXCEPTION 'organizer name not resolved'; END IF;
 IF (SELECT id FROM marathon.public_list_events(p_after_starts_at => first_row.starts_at,
       p_after_id => first_row.id, p_limit => 1)) <> '13000000-0000-4000-8000-0000000000a4'
 THEN RAISE EXCEPTION 'keyset page 2 wrong'; END IF;
 IF (SELECT id FROM marathon.public_list_events(p_after_starts_at => '2026-11-01',
       p_after_id => '13000000-0000-4000-8000-0000000000a4', p_limit => 5))
    <> '13000000-0000-4000-8000-000000000001'
 THEN RAISE EXCEPTION 'keyset did not reach undated events'; END IF;

 IF (SELECT count(*) FROM marathon.public_list_events(p_query => '_')) <> 0
 THEN RAISE EXCEPTION 'wildcard treated as pattern'; END IF;
 IF (SELECT count(*) FROM marathon.public_list_events(p_query => '50%')) <> 1
 THEN RAISE EXCEPTION 'literal substring search failed'; END IF;
 IF (SELECT count(*) FROM marathon.public_list_events(
       p_starts_from => '2026-11-15', p_starts_before => '2027-01-01')) <> 1
 THEN RAISE EXCEPTION 'date filter failed'; END IF;
 IF (SELECT count(*) FROM marathon.public_list_events(p_limit => 1000)) <> 3
 THEN RAISE EXCEPTION 'limit clamp failed'; END IF;

 IF EXISTS (SELECT 1 FROM marathon.public_get_event('13000000-0000-4000-8000-0000000000a1'))
 OR EXISTS (SELECT 1 FROM marathon.public_get_event('13000000-0000-4000-8000-0000000000a2'))
 OR EXISTS (SELECT 1 FROM marathon.public_get_event('13000000-0000-4000-8000-0000000000e2'))
 OR EXISTS (SELECT 1 FROM marathon.public_get_event('13000000-0000-4000-8000-000000000002'))
 THEN RAISE EXCEPTION 'non-public event resolved'; END IF;
 IF (SELECT organization_name FROM marathon.public_get_event(
       '13000000-0000-4000-8000-0000000000a3')) <> 'Org A'
 THEN RAISE EXCEPTION 'published event not resolved'; END IF;
END;
$test$;
RESET ROLE;
ROLLBACK;
