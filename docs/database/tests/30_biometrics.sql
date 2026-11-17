\echo 'Biometrics: purpose-bound consent, withdrawal, session, deletion'
BEGIN;
\ir _fixtures.sql

INSERT INTO marathon.participant_sessions
 (id,organization_id,event_id,registration_id,session_token_hash,expires_at)
VALUES ('21000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001',decode(repeat('12',32),'hex'),now()+interval '1 day');
INSERT INTO marathon.event_ai_configs
 (organization_id,event_id,face_collection_reference,face_indexing_enabled,face_search_enabled)
VALUES ('10000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001','test-collection',TRUE,TRUE);

INSERT INTO marathon.participant_consent_events
 (id,organization_id,event_id,registration_id,consent_kind,action,policy_version)
VALUES ('22000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001','communications','granted','v1');

DO $test$
DECLARE err TEXT;
BEGIN
  BEGIN
    INSERT INTO marathon.face_enrollments
      (organization_id,event_id,registration_id,consent_event_id,binding_method,
       provider_face_reference,status)
    VALUES ('10000000-0000-4000-8000-000000000001',
            '13000000-0000-4000-8000-000000000001',
            '14000000-0000-4000-8000-000000000001',
            '22000000-0000-4000-8000-000000000001','verified_selfie','face-001','active');
    RAISE EXCEPTION 'FAIL communications consent authorized biometric enrollment';
  EXCEPTION WHEN raise_exception THEN
    GET STACKED DIAGNOSTICS err = MESSAGE_TEXT;
    IF err NOT LIKE 'face enrollment must reference%' THEN RAISE; END IF;
    RAISE NOTICE 'PASS communications consent never enrolls face';
  END;
END;
$test$;

INSERT INTO marathon.participant_consent_events
 (id,organization_id,event_id,registration_id,consent_kind,action,policy_version)
VALUES
 ('22000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','14000000-0000-4000-8000-000000000001',
  'face_enrollment','granted','biometric-v1'),
 ('22000000-0000-4000-8000-000000000003','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','14000000-0000-4000-8000-000000000001',
  'face_search','granted','biometric-v1');

INSERT INTO marathon.face_enrollments
 (id,organization_id,event_id,registration_id,consent_event_id,binding_method,
  provider_face_reference,status)
VALUES ('23000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001','22000000-0000-4000-8000-000000000002',
 'verified_selfie','face-001','active');

INSERT INTO marathon.face_search_requests
 (id,organization_id,event_id,registration_id,participant_session_id,face_enrollment_id,
  consent_event_id,status)
VALUES ('24000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001','21000000-0000-4000-8000-000000000001',
 '23000000-0000-4000-8000-000000000001','22000000-0000-4000-8000-000000000003',
 'authorized');

INSERT INTO marathon.participant_consent_events
 (id,organization_id,event_id,registration_id,consent_kind,action,policy_version)
VALUES ('22000000-0000-4000-8000-000000000004',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001','face_search','withdrawn','biometric-v1');

DO $test$
DECLARE err TEXT;
BEGIN
 IF (SELECT status FROM marathon.face_search_requests
      WHERE id='24000000-0000-4000-8000-000000000001') <> 'rejected' THEN
   RAISE EXCEPTION 'withdrawal did not cancel authorized search';
 END IF;
 IF (SELECT status FROM marathon.face_enrollments
      WHERE id='23000000-0000-4000-8000-000000000001') <> 'deletion_pending' THEN
   RAISE EXCEPTION 'withdrawal did not queue provider face deletion';
 END IF;
 BEGIN
   INSERT INTO marathon.face_search_requests
     (organization_id,event_id,registration_id,participant_session_id,
      face_enrollment_id,consent_event_id)
   VALUES ('10000000-0000-4000-8000-000000000001',
           '13000000-0000-4000-8000-000000000001',
           '14000000-0000-4000-8000-000000000001',
           '21000000-0000-4000-8000-000000000001',
           '23000000-0000-4000-8000-000000000001',
           '22000000-0000-4000-8000-000000000003');
   RAISE EXCEPTION 'FAIL withdrawn search consent authorized another search';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err = MESSAGE_TEXT;
   IF err NOT LIKE 'face search denied%' THEN RAISE; END IF;
 END;
 IF (SELECT bib_number FROM marathon.registrations
     WHERE id='14000000-0000-4000-8000-000000000001') <> '1001' THEN
   RAISE EXCEPTION 'bib lookup unavailable after facial consent withdrawal';
 END IF;
 RAISE NOTICE 'PASS withdrawal prevents search, queues deletion; bib remains usable';
END;
$test$;

UPDATE marathon.face_enrollments
 SET status='deleted',provider_deleted_at=now(),source_image_deleted_at=now()
 WHERE id='23000000-0000-4000-8000-000000000001';

DO $test$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM marathon.face_enrollments
   WHERE id='23000000-0000-4000-8000-000000000001'
     AND status='deleted' AND provider_deletion_requested_at IS NOT NULL
     AND provider_deleted_at IS NOT NULL) THEN
   RAISE EXCEPTION 'provider deletion confirmation missing';
 END IF;
 RAISE NOTICE 'PASS provider deletion lifecycle';
END;
$test$;
ROLLBACK;
