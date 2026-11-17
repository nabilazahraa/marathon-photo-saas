\echo 'Smoke: tables, RLS, roles, core constraints'
DO $test$
DECLARE tables_count INTEGER;
  forced_count INTEGER;
  fk_count INTEGER;
BEGIN
  SELECT COUNT(*) INTO tables_count FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'marathon' AND c.relkind = 'r';
  SELECT COUNT(*) INTO forced_count FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'marathon' AND c.relkind = 'r'
     AND c.relrowsecurity AND c.relforcerowsecurity;
  SELECT COUNT(*) INTO fk_count FROM pg_constraint c
    JOIN pg_namespace n ON n.oid = c.connamespace
   WHERE n.nspname = 'marathon' AND c.contype = 'f';
  IF tables_count <> 38 THEN RAISE EXCEPTION 'expected 38 tables, got %',tables_count; END IF;
  IF forced_count <> 37 THEN RAISE EXCEPTION 'expected 37 forced RLS tables, got %',forced_count; END IF;
  IF fk_count < 49 THEN RAISE EXCEPTION 'foreign key count regressed: %',fk_count; END IF;
  IF EXISTS (SELECT 1 FROM pg_constraint c
    JOIN pg_namespace n ON n.oid = c.connamespace
    WHERE n.nspname = 'marathon' AND c.contype = 'f' AND NOT c.convalidated) THEN
    RAISE EXCEPTION 'unvalidated foreign key exists';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname LIKE 'marathon_%_role'
     AND (rolsuper OR rolbypassrls OR rolcanlogin)) THEN
    RAISE EXCEPTION 'tenant DB role privilege escalation';
  END IF;
  IF has_table_privilege('marathon_app_role','marathon.app_users','SELECT')
     OR has_table_privilege('marathon_app_role','marathon.events','DELETE')
     OR has_table_privilege('marathon_app_role','marathon.platform_audit_events','SELECT')
     OR has_table_privilege('marathon_public_role','marathon.registrations','SELECT') THEN
    RAISE EXCEPTION 'service-role permission boundary violated';
  END IF;
  RAISE NOTICE 'PASS: % tables, % FORCE RLS, % FKs', tables_count,forced_count,fk_count;
END;
$test$;
