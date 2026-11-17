\echo 'Photo pipeline: immutable OCR, corrected matches, independent jobs, usage'
BEGIN;
\ir _fixtures.sql

INSERT INTO marathon.detected_bibs
 (id,organization_id,event_id,photo_id,raw_ocr_text,bib_candidate,detection_confidence)
VALUES ('40000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '16000000-0000-4000-8000-000000000001','OCR read: 1001','1001',96.5);

DO $test$
DECLARE err TEXT;
BEGIN
 BEGIN
  INSERT INTO marathon.detected_faces
   (organization_id,event_id,photo_id,provider_face_reference)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001','face-without-consent-config');
  RAISE EXCEPTION 'FAIL provider face indexed while event AI disabled';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'event face indexing is disabled%' THEN RAISE; END IF;
 END;
 BEGIN
  UPDATE marathon.detected_bibs SET raw_ocr_text='changed'
   WHERE id='40000000-0000-4000-8000-000000000001';
  RAISE EXCEPTION 'FAIL original OCR evidence could be rewritten';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'raw OCR evidence is immutable%' THEN RAISE; END IF;
 END;
 BEGIN
  INSERT INTO marathon.photo_registration_matches
   (organization_id,event_id,photo_id,registration_id,source_kind,decision)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001',
          '14000000-0000-4000-8000-000000000001','bib','candidate');
  RAISE EXCEPTION 'FAIL bib match had no detection reference';
 EXCEPTION WHEN check_violation THEN NULL;
 END;
 RAISE NOTICE 'PASS immutable detection evidence and source-specific match fields';
END;
$test$;

INSERT INTO marathon.photo_registration_matches
 (id,organization_id,event_id,photo_id,registration_id,source_kind,detected_bib_id,decision)
VALUES ('41000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '16000000-0000-4000-8000-000000000001','14000000-0000-4000-8000-000000000001',
 'bib','40000000-0000-4000-8000-000000000001','approved');

DO $test$
DECLARE err TEXT;
BEGIN
 BEGIN
  UPDATE marathon.detected_bibs
   SET corrected_bib_number='9999',corrected_by_membership_id='12000000-0000-4000-8000-000000000001',
       corrected_at=now(),correction_reason='Manual review'
   WHERE id='40000000-0000-4000-8000-000000000001';
  RAISE EXCEPTION 'FAIL correction contradicted approved match';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'correction contradicts approved%' THEN RAISE; END IF;
 END;
END;
$test$;

UPDATE marathon.photo_registration_matches SET decision='rejected',review_reason='incorrect OCR'
 WHERE id='41000000-0000-4000-8000-000000000001';
UPDATE marathon.detected_bibs
 SET corrected_bib_number='9999',corrected_by_membership_id='12000000-0000-4000-8000-000000000001',
     corrected_at=now(),correction_reason='Manual review'
 WHERE id='40000000-0000-4000-8000-000000000001';

DO $test$
DECLARE err TEXT;
BEGIN
 BEGIN
  UPDATE marathon.photo_registration_matches SET decision='approved'
   WHERE id='41000000-0000-4000-8000-000000000001';
  RAISE EXCEPTION 'FAIL approved match contradicts corrected bib';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'approved bib match contradicts%' THEN RAISE; END IF;
 END;
 IF (SELECT raw_ocr_text FROM marathon.detected_bibs
      WHERE id='40000000-0000-4000-8000-000000000001') <> 'OCR read: 1001' THEN
   RAISE EXCEPTION 'raw AI evidence was altered by correction';
 END IF;
 RAISE NOTICE 'PASS correction and approval consistency';
END;
$test$;

INSERT INTO marathon.photo_processing_jobs
 (organization_id,event_id,photo_id,job_kind,processing_version,max_attempts)
VALUES
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '16000000-0000-4000-8000-000000000001','preview',1,3),
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '16000000-0000-4000-8000-000000000001','bib_ocr',1,5),
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '16000000-0000-4000-8000-000000000001','bib_ocr',2,5);

DO $test$
DECLARE err TEXT;
BEGIN
 IF (SELECT COUNT(*) FROM marathon.photo_processing_jobs
      WHERE photo_id='16000000-0000-4000-8000-000000000001') <> 3 THEN
   RAISE EXCEPTION 'different job kinds or versions were merged';
 END IF;
 BEGIN
  INSERT INTO marathon.photo_processing_jobs
   (organization_id,event_id,photo_id,job_kind,processing_version,status)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001','preview',2,'running');
  RAISE EXCEPTION 'FAIL running job without lease';
 EXCEPTION WHEN check_violation THEN NULL;
 END;
 BEGIN
  INSERT INTO marathon.photo_usage_events
   (organization_id,event_id,photo_id,usage_kind,photo_delta)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001','reversed_original',-1);
  RAISE EXCEPTION 'FAIL reversed unaccepted image usage';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'cannot reverse a photo%' THEN RAISE; END IF;
 END;
 RAISE NOTICE 'PASS independent job/version identity and leasing constraints';
END;
$test$;

INSERT INTO marathon.photo_usage_events
 (organization_id,event_id,photo_id,usage_kind,photo_delta)
VALUES
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '16000000-0000-4000-8000-000000000001','accepted_original',1);
INSERT INTO marathon.photo_usage_events
 (organization_id,event_id,photo_id,usage_kind,photo_delta)
VALUES
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '16000000-0000-4000-8000-000000000001','reversed_original',-1);
ROLLBACK;
