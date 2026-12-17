-- P6-039: disposable database only. Catalog and RLS checks; all fixtures roll back.
BEGIN;
DO $test$
DECLARE f record;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM alembic_version WHERE version_num>='0036') THEN
    RAISE EXCEPTION '0036 required';
  END IF;
  IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='marathon_platform_admin_resolver'
    AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)) THEN
    RAISE EXCEPTION 'unsafe admin authority'; END IF;
  IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member='marathon_identity_role'::regrole
    AND roleid='marathon_platform_admin_resolver'::regrole) THEN
    RAISE EXCEPTION 'runtime inherits admin authority'; END IF;
  FOR f IN SELECT p.oid,p.prosecdef,p.proconfig,pg_get_userbyid(p.proowner) owner
    FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='marathon' AND p.proname IN ('admin_overview','admin_browse_events',
      'admin_event_detail','admin_organization_staff','admin_activity','admin_update_event_details')
  LOOP
    IF f.owner<>'marathon_platform_admin_resolver' OR NOT f.prosecdef
      OR NOT ('search_path=pg_catalog, marathon, pg_temp'=ANY(f.proconfig))
      OR EXISTS(SELECT 1 FROM aclexplode(coalesce((SELECT proacl FROM pg_proc WHERE oid=f.oid),
        acldefault('f',f.owner::regrole))) a WHERE a.grantee=0)
      OR NOT has_function_privilege('marathon_identity_role',f.oid,'EXECUTE')
      OR has_function_privilege('marathon_app_role',f.oid,'EXECUTE')
      OR has_function_privilege('marathon_public_role',f.oid,'EXECUTE')
      OR has_function_privilege('marathon_worker_role',f.oid,'EXECUTE')
    THEN RAISE EXCEPTION 'unsafe overview function'; END IF;
  END LOOP;
  IF has_column_privilege('marathon_identity_role','marathon.events','name','SELECT')
    OR has_column_privilege('marathon_identity_role','marathon.events','name','UPDATE') THEN
    RAISE EXCEPTION 'runtime direct event access'; END IF;
END; $test$;
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
  BEGIN
    PERFORM marathon.admin_overview('99000000-0000-4000-8000-000000000001');
    RAISE EXCEPTION 'unauthorized overview';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
  BEGIN
    PERFORM marathon.admin_update_event_details('99000000-0000-4000-8000-000000000001',
      '99000000-0000-4000-8000-000000000002','00000000000000000000000000000000',
      'Synthetic',NULL,'UTC',NULL);
    RAISE EXCEPTION 'unauthorized edit';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END; $test$;
RESET ROLE;
ROLLBACK;
