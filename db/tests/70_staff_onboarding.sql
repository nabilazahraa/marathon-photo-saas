\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
DO $test$
DECLARE name text;
BEGIN
  IF (SELECT version_num FROM public.alembic_version) NOT IN ('0007','0008','0009','0010','0011','0012','0013','0014','0015','0016','0017','0018') THEN
    RAISE EXCEPTION 'onboarding migration is missing';
  END IF;
  FOREACH name IN ARRAY ARRAY['list_user_invitations(uuid)', 'resolve_own_invitation(uuid,uuid)'] LOOP
    IF has_function_privilege('marathon_app_role', 'marathon.' || name, 'EXECUTE')
       OR has_function_privilege('marathon_public_role', 'marathon.' || name, 'EXECUTE')
       OR has_function_privilege('marathon_worker_role', 'marathon.' || name, 'EXECUTE')
       OR NOT has_function_privilege('marathon_identity_role', 'marathon.' || name, 'EXECUTE')
    THEN RAISE EXCEPTION 'onboarding function grants failed'; END IF;
    IF NOT EXISTS (SELECT FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner
      WHERE p.oid=('marathon.' || name)::regprocedure AND p.prosecdef
      AND p.proconfig @> ARRAY['search_path=marathon, pg_temp']
      AND r.rolname='marathon_membership_resolver')
    THEN RAISE EXCEPTION 'onboarding function hardening failed'; END IF;
  END LOOP;
  IF has_table_privilege('marathon_identity_role','marathon.organization_memberships','SELECT')
    OR has_table_privilege('marathon_membership_resolver','marathon.organization_memberships','UPDATE')
    OR has_schema_privilege('marathon_membership_resolver','marathon','CREATE')
  THEN RAISE EXCEPTION 'excess resolver privileges'; END IF;
END;
$test$;
UPDATE marathon.organization_memberships SET status='invited'
 WHERE id='12000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 IF (SELECT count(*) FROM marathon.list_user_invitations('11000000-0000-4000-8000-000000000001')) <> 1
 OR EXISTS (SELECT FROM marathon.list_user_memberships('11000000-0000-4000-8000-000000000001'))
 OR EXISTS (SELECT FROM marathon.list_user_invitations('11000000-0000-4000-8000-000000000002'))
 OR EXISTS (SELECT FROM marathon.resolve_own_invitation('11000000-0000-4000-8000-000000000002',
   '12000000-0000-4000-8000-000000000001'))
 THEN RAISE EXCEPTION 'self-invitation scoping failed'; END IF;
END;
$test$;
RESET ROLE;
DO $test$
DECLARE old_revision bigint; current_revision bigint;
BEGIN
 SELECT invitation_revision INTO old_revision FROM marathon.organization_memberships
   WHERE id='12000000-0000-4000-8000-000000000001';
 UPDATE marathon.organization_memberships SET invitation_revision=999999
   WHERE id='12000000-0000-4000-8000-000000000001';
 SELECT invitation_revision INTO current_revision FROM marathon.organization_memberships
   WHERE id='12000000-0000-4000-8000-000000000001';
 IF current_revision <> old_revision THEN RAISE EXCEPTION 'revision override allowed'; END IF;
 UPDATE marathon.organization_memberships SET status='active'
   WHERE id='12000000-0000-4000-8000-000000000001';
 SELECT invitation_revision INTO current_revision FROM marathon.organization_memberships
   WHERE id='12000000-0000-4000-8000-000000000001';
 IF current_revision <> old_revision THEN RAISE EXCEPTION 'acceptance changed revision'; END IF;
 UPDATE marathon.organization_memberships SET status='revoked'
   WHERE id='12000000-0000-4000-8000-000000000001';
 UPDATE marathon.organization_memberships SET status='invited', role='viewer'
   WHERE id='12000000-0000-4000-8000-000000000001';
 SELECT invitation_revision INTO current_revision FROM marathon.organization_memberships
   WHERE id='12000000-0000-4000-8000-000000000001';
 IF current_revision <> old_revision + 2 THEN RAISE EXCEPTION 'reissue did not invalidate consent'; END IF;
 UPDATE marathon.organization_memberships SET status='revoked', role='billing', invitation_revision=1
   WHERE id='12000000-0000-4000-8000-000000000001';
 IF (SELECT invitation_revision FROM marathon.organization_memberships
   WHERE id='12000000-0000-4000-8000-000000000001') <> current_revision + 1
 THEN RAISE EXCEPTION 'combined lifecycle edit did not advance exactly once'; END IF;
 BEGIN
   UPDATE marathon.organization_memberships SET user_id='11000000-0000-4000-8000-000000000002'
     WHERE id='12000000-0000-4000-8000-000000000001';
   RAISE EXCEPTION 'membership subject binding changed';
 EXCEPTION WHEN invalid_parameter_value THEN NULL;
 END;
 BEGIN
   UPDATE marathon.organization_memberships SET organization_id='10000000-0000-4000-8000-000000000002'
     WHERE id='12000000-0000-4000-8000-000000000001';
   RAISE EXCEPTION 'membership organization binding changed';
 EXCEPTION WHEN invalid_parameter_value THEN NULL;
 END;
END;
$test$;
SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
 IF EXISTS (SELECT FROM marathon.organization_memberships)
 THEN RAISE EXCEPTION 'missing tenant context exposed invitations'; END IF;
END;
$test$;
RESET ROLE;
UPDATE marathon.app_users SET status='disabled' WHERE id='11000000-0000-4000-8000-000000000001';
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
 IF EXISTS (SELECT FROM marathon.list_user_invitations('11000000-0000-4000-8000-000000000001'))
 THEN RAISE EXCEPTION 'disabled user invitations exposed'; END IF;
END;
$test$;
ROLLBACK;
