\echo 'Constraints: event-wide bibs, composite FKs, checks, jobs, review history'
BEGIN;
\ir _fixtures.sql
DO $test$
DECLARE err TEXT;
  before_count INTEGER;
BEGIN
  -- Same bib in different events is present in the fixtures.
  -- This test may execute as a PostgreSQL superuser, which bypasses RLS.
  -- Explicitly scope fixture assertions; actual RLS is tested under SET ROLE.
  IF (SELECT COUNT(*) FROM marathon.registrations
       WHERE organization_id='10000000-0000-4000-8000-000000000001'
         AND bib_number='1001') <> 1 THEN
    RAISE EXCEPTION 'organization A fixture has unexpected bib count';
  END IF;
  BEGIN
    INSERT INTO marathon.registrations(organization_id,event_id,bib_number,email_normalized,race_category)
    VALUES ('10000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001','1001','duplicate@example.com','Half Marathon');
    RAISE EXCEPTION 'FAIL duplicate event bib accepted';
  EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'PASS duplicate bib rejected'; END;

  BEGIN
    INSERT INTO marathon.event_staff_assignments(organization_id,event_id,membership_id,event_role)
    VALUES ('10000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '12000000-0000-4000-8000-000000000002','photographer');
    RAISE EXCEPTION 'FAIL cross-organization staff accepted';
  EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'PASS cross-organization staff rejected'; END;

  BEGIN
    INSERT INTO marathon.photo_registration_matches
      (organization_id,event_id,photo_id,registration_id,source_kind,
       decision,reviewed_by_membership_id,reviewed_at)
    VALUES ('10000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001',
            '14000000-0000-4000-8000-000000000002','manual','approved',
            '12000000-0000-4000-8000-000000000001',now());
    RAISE EXCEPTION 'FAIL cross-organization photo match accepted';
  EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'PASS cross-organization match rejected'; END;

  BEGIN
    INSERT INTO marathon.photo_products(organization_id,event_id,product_kind,currency,price_minor,active)
    VALUES ('10000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            'single_photo','pkr',1,FALSE);
    RAISE EXCEPTION 'FAIL invalid currency accepted';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'PASS bad currency rejected'; END;

  INSERT INTO marathon.photo_processing_jobs
    (id,organization_id,event_id,photo_id,job_kind,processing_version)
  VALUES ('19000000-0000-4000-8000-000000000001',
          '10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001','preview',1);
  BEGIN
    INSERT INTO marathon.photo_processing_jobs
      (organization_id,event_id,photo_id,job_kind,processing_version)
    VALUES ('10000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '16000000-0000-4000-8000-000000000001','preview',1);
    RAISE EXCEPTION 'FAIL duplicate processing accepted';
  EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'PASS duplicate processing rejected'; END;

  INSERT INTO marathon.photo_registration_matches
    (id,organization_id,event_id,photo_id,registration_id,source_kind,
     decision,reviewed_by_membership_id,reviewed_at)
  VALUES ('20000000-0000-4000-8000-000000000001',
          '10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001',
          '14000000-0000-4000-8000-000000000001',
          'manual','approved','12000000-0000-4000-8000-000000000001',now());
  SELECT COUNT(*) INTO before_count FROM marathon.photo_match_reviews
    WHERE match_id='20000000-0000-4000-8000-000000000001';
  IF before_count <> 1 THEN RAISE EXCEPTION 'match creation not audited'; END IF;
  UPDATE marathon.photo_registration_matches SET decision='rejected',review_reason='wrong runner'
   WHERE id='20000000-0000-4000-8000-000000000001';
  SELECT COUNT(*) INTO before_count FROM marathon.photo_match_reviews
    WHERE match_id='20000000-0000-4000-8000-000000000001';
  IF before_count <> 2 THEN RAISE EXCEPTION 'match review history not captured'; END IF;
  RAISE NOTICE 'PASS review history';
END;
$test$;
ROLLBACK;
