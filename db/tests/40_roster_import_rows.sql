\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);
INSERT INTO marathon.registration_import_batches(id, organization_id, event_id,
  uploaded_by_membership_id)
VALUES ('19000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
        '13000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000001');

DO $test$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'marathon' AND c.relname = 'registration_import_rows'
     AND c.relrowsecurity AND c.relforcerowsecurity)
 THEN RAISE EXCEPTION 'RLS not forced'; END IF;
 IF has_table_privilege('marathon_app_role','marathon.registration_import_rows','DELETE')
 OR has_table_privilege('marathon_worker_role','marathon.registration_import_rows','SELECT')
 OR has_table_privilege('marathon_public_role','marathon.registration_import_rows','SELECT')
 OR has_table_privilege('marathon_identity_role','marathon.registration_import_rows','SELECT')
 THEN RAISE EXCEPTION 'unexpected grants'; END IF;
END;
$test$;

SET LOCAL ROLE marathon_app_role;
DO $test$
DECLARE org uuid := '10000000-0000-4000-8000-000000000001';
        ev uuid := '13000000-0000-4000-8000-000000000001';
        b uuid := '19000000-0000-4000-8000-000000000001';
BEGIN
 INSERT INTO marathon.registration_import_rows
   (organization_id, event_id, import_batch_id, row_number, bib_number, email_normalized)
 VALUES (org, ev, b, 1, '0042', 'runner-1@example.invalid');
 INSERT INTO marathon.registration_import_rows
   (organization_id, event_id, import_batch_id, row_number, bib_number, error_codes)
 VALUES (org, ev, b, 2, '0042', ARRAY['bib_number.duplicate_in_file','email.missing']);
 IF (SELECT bib_number FROM marathon.registration_import_rows WHERE row_number = 1) <> '0042'
 THEN RAISE EXCEPTION 'leading zeros lost'; END IF;
 BEGIN
   INSERT INTO marathon.registration_import_rows
     (organization_id, event_id, import_batch_id, row_number, error_codes)
   VALUES (org, ev, b, 3, ARRAY['bib 0042 is duplicated']);
   RAISE EXCEPTION 'free-text error accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
   INSERT INTO marathon.registration_import_rows
     (organization_id, event_id, import_batch_id, row_number, email_normalized)
   VALUES (org, ev, b, 4, 'Runner@Example.invalid');
   RAISE EXCEPTION 'unnormalized email staged';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
   INSERT INTO marathon.registration_import_rows
     (organization_id, event_id, import_batch_id, row_number)
   VALUES (org, ev, b, 1);
   RAISE EXCEPTION 'duplicate row number accepted';
 EXCEPTION WHEN unique_violation THEN NULL; END;
 BEGIN
   UPDATE marathon.registration_import_rows SET purged_at = now() WHERE row_number = 1;
   RAISE EXCEPTION 'purged row kept personal data';
 EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE marathon.registration_import_rows
    SET bib_number = NULL, email_normalized = NULL, display_name = NULL,
        race_category = NULL, purged_at = now();
 IF EXISTS (SELECT 1 FROM marathon.registration_import_rows
            WHERE bib_number IS NOT NULL OR email_normalized IS NOT NULL)
 THEN RAISE EXCEPTION 'purge incomplete'; END IF;
 IF (SELECT cardinality(error_codes) FROM marathon.registration_import_rows
     WHERE row_number = 2) <> 2
 THEN RAISE EXCEPTION 'error report lost on purge'; END IF;
END;
$test$;

-- Org B cannot see or append to Org A's import; missing context sees nothing.
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000002', true);
DO $test$
BEGIN
 IF EXISTS (SELECT 1 FROM marathon.registration_import_rows)
 THEN RAISE EXCEPTION 'cross-tenant import rows visible'; END IF;
 BEGIN
   INSERT INTO marathon.registration_import_rows
     (organization_id, event_id, import_batch_id, row_number)
   VALUES ('10000000-0000-4000-8000-000000000001', '13000000-0000-4000-8000-000000000001',
           '19000000-0000-4000-8000-000000000001', 9);
   RAISE EXCEPTION 'cross-tenant import row written';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
   INSERT INTO marathon.registration_import_rows
     (organization_id, event_id, import_batch_id, row_number)
   VALUES ('10000000-0000-4000-8000-000000000002', '13000000-0000-4000-8000-000000000002',
           '19000000-0000-4000-8000-000000000001', 9);
   RAISE EXCEPTION 'row attached to another tenant batch';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
END;
$test$;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
 IF EXISTS (SELECT 1 FROM marathon.registration_import_rows)
 THEN RAISE EXCEPTION 'import rows visible without tenant context'; END IF;
END;
$test$;
RESET ROLE;
ROLLBACK;
