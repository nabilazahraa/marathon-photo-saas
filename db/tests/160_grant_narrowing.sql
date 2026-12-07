-- 0016 grant narrowing: read-only privilege assertions.
BEGIN;
DO $test$
BEGIN
  IF (SELECT version_num FROM public.alembic_version) NOT IN ('0016','0017','0018') THEN
    RAISE EXCEPTION '0016 grant narrowing requires migration 0016';
  END IF;
  IF has_any_column_privilege('marathon_worker_role','marathon.participant_consent_events','SELECT')
    OR has_any_column_privilege('marathon_worker_role','marathon.face_enrollments','SELECT')
  THEN RAISE EXCEPTION 'worker can read consent or enrolments'; END IF;
  IF has_any_column_privilege('marathon_worker_role','marathon.photo_registration_matches','INSERT,UPDATE')
    OR has_any_column_privilege('marathon_worker_role','marathon.photo_match_reviews','INSERT,UPDATE')
    OR has_column_privilege('marathon_worker_role','marathon.photos','original_object_key','UPDATE')
    OR has_column_privilege('marathon_worker_role','marathon.photos','publication_status','UPDATE')
    OR has_column_privilege('marathon_worker_role','marathon.photos','original_sha256','UPDATE')
    OR NOT has_column_privilege('marathon_worker_role','marathon.photos','processing_status','UPDATE')
  THEN RAISE EXCEPTION 'worker keeps match/review/photo writes'; END IF;
  IF NOT has_table_privilege('marathon_worker_role','marathon.photos','INSERT')
    OR NOT has_table_privilege('marathon_worker_role','marathon.photo_usage_events','INSERT')
    OR NOT has_function_privilege('marathon_worker_role',
      'marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric)','EXECUTE')
  THEN RAISE EXCEPTION 'worker lost guarded acceptance or match contribution'; END IF;
  IF has_any_column_privilege('marathon_app_role','marathon.photos','INSERT')
    OR has_any_column_privilege('marathon_app_role','marathon.photo_usage_events','INSERT,UPDATE')
    OR has_any_column_privilege('marathon_app_role','marathon.event_ai_configs','INSERT,UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photos','original_object_key','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photos','original_sha256','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photos','processing_status','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photo_upload_batches','original_count','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photo_upload_batches','uploader_membership_id','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photo_upload_batches','original_count','INSERT')
    OR has_column_privilege('marathon_app_role','marathon.photo_registration_matches','photo_id','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photo_registration_matches','registration_id','UPDATE')
    OR has_column_privilege('marathon_app_role','marathon.photo_registration_matches','organization_id','UPDATE')
  THEN RAISE EXCEPTION 'app keeps unguarded photo, usage, batch count or AI config writes'; END IF;
  IF NOT has_column_privilege('marathon_app_role','marathon.photos','publication_status','UPDATE')
    OR NOT has_column_privilege('marathon_app_role','marathon.photos','published_at','UPDATE')
    OR NOT has_column_privilege('marathon_app_role','marathon.photo_upload_batches','status','UPDATE')
    OR NOT has_column_privilege('marathon_app_role','marathon.photo_registration_matches','decision','UPDATE')
  THEN RAISE EXCEPTION 'app lost publication, batch status or review writes'; END IF;
END;
$test$;
ROLLBACK;
