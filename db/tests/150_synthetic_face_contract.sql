-- P3-015 read-only contract assertions. No schema, grants or runtime enablement.
BEGIN;
DO $test$
BEGIN
  IF (SELECT count(*) FROM pg_class WHERE oid IN (
      'marathon.event_ai_configs'::regclass, 'marathon.detected_faces'::regclass,
      'marathon.photo_processing_jobs'::regclass, 'marathon.photos'::regclass,
      'marathon.face_enrollments'::regclass, 'marathon.participant_consent_events'::regclass,
      'marathon.face_search_requests'::regclass, 'marathon.photo_registration_matches'::regclass,
      'marathon.photo_match_reviews'::regclass, 'marathon.job_publications'::regclass)
    AND relrowsecurity AND relforcerowsecurity) <> 10
  THEN RAISE EXCEPTION 'synthetic contract requires forced RLS'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_index WHERE
      indexrelid='marathon.unique_event_face_collection'::regclass AND indisunique)
    OR NOT EXISTS (SELECT 1 FROM pg_index WHERE
      indexrelid='marathon.unique_indexed_face_reference'::regclass AND indisunique)
  THEN RAISE EXCEPTION 'synthetic collection/evidence uniqueness missing'; END IF;
  IF has_any_column_privilege('marathon_worker_role','marathon.event_ai_configs','INSERT,UPDATE')
    OR has_table_privilege('marathon_worker_role','marathon.detected_faces','DELETE,TRUNCATE')
    OR has_column_privilege('marathon_worker_role','marathon.registrations','email_normalized','SELECT')
    OR has_column_privilege('marathon_worker_role','marathon.registrations','display_name','SELECT')
  THEN RAISE EXCEPTION 'synthetic worker privilege boundary changed'; END IF;
  IF (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled='O' AND
      (tgrelid='marathon.photo_processing_jobs'::regclass AND tgname='face_index_job_guard'
       OR tgrelid='marathon.detected_faces'::regclass AND tgname='indexed_photo_face_guard')) <> 2
    OR (SELECT prosecdef FROM pg_proc WHERE
      oid='marathon.guard_event_photo_face_index()'::regprocedure)
  THEN RAISE EXCEPTION 'existing invoker face guards changed'; END IF;
END;
$test$;
ROLLBACK;
