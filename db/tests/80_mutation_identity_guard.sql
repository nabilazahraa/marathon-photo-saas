\set ON_ERROR_STOP on
BEGIN;
DO $test$
DECLARE f text; r text; owner_role record;
BEGIN
  IF (SELECT version_num FROM public.alembic_version) NOT IN ('0008', '0009', '0010','0011','0012','0013','0014','0015','0016','0017','0018') THEN
    RAISE EXCEPTION 'identity guard migration missing';
  END IF;
  SELECT * INTO owner_role FROM pg_roles WHERE rolname='marathon_mutation_guard';
  IF owner_role.rolcanlogin OR owner_role.rolsuper OR owner_role.rolbypassrls
    OR owner_role.rolcreaterole OR owner_role.rolcreatedb OR owner_role.rolreplication
    OR EXISTS (SELECT FROM pg_auth_members WHERE roleid=owner_role.oid OR member=owner_role.oid)
    OR has_schema_privilege(owner_role.oid,'marathon','CREATE')
  THEN RAISE EXCEPTION 'unsafe guard owner'; END IF;
  FOREACH f IN ARRAY ARRAY['issue_mutation_identity_ticket(text,uuid,integer,xid8,name)',
                           'lock_mutation_identity(uuid)'] LOOP
    IF NOT EXISTS (SELECT FROM pg_proc WHERE oid=('marathon.'||f)::regprocedure
      AND prosecdef AND proowner=owner_role.oid
      AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp'])
      OR EXISTS (SELECT FROM pg_proc p, LATERAL aclexplode(p.proacl) a
        WHERE p.oid=('marathon.'||f)::regprocedure AND a.grantee=0)
    THEN RAISE EXCEPTION 'guard function hardening failed'; END IF;
    FOREACH r IN ARRAY ARRAY['marathon_app_role','marathon_identity_role',
                             'marathon_worker_role','marathon_public_role'] LOOP
      IF has_function_privilege(r,'marathon.'||f,'EXECUTE') IS DISTINCT FROM
        (r=CASE WHEN f LIKE 'issue_%' THEN 'marathon_identity_role' ELSE 'marathon_app_role' END)
      THEN RAISE EXCEPTION 'guard function ACL failed'; END IF;
      IF has_table_privilege(r,'marathon.mutation_identity_tickets','SELECT,INSERT,UPDATE,DELETE')
      THEN RAISE EXCEPTION 'ticket table exposed'; END IF;
    END LOOP;
  END LOOP;
  IF has_table_privilege('marathon_app_role','marathon.app_users','SELECT,UPDATE')
    OR has_column_privilege(owner_role.oid,'marathon.app_users','email_normalized','SELECT')
    OR has_table_privilege(owner_role.oid,'marathon.organization_memberships','SELECT')
    OR NOT EXISTS (SELECT FROM pg_class WHERE oid='marathon.mutation_identity_tickets'::regclass
      AND relrowsecurity AND relforcerowsecurity)
  THEN RAISE EXCEPTION 'guard privilege separation failed'; END IF;
END;
$test$;
ROLLBACK;
