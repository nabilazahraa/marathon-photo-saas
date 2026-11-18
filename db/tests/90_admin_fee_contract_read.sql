\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
INSERT INTO marathon.platform_admins(user_id) VALUES ('11000000-0000-4000-8000-000000000001');
INSERT INTO marathon.event_fee_contracts
  (organization_id,event_id,participant_tier_limit,registered_participant_count,
   fixed_fee_minor,included_unique_photo_count,per_extra_photo_minor,currency)
VALUES ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
        1000,500,9223372036854775807,10,9007199254740993,'PKR');

DO $test$
DECLARE f regprocedure := 'marathon.admin_get_fee_contract(uuid,uuid,uuid)'::regprocedure;
        r text;
BEGIN
  IF NOT EXISTS (SELECT FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner
    WHERE p.oid=f AND p.prosecdef AND p.provolatile='s'
      AND p.proconfig=ARRAY['search_path=marathon, pg_temp']
      AND r.rolname='marathon_platform_admin_resolver'
      AND NOT (r.rolcanlogin OR r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
               OR r.rolcreatedb OR r.rolreplication))
    OR EXISTS (SELECT FROM pg_proc p, LATERAL aclexplode(p.proacl) a
               WHERE p.oid=f AND a.grantee=0)
    OR has_schema_privilege('marathon_platform_admin_resolver','marathon','CREATE')
  THEN RAISE EXCEPTION 'contract read hardening failed'; END IF;
  FOREACH r IN ARRAY ARRAY['marathon_identity_role','marathon_app_role',
                           'marathon_public_role','marathon_worker_role'] LOOP
    IF has_function_privilege(r,f,'EXECUTE') IS DISTINCT FROM (r='marathon_identity_role')
    THEN RAISE EXCEPTION 'excess or missing contract function privilege'; END IF;
  END LOOP;
  IF has_table_privilege('marathon_identity_role','marathon.event_fee_contracts',
                         'SELECT,INSERT,UPDATE,DELETE')
  THEN RAISE EXCEPTION 'identity has direct contract access'; END IF;
END;
$test$;

SET LOCAL ROLE marathon_identity_role;
DO $test$
DECLARE a uuid := '11000000-0000-4000-8000-000000000001';
        b uuid := '11000000-0000-4000-8000-000000000002';
        org uuid := '10000000-0000-4000-8000-000000000001';
        event uuid := '13000000-0000-4000-8000-000000000001';
        c record;
BEGIN
  -- No tenant context needed for the narrow privileged resolver.
  PERFORM set_config('marathon.organization_id','',true);
  SELECT * INTO STRICT c FROM marathon.admin_get_fee_contract(a,org,event);
  IF c.fixed_fee_minor <> '9223372036854775807'
     OR c.per_extra_photo_minor <> '9007199254740993' OR c.status <> 'draft'
  THEN RAISE EXCEPTION 'contract read incorrect'; END IF;
  -- An unrelated context cannot broaden or redirect the exact-pair lookup.
  PERFORM set_config('marathon.organization_id',
                     '10000000-0000-4000-8000-000000000002',true);
  IF (SELECT count(*) FROM marathon.admin_get_fee_contract(a,org,event)) <> 1
     OR EXISTS (SELECT FROM marathon.admin_get_fee_contract(a,
                '10000000-0000-4000-8000-000000000002',event))
  THEN RAISE EXCEPTION 'contract scope changed with tenant context'; END IF;
  BEGIN
    PERFORM * FROM marathon.admin_get_fee_contract(b,org,event);
    RAISE EXCEPTION 'non-admin read allowed';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  BEGIN
    PERFORM * FROM marathon.event_fee_contracts;
    RAISE EXCEPTION 'direct contract read allowed';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END;
$test$;
RESET ROLE;

-- Existing tenant RLS still fails closed without context, and isolates organizations.
SET LOCAL ROLE marathon_app_role;
DO $test$
BEGIN
  PERFORM set_config('marathon.organization_id','',true);
  IF EXISTS (SELECT FROM marathon.event_fee_contracts)
  THEN RAISE EXCEPTION 'missing-context contract read allowed'; END IF;
  PERFORM set_config('marathon.organization_id',
                     '10000000-0000-4000-8000-000000000002',true);
  IF EXISTS (SELECT FROM marathon.event_fee_contracts)
  THEN RAISE EXCEPTION 'cross-tenant contract read allowed'; END IF;
END;
$test$;
RESET ROLE;
ROLLBACK;
