\set ON_ERROR_STOP on
BEGIN;
-- Synthetic fixtures only; no participant identity fields are needed by the worker.
INSERT INTO marathon.organizations(id,name,slug) VALUES
 ('a3000000-0000-4000-8000-000000000001','P3 Org A','p3-org-a'),
 ('a3000000-0000-4000-8000-000000000002','P3 Org B','p3-org-b');
SELECT set_config('marathon.organization_id','a3000000-0000-4000-8000-000000000001',true);
INSERT INTO marathon.events(id,organization_id,name,slug) VALUES
 ('a3300000-0000-4000-8000-000000000001','a3000000-0000-4000-8000-000000000001','A1','a1'),
 ('a3300000-0000-4000-8000-000000000002','a3000000-0000-4000-8000-000000000001','A2','a2');
SELECT set_config('marathon.organization_id','a3000000-0000-4000-8000-000000000002',true);
INSERT INTO marathon.events(id,organization_id,name,slug) VALUES
 ('a3300000-0000-4000-8000-000000000003','a3000000-0000-4000-8000-000000000002','B1','b1');
INSERT INTO marathon.registrations(organization_id,event_id,bib_number,email_normalized,display_name)
SELECT organization_id,id,'0012','synthetic@runner.invalid','Synthetic'
FROM marathon.events WHERE id IN ('a3300000-0000-4000-8000-000000000001',
 'a3300000-0000-4000-8000-000000000002','a3300000-0000-4000-8000-000000000003');

DO $test$
DECLARE t text; f regprocedure;
BEGIN
 FOREACH t IN ARRAY ARRAY['event_bib_rules','event_upload_windows','registrations'] LOOP
  IF NOT EXISTS (SELECT FROM pg_class WHERE oid=('marathon.'||t)::regclass
    AND relrowsecurity AND relforcerowsecurity) THEN RAISE EXCEPTION 'RLS missing'; END IF;
 END LOOP;
 FOREACH t IN ARRAY ARRAY['event_bib_rules','event_upload_windows'] LOOP
  IF has_table_privilege('marathon_app_role','marathon.'||t,'INSERT,UPDATE,DELETE,TRUNCATE')
    OR has_table_privilege('marathon_worker_role','marathon.'||t,'INSERT,UPDATE,DELETE,TRUNCATE')
    OR has_any_column_privilege('marathon_public_role','marathon.'||t,'SELECT')
    OR has_any_column_privilege('marathon_identity_role','marathon.'||t,'SELECT')
  THEN RAISE EXCEPTION 'unsafe event control grants'; END IF;
 END LOOP;
 FOREACH f IN ARRAY ARRAY[
  'marathon.set_event_upload_window(uuid,uuid,boolean)'::regprocedure,
  'marathon.set_event_bib_rules(uuid,uuid,text,integer,integer,text)'::regprocedure] LOOP
  IF NOT EXISTS (SELECT FROM pg_proc WHERE oid=f AND prosecdef
    AND proowner='marathon_event_controls'::regrole
    AND proconfig=ARRAY['search_path=pg_catalog, marathon, pg_temp'])
   OR has_function_privilege('marathon_worker_role',f,'EXECUTE')
   OR has_function_privilege('marathon_public_role',f,'EXECUTE')
   OR has_function_privilege('marathon_identity_role',f,'EXECUTE')
  THEN RAISE EXCEPTION 'unsafe event control function'; END IF;
 END LOOP;
 IF has_function_privilege('marathon_app_role',
   'marathon.lock_event_controls_actor(uuid,uuid)','EXECUTE')
 THEN RAISE EXCEPTION 'private authority helper exposed'; END IF;
END;
$test$;

SET LOCAL ROLE marathon_worker_role;
SELECT set_config('marathon.organization_id','a3000000-0000-4000-8000-000000000001',true);
DO $test$
DECLARE c text; n integer;
BEGIN
 SELECT count(id) INTO n FROM marathon.registrations
  WHERE event_id IN ('a3300000-0000-4000-8000-000000000001',
    'a3300000-0000-4000-8000-000000000002','a3300000-0000-4000-8000-000000000003');
 IF n<>2 THEN RAISE EXCEPTION 'worker tenant leakage'; END IF;
 IF (SELECT count(id) FROM marathon.registrations
     WHERE event_id='a3300000-0000-4000-8000-000000000001' AND bib_number='0012'
       AND status='active')<>1 THEN RAISE EXCEPTION 'worker bib projection failed'; END IF;
 FOREACH c IN ARRAY ARRAY['display_name','email_normalized','organization_id','race_category',
   'import_batch_id','created_at','updated_at'] LOOP
  BEGIN
   EXECUTE 'SELECT '||quote_ident(c)||' FROM marathon.registrations LIMIT 1';
   RAISE EXCEPTION 'private registration column readable';
  EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 END LOOP;
 BEGIN
  PERFORM * FROM marathon.registrations;
  RAISE EXCEPTION 'worker SELECT star allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
  PERFORM id FROM marathon.registrations WHERE email_normalized='synthetic@runner.invalid';
  RAISE EXCEPTION 'private predicate allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
  UPDATE marathon.registrations SET status='withdrawn';
  RAISE EXCEPTION 'worker roster write allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
  PERFORM changed_by_membership_id FROM marathon.event_upload_windows;
  RAISE EXCEPTION 'worker window actor readable';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END;
$test$;
SELECT set_config('marathon.organization_id','a3000000-0000-4000-8000-000000000002',true);
DO $test$
BEGIN
 IF (SELECT count(id) FROM marathon.registrations
   WHERE event_id IN ('a3300000-0000-4000-8000-000000000001',
     'a3300000-0000-4000-8000-000000000002','a3300000-0000-4000-8000-000000000003'))<>1
 THEN RAISE EXCEPTION 'worker Org B isolation failed'; END IF;
END;
$test$;
SELECT set_config('marathon.organization_id','',true);
DO $test$
BEGIN
 IF EXISTS (SELECT id FROM marathon.registrations)
  OR EXISTS (SELECT event_id FROM marathon.event_bib_rules)
  OR EXISTS (SELECT event_id FROM marathon.event_upload_windows)
 THEN RAISE EXCEPTION 'missing context read allowed'; END IF;
END;
$test$;
RESET ROLE;

-- Exercise RLS WITH CHECK and tenant FKs using the isolated function owner, whose
-- privileges services cannot assume. Also verify database-level format constraints.
SET LOCAL ROLE marathon_event_controls;
SELECT set_config('marathon.organization_id','a3000000-0000-4000-8000-000000000001',true);
DO $test$
BEGIN
 IF NOT EXISTS (SELECT FROM marathon.event_bib_rules
  WHERE event_id='a3300000-0000-4000-8000-000000000001'
   AND allowed_characters='0123456789' AND min_length=1 AND max_length=6 AND prefix IS NULL)
 THEN RAISE EXCEPTION 'bib defaults missing'; END IF;
 IF EXISTS (SELECT FROM marathon.event_upload_windows WHERE is_open
  OR changed_by_membership_id IS NOT NULL OR changed_at IS NOT NULL)
 THEN RAISE EXCEPTION 'unsafe upload defaults'; END IF;
 BEGIN
  INSERT INTO marathon.event_bib_rules(organization_id,event_id)
   VALUES ('a3000000-0000-4000-8000-000000000001','a3300000-0000-4000-8000-000000000003');
  RAISE EXCEPTION 'mixed event tenant accepted';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
 BEGIN
  UPDATE marathon.event_bib_rules SET organization_id='a3000000-0000-4000-8000-000000000002'
    WHERE event_id='a3300000-0000-4000-8000-000000000001';
  RAISE EXCEPTION 'tenant move accepted';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 BEGIN
  UPDATE marathon.event_bib_rules SET max_length=0;
  RAISE EXCEPTION 'invalid lengths accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE marathon.event_bib_rules SET allowed_characters='';
  RAISE EXCEPTION 'empty alphabet accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE marathon.event_bib_rules SET prefix='X';
  RAISE EXCEPTION 'prefix outside alphabet accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 UPDATE marathon.event_bib_rules SET allowed_characters='AB0123456789-',
  min_length=4,max_length=8,prefix='A-' WHERE event_id='a3300000-0000-4000-8000-000000000001';
 IF NOT EXISTS (SELECT FROM marathon.event_bib_rules
  WHERE event_id='a3300000-0000-4000-8000-000000000002' AND allowed_characters='0123456789')
 THEN RAISE EXCEPTION 'same-tenant event configuration crossed'; END IF;
END;
$test$;
SELECT set_config('marathon.organization_id','',true);
DO $test$
BEGIN
 BEGIN
  INSERT INTO marathon.event_upload_windows(organization_id,event_id)
   VALUES ('a3000000-0000-4000-8000-000000000001',gen_random_uuid());
  RAISE EXCEPTION 'missing context write accepted';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END;
$test$;
RESET ROLE;
ROLLBACK;

-- Installed v0.2 triggers are active database entry points. Reuse the unchanged
-- synthetic baseline evidence so the normal hosted harness covers worker grants
-- and the narrow lookup fix, not only migration-owner execution before upgrade.
BEGIN;
\ir ../../docs/database/tests/_fixtures.sql
INSERT INTO marathon.detected_bibs
 (id,organization_id,event_id,photo_id,raw_ocr_text,bib_candidate)
VALUES ('a3400000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '16000000-0000-4000-8000-000000000001','1001','1001');
-- 0016: the worker contributes matches only through contribute_photo_match.
SET LOCAL ROLE marathon_worker_role;
DO $test$
BEGIN
 BEGIN
  INSERT INTO marathon.photo_registration_matches
   (id,organization_id,event_id,photo_id,registration_id,source_kind,detected_bib_id)
  VALUES ('a3500000-0000-4000-8000-000000000009',
   '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
   '16000000-0000-4000-8000-000000000001','14000000-0000-4000-8000-000000000001',
   'bib','a3400000-0000-4000-8000-000000000001');
  RAISE EXCEPTION 'worker direct match insert accepted';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END;
$test$;
RESET ROLE;
-- The invoker match triggers are exercised by the API role, which keeps review columns.
SET LOCAL ROLE marathon_app_role;
INSERT INTO marathon.photo_registration_matches
 (id,organization_id,event_id,photo_id,registration_id,source_kind,detected_bib_id)
VALUES ('a3500000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '16000000-0000-4000-8000-000000000001','14000000-0000-4000-8000-000000000001',
 'bib','a3400000-0000-4000-8000-000000000001');
UPDATE marathon.photo_registration_matches SET decision='approved'
 WHERE id='a3500000-0000-4000-8000-000000000001';
DO $test$
BEGIN
 IF EXISTS (SELECT FROM pg_proc WHERE oid IN
   ('marathon.validate_photo_match()'::regprocedure,
    'marathon.validate_bib_correction()'::regprocedure) AND prosecdef)
 THEN RAISE EXCEPTION 'match guard gained definer authority'; END IF;
 IF (SELECT count(*) FROM marathon.photo_match_reviews
   WHERE match_id='a3500000-0000-4000-8000-000000000001') <> 2
 THEN RAISE EXCEPTION 'candidate/approval history changed'; END IF;
 UPDATE marathon.detected_bibs SET corrected_bib_number='9999',
   corrected_by_membership_id='12000000-0000-4000-8000-000000000001',
   corrected_at=now(),correction_reason='Synthetic correction'
   WHERE id='a3400000-0000-4000-8000-000000000001';
 IF EXISTS(SELECT FROM marathon.current_photo_registration_matches
     WHERE id='a3500000-0000-4000-8000-000000000001')
   OR (SELECT decision FROM marathon.photo_registration_matches
     WHERE id='a3500000-0000-4000-8000-000000000001')<>'approved'
 THEN RAISE EXCEPTION 'correction must invalidate current access and preserve approval'; END IF;

END;
$test$;
UPDATE marathon.photo_registration_matches SET decision='rejected'
 WHERE id='a3500000-0000-4000-8000-000000000001';
UPDATE marathon.detected_bibs SET corrected_bib_number='9999',
 corrected_by_membership_id='12000000-0000-4000-8000-000000000001',
 corrected_at=now(),correction_reason='Synthetic correction'
 WHERE id='a3400000-0000-4000-8000-000000000001';
DO $test$
BEGIN
 BEGIN
  UPDATE marathon.photo_registration_matches SET decision='approved'
   WHERE id='a3500000-0000-4000-8000-000000000001';
  RAISE EXCEPTION 'contradictory approval accepted';
 EXCEPTION WHEN raise_exception THEN
  IF SQLERRM <> 'approved bib match contradicts OCR/correction evidence' THEN RAISE; END IF;
 END;
 IF (SELECT raw_ocr_text FROM marathon.detected_bibs
   WHERE id='a3400000-0000-4000-8000-000000000001') <> '1001'
 THEN RAISE EXCEPTION 'raw evidence changed'; END IF;
END;
$test$;
RESET ROLE;
ROLLBACK;
