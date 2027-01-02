-- P6-069: disposable database only. Catalog, grants, RLS and the daily limit; all rolls back.
BEGIN;
DO $test$
DECLARE r text; t text; f record;
BEGIN
  IF to_regclass('marathon.photo_emails') IS NULL THEN RAISE EXCEPTION '0041 required'; END IF;
  FOREACH t IN ARRAY ARRAY['photo_emails','photo_email_stops','photo_email_settings'] LOOP
    IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
            WHERE oid = ('marathon.' || t)::regclass) THEN
      RAISE EXCEPTION '% needs forced RLS', t; END IF;
  END LOOP;
  -- No address, name or message text: a new column must be a deliberate, reviewed decision.
  IF (SELECT array_agg(attname::text ORDER BY attnum) FROM pg_attribute
      WHERE attrelid = 'marathon.photo_emails'::regclass AND attnum > 0 AND NOT attisdropped)
     <> ARRAY['organization_id','event_id','address_key','registration_id','status','attempts',
       'photo_count','requested_by','created_at','updated_at'] THEN
    RAISE EXCEPTION 'photo_emails holds something new'; END IF;
  FOREACH r IN ARRAY ARRAY['marathon_app_role','marathon_worker_role','marathon_public_role',
    'marathon_identity_role'] LOOP
    FOREACH t IN ARRAY ARRAY['photo_email_stops','photo_email_settings'] LOOP
      IF has_table_privilege(r, 'marathon.' || t, 'SELECT,INSERT,UPDATE,DELETE')
        OR has_any_column_privilege(r, 'marathon.' || t, 'SELECT,INSERT,UPDATE') THEN
        RAISE EXCEPTION '% reaches % directly', r, t; END IF;
    END LOOP;
    IF r <> 'marathon_app_role' AND (
      has_table_privilege(r, 'marathon.photo_emails', 'SELECT,INSERT,UPDATE,DELETE')
      OR has_any_column_privilege(r, 'marathon.photo_emails', 'SELECT,INSERT,UPDATE')) THEN
      RAISE EXCEPTION '% reaches photo_emails', r; END IF;
  END LOOP;
  IF has_table_privilege('marathon_app_role', 'marathon.photo_emails', 'DELETE')
    OR has_column_privilege('marathon_app_role', 'marathon.photo_emails', 'address_key', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.photo_emails', 'organization_id', 'UPDATE')
    OR has_table_privilege('marathon_platform_admin_resolver', 'marathon.photo_email_stops',
      'UPDATE,DELETE')
    OR has_table_privilege('marathon_platform_admin_resolver', 'marathon.photo_email_settings',
      'INSERT,DELETE') THEN
    RAISE EXCEPTION 'a role holds more than it needs'; END IF;
  FOR f IN SELECT p.oid, p.proname, p.prosecdef, p.proconfig, p.proacl, p.proowner FROM pg_proc p
    WHERE p.pronamespace = 'marathon'::regnamespace AND p.proname LIKE '%photo_email%' LOOP
    IF pg_get_userbyid(f.proowner) <> 'marathon_platform_admin_resolver' OR NOT f.prosecdef
      OR NOT ('search_path=pg_catalog, marathon, pg_temp' = ANY (f.proconfig))
      OR EXISTS (SELECT 1 FROM aclexplode(coalesce(f.proacl, acldefault('f', f.proowner))) a
                 WHERE a.grantee = 0)
      OR has_function_privilege('marathon_worker_role', f.oid, 'EXECUTE')
      OR has_function_privilege('marathon_public_role', f.oid, 'EXECUTE')
      OR has_function_privilege('marathon_app_role', f.oid, 'EXECUTE') = (f.proname LIKE 'admin%')
      OR has_function_privilege('marathon_identity_role', f.oid, 'EXECUTE')
        <> (f.proname LIKE 'admin%')
    THEN RAISE EXCEPTION 'unsafe photo email function %', f.proname; END IF;
  END LOOP;
  IF (SELECT count(*) FROM pg_proc WHERE pronamespace = 'marathon'::regnamespace
      AND proname LIKE '%photo_email%') <> 7 THEN
    RAISE EXCEPTION 'unexpected photo email functions'; END IF;
  IF (SELECT daily_limit FROM marathon.photo_email_settings) <> 0 THEN
    RAISE EXCEPTION 'these emails must start switched off'; END IF;
  IF (SELECT octet_length(link_key) FROM marathon.photo_email_settings) <> 32
    OR marathon.photo_email_link_key() <> (SELECT link_key FROM marathon.photo_email_settings) THEN
    RAISE EXCEPTION 'the link key is wrong'; END IF;
END; $test$;

INSERT INTO marathon.app_users (id, auth_subject, email_normalized) VALUES
  ('a6900000-0000-4000-8000-000000000001', 'sql-photo-admin', 'sql-photo-admin@example.invalid'),
  ('a6900000-0000-4000-8000-000000000002', 'sql-photo-other', 'sql-photo-other@example.invalid');
INSERT INTO marathon.platform_admins (user_id) VALUES ('a6900000-0000-4000-8000-000000000001');
INSERT INTO marathon.organizations (id, name, slug) VALUES
  ('a6910000-0000-4000-8000-000000000001', 'Photo A', 'sql-photo-a'),
  ('a6910000-0000-4000-8000-000000000002', 'Photo B', 'sql-photo-b');
INSERT INTO marathon.events (id, organization_id, name, slug) VALUES
  ('a6920000-0000-4000-8000-000000000001', 'a6910000-0000-4000-8000-000000000001', 'A', 'a'),
  ('a6920000-0000-4000-8000-000000000002', 'a6910000-0000-4000-8000-000000000002', 'B', 'b');
INSERT INTO marathon.registrations (id, organization_id, event_id, bib_number, email_normalized)
VALUES
  ('a6930000-0000-4000-8000-000000000001', 'a6910000-0000-4000-8000-000000000001',
   'a6920000-0000-4000-8000-000000000001', '1', 'a@example.invalid'),
  ('a6930000-0000-4000-8000-000000000002', 'a6910000-0000-4000-8000-000000000002',
   'a6920000-0000-4000-8000-000000000002', '1', 'b@example.invalid');

-- While the limit is 0 nothing is granted.
SET LOCAL ROLE marathon_app_role;
DO $test$
BEGIN
  IF marathon.take_photo_email()
    OR (SELECT (daily_limit, left_today) FROM marathon.photo_email_allowance()) <> (0, 0) THEN
    RAISE EXCEPTION 'granted while switched off'; END IF;
END; $test$;
RESET ROLE;

-- Only an active platform admin may read or change the limit.
SET LOCAL ROLE marathon_identity_role;
DO $test$
DECLARE bad integer;
BEGIN
  BEGIN
    PERFORM marathon.admin_set_photo_email_limit('a6900000-0000-4000-8000-000000000002', 10);
    RAISE EXCEPTION 'a stranger changed the limit';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  BEGIN
    PERFORM marathon.admin_photo_email_settings('a6900000-0000-4000-8000-000000000002');
    RAISE EXCEPTION 'a stranger read the limit';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  FOREACH bad IN ARRAY ARRAY[-1, 20001, NULL] LOOP
    BEGIN
      PERFORM marathon.admin_set_photo_email_limit('a6900000-0000-4000-8000-000000000001', bad);
      RAISE EXCEPTION 'accepted limit %', bad;
    EXCEPTION WHEN invalid_parameter_value THEN NULL; END;
  END LOOP;
  PERFORM marathon.admin_set_photo_email_limit('a6900000-0000-4000-8000-000000000001', 7);
  PERFORM marathon.admin_set_photo_email_limit('a6900000-0000-4000-8000-000000000001', 7);
END; $test$;
RESET ROLE;
DO $test$
BEGIN
  IF (SELECT array_agg(safe_metadata::text) FROM marathon.platform_audit_events
      WHERE action = 'photo_emails.limit_changed') <> ARRAY['{"to": 7, "from": 0}'] THEN
    RAISE EXCEPTION 'one change must leave one audit row'; END IF;
END; $test$;

-- Emails stop at the limit, and yesterday's use does not count today.
SET LOCAL ROLE marathon_app_role;
DO $test$
BEGIN
  FOR i IN 1..7 LOOP
    IF NOT marathon.take_photo_email() THEN RAISE EXCEPTION 'refused email % of 7', i; END IF;
  END LOOP;
  IF marathon.take_photo_email() THEN RAISE EXCEPTION 'passed the limit'; END IF;
  -- Its own statement: a STABLE function reads the snapshot its statement started with.
  IF (SELECT left_today FROM marathon.photo_email_allowance()) <> 0 THEN
    RAISE EXCEPTION 'left_today is wrong'; END IF;
END; $test$;
RESET ROLE;
SET LOCAL ROLE marathon_identity_role;
DO $test$
BEGIN
  IF (SELECT (daily_limit, used_today) FROM marathon.admin_photo_email_settings(
      'a6900000-0000-4000-8000-000000000001')) <> (7, 7) THEN
    RAISE EXCEPTION 'the admin sees other numbers'; END IF;
  -- Lowering the limit under today's use refuses the next one and leaves nothing negative.
  PERFORM marathon.admin_set_photo_email_limit('a6900000-0000-4000-8000-000000000001', 3);
END; $test$;
RESET ROLE;
SET LOCAL ROLE marathon_app_role;
DO $test$
BEGIN
  IF marathon.take_photo_email()
    OR (SELECT (daily_limit, left_today) FROM marathon.photo_email_allowance()) <> (3, 0) THEN
    RAISE EXCEPTION 'a lowered limit does not hold'; END IF;
END; $test$;
RESET ROLE;
UPDATE marathon.photo_email_settings SET used_on = used_on - 1;
SET LOCAL ROLE marathon_app_role;
DO $test$
BEGIN
  IF (SELECT left_today FROM marathon.photo_email_allowance()) <> 3 THEN
    RAISE EXCEPTION 'a new day must start from zero'; END IF;
  IF NOT marathon.take_photo_email() THEN RAISE EXCEPTION 'a new day was refused'; END IF;
  IF (SELECT left_today FROM marathon.photo_email_allowance()) <> 2 THEN
    RAISE EXCEPTION 'a new day counts wrongly'; END IF;
  -- A stop is kept once, and only asked-for keys are answered.
  PERFORM marathon.stop_photo_emails(sha256('one'));
  PERFORM marathon.stop_photo_emails(sha256('one'));
  PERFORM marathon.stop_photo_emails(sha256('two'));
  IF (SELECT array_agg(k) FROM marathon.stopped_photo_emails(ARRAY[sha256('one'), sha256('three')]) k)
     <> ARRAY[sha256('one')] THEN
    RAISE EXCEPTION 'stops answered wrongly'; END IF;
  BEGIN
    PERFORM marathon.stop_photo_emails('\x00');
    RAISE EXCEPTION 'accepted a short key';
  EXCEPTION WHEN check_violation THEN NULL; END;
  -- Without a tenant context nothing can be written or read.
  BEGIN
    INSERT INTO marathon.photo_emails (organization_id, event_id, registration_id, address_key,
      status, photo_count, requested_by)
    VALUES ('a6910000-0000-4000-8000-000000000001', 'a6920000-0000-4000-8000-000000000001',
      'a6930000-0000-4000-8000-000000000001', sha256('one'), 'sending', 1,
      'a6900000-0000-4000-8000-000000000002');
    RAISE EXCEPTION 'wrote without a tenant';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END; $test$;
SELECT set_config('marathon.organization_id', 'a6910000-0000-4000-8000-000000000001', true);
DO $test$
BEGIN
  INSERT INTO marathon.photo_emails (organization_id, event_id, registration_id, address_key,
    status, photo_count, requested_by)
  VALUES ('a6910000-0000-4000-8000-000000000001', 'a6920000-0000-4000-8000-000000000001',
    'a6930000-0000-4000-8000-000000000001', sha256('one'), 'sending', 1,
    'a6900000-0000-4000-8000-000000000002');
  BEGIN
    INSERT INTO marathon.photo_emails (organization_id, event_id, registration_id, address_key,
      status, photo_count, requested_by)
    VALUES ('a6910000-0000-4000-8000-000000000002', 'a6920000-0000-4000-8000-000000000002',
      'a6930000-0000-4000-8000-000000000002', sha256('one'), 'sending', 1,
      'a6900000-0000-4000-8000-000000000002');
    RAISE EXCEPTION 'wrote for another tenant';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  UPDATE marathon.photo_emails SET status = 'unsure';
  BEGIN
    UPDATE marathon.photo_emails SET status = 'maybe';
    RAISE EXCEPTION 'accepted an unknown status';
  EXCEPTION WHEN check_violation THEN NULL; END;
END; $test$;
SELECT set_config('marathon.organization_id', 'a6910000-0000-4000-8000-000000000002', true);
DO $test$
BEGIN
  IF EXISTS (SELECT 1 FROM marathon.photo_emails) THEN
    RAISE EXCEPTION 'read another tenant''s rows'; END IF;
END; $test$;
RESET ROLE;
-- One row per address of an event, whichever registration has it. The row goes with its registration.
DO $test$
BEGIN
  INSERT INTO marathon.registrations (id, organization_id, event_id, bib_number, email_normalized)
  VALUES ('a6930000-0000-4000-8000-000000000003', 'a6910000-0000-4000-8000-000000000001',
    'a6920000-0000-4000-8000-000000000001', '3', 'a@example.invalid');
  BEGIN
    INSERT INTO marathon.photo_emails (organization_id, event_id, registration_id, address_key,
      status, photo_count, requested_by)
    VALUES ('a6910000-0000-4000-8000-000000000001', 'a6920000-0000-4000-8000-000000000001',
      'a6930000-0000-4000-8000-000000000003', sha256('one'), 'sending', 1,
      'a6900000-0000-4000-8000-000000000002');
    RAISE EXCEPTION 'one address has two rows';
  EXCEPTION WHEN unique_violation THEN NULL; END;
END; $test$;
DO $test$
BEGIN
  DELETE FROM marathon.registrations WHERE id = 'a6930000-0000-4000-8000-000000000001';
  IF EXISTS (SELECT 1 FROM marathon.photo_emails) THEN
    RAISE EXCEPTION 'a row outlived its registration'; END IF;
END; $test$;
ROLLBACK;
