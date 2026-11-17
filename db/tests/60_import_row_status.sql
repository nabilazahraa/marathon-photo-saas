\set ON_ERROR_STOP on
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
SELECT set_config('marathon.organization_id', '10000000-0000-4000-8000-000000000001', true);
INSERT INTO marathon.registration_import_batches(id, organization_id, event_id,
  uploaded_by_membership_id)
VALUES ('19000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000001',
        '13000000-0000-4000-8000-000000000001', '12000000-0000-4000-8000-000000000001');
SET LOCAL ROLE marathon_app_role;
DO $test$
DECLARE org uuid := '10000000-0000-4000-8000-000000000001';
        ev uuid := '13000000-0000-4000-8000-000000000001';
        b uuid := '19000000-0000-4000-8000-000000000002';
BEGIN
 INSERT INTO marathon.registration_import_rows
   (organization_id, event_id, import_batch_id, row_number, registration_status)
 VALUES (org, ev, b, 2, 'withdrawn');
 BEGIN
   INSERT INTO marathon.registration_import_rows
     (organization_id, event_id, import_batch_id, row_number, registration_status)
   VALUES (org, ev, b, 3, 'deleted');
   RAISE EXCEPTION 'invalid import registration status accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 -- Status survives the personal-data purge.
 UPDATE marathon.registration_import_rows SET purged_at = now() WHERE row_number = 2;
 IF (SELECT registration_status FROM marathon.registration_import_rows WHERE row_number = 2)
    <> 'withdrawn' THEN RAISE EXCEPTION 'status lost'; END IF;
END;
$test$;
RESET ROLE;
ROLLBACK;
