-- 0024 platform collection and payouts: grant, RLS and function-ownership assertions.
-- Feature probes only (shared contract Amendment 2); read-only.
BEGIN;
DO $test$
DECLARE r text; f text;
BEGIN
  IF to_regclass('marathon.organizer_payouts') IS NULL THEN
    RAISE EXCEPTION 'organizer payouts require migration 0024';
  END IF;
  IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
      WHERE oid = 'marathon.organizer_payouts'::regclass)
    OR NOT has_table_privilege('marathon_app_role', 'marathon.organizer_payouts', 'SELECT')
    OR has_table_privilege('marathon_app_role', 'marathon.organizer_payouts', 'INSERT,DELETE,TRUNCATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.organizer_payouts', 'UPDATE')
  THEN RAISE EXCEPTION 'organizer payout authority wrong for the API role'; END IF;
  FOREACH r IN ARRAY ARRAY['marathon_worker_role','marathon_public_role',
      'marathon_identity_role','marathon_platform_auditor'] LOOP
    IF has_any_column_privilege(r, 'marathon.organizer_payouts', 'SELECT,INSERT,UPDATE')
      OR has_table_privilege(r, 'marathon.organizer_payouts', 'DELETE,TRUNCATE')
    THEN RAISE EXCEPTION '% granted on organizer payouts', r; END IF;
  END LOOP;
  IF has_any_column_privilege('marathon_platform_admin_resolver', 'marathon.organizer_payouts',
      'UPDATE')
    OR has_table_privilege('marathon_platform_admin_resolver', 'marathon.organizer_payouts',
      'DELETE,TRUNCATE')
  THEN RAISE EXCEPTION 'payouts must stay append-only'; END IF;
  FOREACH f IN ARRAY ARRAY['admin_get_organizer_balance(uuid,uuid)',
      'admin_list_organizer_payouts(uuid,uuid)',
      'admin_record_organizer_payout(uuid,uuid,text,bigint,date,text)'] LOOP
    IF NOT EXISTS (SELECT FROM pg_proc WHERE oid = ('marathon.' || f)::regprocedure
        AND prosecdef AND proowner = 'marathon_platform_admin_resolver'::regrole)
      OR NOT has_function_privilege('marathon_identity_role', 'marathon.' || f, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', 'marathon.' || f, 'EXECUTE')
      OR has_function_privilege('marathon_public_role', 'marathon.' || f, 'EXECUTE')
    THEN RAISE EXCEPTION 'payout function % ownership or execute grant wrong', f; END IF;
  END LOOP;
  IF has_schema_privilege('marathon_platform_admin_resolver', 'marathon', 'CREATE') THEN
    RAISE EXCEPTION 'resolver kept CREATE on the schema';
  END IF;
  IF (SELECT prosecdef FROM pg_proc WHERE oid = 'marathon.organizer_balance(uuid)'::regprocedure)
  THEN RAISE EXCEPTION 'organizer_balance must run as the caller'; END IF;
END;
$test$;

-- Missing tenant context denies reads; the API role cannot write payouts.
SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
  IF EXISTS (SELECT FROM marathon.organizer_payouts)
  THEN RAISE EXCEPTION 'payouts visible without tenant context'; END IF;
  IF EXISTS (SELECT FROM marathon.organizer_balance(gen_random_uuid()))
  THEN RAISE EXCEPTION 'balance visible without tenant context'; END IF;
  BEGIN
    INSERT INTO marathon.organizer_payouts(organization_id, currency, amount_minor, paid_on,
      transfer_reference, recorded_by_user_id)
      VALUES (gen_random_uuid(), 'PKR', 1, current_date, 'x', gen_random_uuid());
    RAISE EXCEPTION 'payout insert accepted from the API role';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
END;
$test$;
RESET ROLE;
ROLLBACK;
