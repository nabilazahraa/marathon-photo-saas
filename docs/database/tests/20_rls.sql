\echo 'RLS: missing context, separate tenants, public published-event exception'
BEGIN;
\ir _fixtures.sql
SELECT set_config('marathon.organization_id','',true);
SET ROLE marathon_app_role;
DO $test$
DECLARE n INTEGER;
BEGIN
  SELECT COUNT(*) INTO n FROM marathon.events;
  IF n <> 0 THEN RAISE EXCEPTION 'missing context leaked events: %',n; END IF;
  SELECT COUNT(*) INTO n FROM marathon.registrations;
  IF n <> 0 THEN RAISE EXCEPTION 'missing context leaked registrations: %',n; END IF;
  BEGIN
    INSERT INTO marathon.events(organization_id,slug,name)
    VALUES('10000000-0000-4000-8000-000000000001','no-context','Attack');
    RAISE EXCEPTION 'FAIL missing context permitted write';
  EXCEPTION WHEN insufficient_privilege THEN NULL;
  END;
  RAISE NOTICE 'PASS missing tenant context denies private reads';
END;
$test$;

SELECT set_config('marathon.organization_id',
 '10000000-0000-4000-8000-000000000001',true);
DO $test$
DECLARE n INTEGER;
BEGIN
  SELECT COUNT(*) INTO n FROM marathon.events;
  IF n <> 1 THEN RAISE EXCEPTION 'Org A sees % events, expected 1',n; END IF;
  IF EXISTS (SELECT 1 FROM marathon.events WHERE slug='marathon-b') THEN
    RAISE EXCEPTION 'Org A can read Org B';
  END IF;
  BEGIN
    INSERT INTO marathon.events(organization_id,slug,name)
    VALUES('10000000-0000-4000-8000-000000000002','injected','Attack');
    RAISE EXCEPTION 'FAIL cross-org write accepted';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS cross-org write rejected by RLS';
  END;
END;
$test$;

SELECT set_config('marathon.organization_id',
 '10000000-0000-4000-8000-000000000002',true);
DO $test$
BEGIN
  IF (SELECT COUNT(*) FROM marathon.events) <> 1
     OR NOT EXISTS (SELECT 1 FROM marathon.events WHERE slug='marathon-b') THEN
    RAISE EXCEPTION 'Org B event visibility incorrect';
  END IF;
  RAISE NOTICE 'PASS tenant reads are isolated';
END;
$test$;

RESET ROLE;
SELECT set_config('marathon.organization_id','',true);
SET ROLE marathon_public_role;
DO $test$
DECLARE n INTEGER;
BEGIN
  SELECT COUNT(id) INTO n FROM marathon.events;
  IF n <> 2 THEN RAISE EXCEPTION 'public role sees % published events, expected 2',n; END IF;
  BEGIN
    PERFORM COUNT(*) FROM marathon.registrations;
    RAISE EXCEPTION 'FAIL public role read private roster';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS public role cannot query registration table';
  END;
  RAISE NOTICE 'PASS explicitly published event discovery';
END;
$test$;
RESET ROLE;
ROLLBACK;
