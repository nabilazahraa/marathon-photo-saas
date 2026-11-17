\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
-- User A is a platform admin; user B is not.
INSERT INTO marathon.platform_admins(user_id) VALUES ('11000000-0000-4000-8000-000000000001');

-- Ownership, hardening and grants.
DO $test$
DECLARE f text;
BEGIN
 FOREACH f IN ARRAY ARRAY[
   'marathon.assert_platform_admin(uuid)',
   'marathon.admin_list_organizations(uuid)',
   'marathon.admin_create_organization(uuid,uuid,text,text)',
   'marathon.admin_set_organization_status(uuid,uuid,text)',
   'marathon.admin_add_organization_owner(uuid,uuid,uuid)',
   'marathon.admin_upsert_fee_contract(uuid,uuid,uuid,integer,integer,bigint,integer,bigint,character)'
 ] LOOP
   IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
     WHERE p.oid = f::regprocedure AND p.prosecdef
       AND p.proconfig @> ARRAY['search_path=marathon, pg_temp']
       AND r.rolname = 'marathon_platform_admin_resolver') THEN
     RAISE EXCEPTION 'hardening failed for %', f;
   END IF;
   IF has_function_privilege('marathon_app_role', f, 'EXECUTE')
   OR has_function_privilege('marathon_public_role', f, 'EXECUTE')
   OR has_function_privilege('marathon_worker_role', f, 'EXECUTE')
   OR EXISTS (SELECT 1 FROM pg_proc p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
              WHERE p.oid = f::regprocedure AND a.grantee = 0) THEN
     RAISE EXCEPTION 'excess execute grant on %', f;
   END IF;
   IF f <> 'marathon.assert_platform_admin(uuid)'
      AND NOT has_function_privilege('marathon_identity_role', f, 'EXECUTE') THEN
     RAISE EXCEPTION 'identity role cannot execute %', f;
   END IF;
 END LOOP;
 IF has_function_privilege('marathon_identity_role','marathon.assert_platform_admin(uuid)','EXECUTE')
 THEN RAISE EXCEPTION 'internal guard is callable'; END IF;
 IF has_schema_privilege('marathon_platform_admin_resolver','marathon','CREATE')
 OR has_table_privilege('marathon_platform_admin_resolver','marathon.registrations','SELECT')
 OR has_table_privilege('marathon_platform_admin_resolver','marathon.photos','SELECT')
 OR has_table_privilege('marathon_platform_admin_resolver','marathon.orders','SELECT')
 OR has_table_privilege('marathon_platform_admin_resolver','marathon.platform_audit_events','SELECT')
 THEN RAISE EXCEPTION 'resolver has excess rights'; END IF;
 IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_platform_admin_resolver'
   AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb))
 THEN RAISE EXCEPTION 'unsafe resolver role'; END IF;
 IF has_table_privilege('marathon_app_role','marathon.platform_admins','SELECT')
 OR has_table_privilege('marathon_identity_role','marathon.platform_admins','SELECT')
 OR has_table_privilege('marathon_public_role','marathon.platform_admins','SELECT')
 THEN RAISE EXCEPTION 'platform_admins directly readable'; END IF;
 IF (SELECT column_default FROM information_schema.columns
     WHERE table_schema = 'marathon' AND table_name = 'organizations'
       AND column_name = 'status') <> '''active''::text'
 THEN RAISE EXCEPTION 'organization status default changed'; END IF;
END;
$test$;

-- Non-admins are refused by every function.
SET LOCAL ROLE marathon_identity_role;
DO $test$
DECLARE b uuid := '11000000-0000-4000-8000-000000000002';
        org uuid := '10000000-0000-4000-8000-000000000001';
        refused int := 0;
BEGIN
 BEGIN PERFORM * FROM marathon.admin_list_organizations(b);
 EXCEPTION WHEN insufficient_privilege THEN refused := refused + 1; END;
 BEGIN PERFORM * FROM marathon.admin_create_organization(b, gen_random_uuid(), 'X', 'x-org');
 EXCEPTION WHEN insufficient_privilege THEN refused := refused + 1; END;
 BEGIN PERFORM marathon.admin_set_organization_status(b, org, 'suspended');
 EXCEPTION WHEN insufficient_privilege THEN refused := refused + 1; END;
 BEGIN PERFORM marathon.admin_add_organization_owner(b, org, b);
 EXCEPTION WHEN insufficient_privilege THEN refused := refused + 1; END;
 BEGIN PERFORM marathon.admin_upsert_fee_contract(b, org,
   '13000000-0000-4000-8000-000000000001', 1000, 500, 1, 10, 1, 'PKR');
 EXCEPTION WHEN insufficient_privilege THEN refused := refused + 1; END;
 IF refused <> 5 THEN RAISE EXCEPTION 'non-admin accepted (% of 5 refused)', refused; END IF;
END;
$test$;

-- Admin onboarding: create pending, invite owner, approve, suspend, close.
DO $test$
DECLARE a uuid := '11000000-0000-4000-8000-000000000001';
        b uuid := '11000000-0000-4000-8000-000000000002';
        org uuid := '10000000-0000-4000-8000-0000000000c1';
        st text;
BEGIN
 SELECT status INTO st FROM marathon.admin_create_organization(a, org, 'Org C', 'org-c');
 IF st <> 'pending' THEN RAISE EXCEPTION 'new organization not pending'; END IF;
 IF (SELECT count(*) FROM marathon.admin_list_organizations(a)) <> 3
 THEN RAISE EXCEPTION 'admin listing incomplete'; END IF;
 PERFORM marathon.admin_add_organization_owner(a, org, b);
 BEGIN
   PERFORM marathon.admin_set_organization_status(a, org, 'suspended');
   RAISE EXCEPTION 'pending organization suspended';
 EXCEPTION WHEN invalid_parameter_value THEN NULL; END;
 PERFORM marathon.admin_set_organization_status(a, org, 'active');
 PERFORM marathon.admin_set_organization_status(a, org, 'suspended');
 PERFORM marathon.admin_set_organization_status(a, org, 'active');
 PERFORM marathon.admin_set_organization_status(a, org, 'closed');
 BEGIN
   PERFORM marathon.admin_set_organization_status(a, org, 'active');
   RAISE EXCEPTION 'closed organization reopened';
 EXCEPTION WHEN invalid_parameter_value THEN NULL; END;
 BEGIN
   PERFORM marathon.admin_add_organization_owner(a, org, a);
   RAISE EXCEPTION 'owner added to closed organization';
 EXCEPTION WHEN no_data_found THEN NULL; END;
 BEGIN
   PERFORM marathon.admin_set_organization_status(a, gen_random_uuid(), 'active');
   RAISE EXCEPTION 'unknown organization changed';
 EXCEPTION WHEN no_data_found THEN NULL; END;
END;
$test$;
RESET ROLE;

-- The invited owner is not an active member, and the audit trail is complete.
DO $test$
BEGIN
 IF (SELECT status FROM marathon.organization_memberships
     WHERE organization_id = '10000000-0000-4000-8000-0000000000c1') <> 'invited'
 THEN RAISE EXCEPTION 'owner membership not invited'; END IF;
 IF (SELECT count(*) FROM marathon.platform_audit_events
     WHERE organization_id = '10000000-0000-4000-8000-0000000000c1'
       AND actor_user_id = '11000000-0000-4000-8000-000000000001') <> 6
 THEN RAISE EXCEPTION 'audit trail incomplete'; END IF;
 IF EXISTS (SELECT 1 FROM marathon.platform_audit_events
     WHERE organization_id = '10000000-0000-4000-8000-0000000000c1'
       AND safe_metadata - 'from' - 'to' <> '{}'::jsonb)
 THEN RAISE EXCEPTION 'unexpected audit metadata'; END IF;
END;
$test$;

-- A pending organization's members are never resolved for staff access.
INSERT INTO marathon.organizations(id, name, slug, status)
VALUES ('10000000-0000-4000-8000-0000000000d1', 'Org D', 'org-d', 'pending');
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-0000000000d1', true);
INSERT INTO marathon.organization_memberships(organization_id, user_id, role, status)
VALUES ('10000000-0000-4000-8000-0000000000d1', '11000000-0000-4000-8000-000000000002',
        'owner', 'active');
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 IF EXISTS (SELECT 1 FROM marathon.list_user_memberships('11000000-0000-4000-8000-000000000002')
            WHERE organization_id = '10000000-0000-4000-8000-0000000000d1')
 THEN RAISE EXCEPTION 'pending organization resolved'; END IF;
END;
$test$;

-- Fee contracts: editable as drafts, frozen once accepted.
DO $test$
DECLARE a uuid := '11000000-0000-4000-8000-000000000001';
        org uuid := '10000000-0000-4000-8000-000000000001';
        ev uuid := '13000000-0000-4000-8000-000000000001';
        c1 uuid; c2 uuid;
BEGIN
 c1 := marathon.admin_upsert_fee_contract(a, org, ev, 1000, 500, 100, 10, 1, 'PKR');
 c2 := marathon.admin_upsert_fee_contract(a, org, ev, 2000, 600, 200, 20, 2, 'PKR');
 IF c1 <> c2 THEN RAISE EXCEPTION 'draft upsert created a second contract'; END IF;
END;
$test$;
RESET ROLE;
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);
UPDATE marathon.event_fee_contracts SET status = 'accepted', accepted_at = now()
 WHERE event_id = '13000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 PERFORM marathon.admin_upsert_fee_contract('11000000-0000-4000-8000-000000000001',
   '10000000-0000-4000-8000-000000000001', '13000000-0000-4000-8000-000000000001',
   1, 1, 1, 1, 1, 'PKR');
 RAISE EXCEPTION 'accepted contract modified';
EXCEPTION WHEN invalid_parameter_value THEN NULL;
END;
$test$;
RESET ROLE;

-- Revoked admins and disabled admin accounts are refused.
UPDATE marathon.platform_admins SET status = 'revoked', revoked_at = now()
 WHERE user_id = '11000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 PERFORM * FROM marathon.admin_list_organizations('11000000-0000-4000-8000-000000000001');
 RAISE EXCEPTION 'revoked admin accepted';
EXCEPTION WHEN insufficient_privilege THEN NULL;
END;
$test$;
RESET ROLE;
UPDATE marathon.platform_admins SET status = 'active', revoked_at = NULL
 WHERE user_id = '11000000-0000-4000-8000-000000000001';
UPDATE marathon.app_users SET status = 'disabled'
 WHERE id = '11000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 PERFORM * FROM marathon.admin_list_organizations('11000000-0000-4000-8000-000000000001');
 RAISE EXCEPTION 'disabled admin accepted';
EXCEPTION WHEN insufficient_privilege THEN NULL;
END;
$test$;
RESET ROLE;
ROLLBACK;
