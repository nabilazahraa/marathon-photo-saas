\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
DO $test$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
   JOIN pg_roles r ON r.oid=p.proowner WHERE n.nspname='marathon'
   AND p.proname='list_user_memberships' AND p.prosecdef
   AND p.proconfig @> ARRAY['search_path=marathon, pg_temp']
   AND r.rolname='marathon_membership_resolver') THEN
   RAISE EXCEPTION 'resolver ownership/search path/security failed';
 END IF;
 IF has_function_privilege('marathon_app_role','marathon.list_user_memberships(uuid)','EXECUTE')
 OR has_function_privilege('marathon_public_role','marathon.list_user_memberships(uuid)','EXECUTE')
 OR NOT has_function_privilege('marathon_identity_role','marathon.list_user_memberships(uuid)','EXECUTE')
 THEN RAISE EXCEPTION 'resolver grants failed'; END IF;
 IF has_schema_privilege('marathon_membership_resolver','marathon','CREATE')
 OR has_table_privilege('marathon_membership_resolver','marathon.registrations','SELECT')
 THEN RAISE EXCEPTION 'resolver has excess rights'; END IF;
END;
$test$;
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 IF (SELECT count(*) FROM marathon.list_user_memberships('11000000-0000-4000-8000-000000000001')) <> 1
 THEN RAISE EXCEPTION 'active membership not resolved'; END IF;
 IF (SELECT count(*) FROM marathon.list_user_memberships('11000000-0000-4000-8000-000000000099')) <> 0
 THEN RAISE EXCEPTION 'unknown user resolved'; END IF;
END;
$test$;
RESET ROLE;
UPDATE marathon.organization_memberships SET status='revoked'
 WHERE id='12000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 IF EXISTS (SELECT FROM marathon.list_user_memberships('11000000-0000-4000-8000-000000000001'))
 THEN RAISE EXCEPTION 'revoked membership resolved'; END IF;
END;
$test$;
RESET ROLE;
UPDATE marathon.organization_memberships SET status='active'
 WHERE id='12000000-0000-4000-8000-000000000001';
UPDATE marathon.organizations SET status='suspended'
 WHERE id='10000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 IF EXISTS (SELECT FROM marathon.list_user_memberships('11000000-0000-4000-8000-000000000001'))
 THEN RAISE EXCEPTION 'suspended organization resolved'; END IF;
END;
$test$;
ROLLBACK;
