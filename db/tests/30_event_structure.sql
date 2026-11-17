\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql

-- Hardening: forced RLS, no DELETE, branding keys hidden from the public role.
DO $test$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['event_races','event_checkpoints'] LOOP
   IF NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'marathon' AND c.relname = t AND c.relrowsecurity AND c.relforcerowsecurity)
   THEN RAISE EXCEPTION 'RLS not forced on %', t; END IF;
   IF has_table_privilege('marathon_app_role', 'marathon.' || t, 'DELETE')
   OR has_table_privilege('marathon_public_role', 'marathon.' || t, 'SELECT')
   OR has_table_privilege('marathon_identity_role', 'marathon.' || t, 'SELECT')
   OR NOT has_table_privilege('marathon_app_role', 'marathon.' || t, 'INSERT')
   THEN RAISE EXCEPTION 'unexpected grants on %', t; END IF;
 END LOOP;
 IF has_column_privilege('marathon_public_role','marathon.events','logo_object_key','SELECT')
 OR has_column_privilege('marathon_public_role','marathon.events','cover_object_key','SELECT')
 THEN RAISE EXCEPTION 'branding object keys exposed to public role'; END IF;
END;
$test$;

SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);

-- Organizer in Org A builds race structure and branding.
DO $test$
DECLARE org uuid := '10000000-0000-4000-8000-000000000001';
        ev uuid := '13000000-0000-4000-8000-000000000001';
        race uuid;
BEGIN
 INSERT INTO marathon.event_races(organization_id, event_id, code, name, distance_m)
 VALUES (org, ev, 'full-42k', 'Full marathon', 42195) RETURNING id INTO race;
 INSERT INTO marathon.event_checkpoints(organization_id, event_id, race_id, name, distance_m)
 VALUES (org, ev, race, 'Halfway', 21097);
 UPDATE marathon.events SET brand_primary_color = '#1A2B3C',
   logo_object_key = 'branding/logo.png' WHERE id = ev;
 BEGIN
   INSERT INTO marathon.event_races(organization_id, event_id, code, name)
   VALUES (org, ev, 'full-42k', 'Duplicate');
   RAISE EXCEPTION 'duplicate race code accepted';
 EXCEPTION WHEN unique_violation THEN NULL; END;
 BEGIN
   INSERT INTO marathon.event_races(organization_id, event_id, code, name)
   VALUES (org, ev, 'Bad Code', 'Bad');
   RAISE EXCEPTION 'invalid race code accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
   UPDATE marathon.events SET brand_primary_color = 'red' WHERE id = ev;
   RAISE EXCEPTION 'invalid colour accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
END;
$test$;

-- Cross-tenant and cross-event writes are refused.
DO $test$
DECLARE org_a uuid := '10000000-0000-4000-8000-000000000001';
        org_b uuid := '10000000-0000-4000-8000-000000000002';
        ev_a uuid := '13000000-0000-4000-8000-000000000001';
        ev_b uuid := '13000000-0000-4000-8000-000000000002';
BEGIN
 BEGIN
   INSERT INTO marathon.event_races(organization_id, event_id, code, name)
   VALUES (org_b, ev_b, 'b-10k', 'Other tenant');
   RAISE EXCEPTION 'cross-tenant race written';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
   INSERT INTO marathon.event_races(organization_id, event_id, code, name)
   VALUES (org_a, ev_b, 'mixed', 'Mixed tenant');
   RAISE EXCEPTION 'race attached to another tenant event';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
END;
$test$;

-- Org B context cannot see Org A structure; missing context sees nothing and writes nothing.
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000002', true);
DO $test$
BEGIN
 IF EXISTS (SELECT 1 FROM marathon.event_races) OR EXISTS (SELECT 1 FROM marathon.event_checkpoints)
 THEN RAISE EXCEPTION 'cross-tenant race structure visible'; END IF;
 BEGIN
   INSERT INTO marathon.event_checkpoints(organization_id, event_id, race_id, name)
   SELECT '10000000-0000-4000-8000-000000000002', '13000000-0000-4000-8000-000000000002',
          gen_random_uuid(), 'Orphan';
   RAISE EXCEPTION 'checkpoint without race accepted';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
END;
$test$;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
 IF EXISTS (SELECT 1 FROM marathon.event_races) THEN
   RAISE EXCEPTION 'races visible without tenant context'; END IF;
 BEGIN
   INSERT INTO marathon.event_races(organization_id, event_id, code, name)
   VALUES ('10000000-0000-4000-8000-000000000001', '13000000-0000-4000-8000-000000000001',
           'no-context', 'No context');
   RAISE EXCEPTION 'race written without tenant context';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END;
$test$;
RESET ROLE;
ROLLBACK;
