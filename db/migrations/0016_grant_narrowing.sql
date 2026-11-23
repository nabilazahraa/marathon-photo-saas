-- 0016: narrow inherited v0.2 service grants (AI reviews P3-003 L1, P3-007 M2,
-- P3-009 L1, P3-015 L3). Forward only. Frozen v0.2 and migrations 0001-0015 are unchanged.
-- Every remaining write path runs through code that needs only the grants kept here or
-- through SECURITY DEFINER functions owned by dedicated NOLOGIN roles.

-- Worker: no consent or enrolment reads (biometrics stay disabled; definer functions
-- read what they need as their owners).
REVOKE SELECT ON marathon.participant_consent_events, marathon.face_enrollments
  FROM marathon_worker_role;

-- Worker: matches are contributed only through marathon.contribute_photo_match (definer,
-- candidate-only). Revoking the table privilege also revokes the 0012 column grants, so a
-- compromised worker cannot approve, re-point or review matches.
REVOKE INSERT, UPDATE ON marathon.photo_registration_matches FROM marathon_worker_role;
REVOKE INSERT ON marathon.photo_match_reviews FROM marathon_worker_role;

-- Worker: inserts accepted photos under the 0011 validation guard and never rewrites them.
-- SELECT ... FOR UPDATE (preview and bib OCR row locks) needs UPDATE on one column, so
-- keep only processing_status; keys, checksums, batch and publication stay immutable.
REVOKE UPDATE ON marathon.photos FROM marathon_worker_role;
GRANT UPDATE (processing_status) ON marathon.photos TO marathon_worker_role;

-- API: photos and accepted-usage rows are created only by the worker's guarded acceptance.
REVOKE INSERT ON marathon.photos, marathon.photo_usage_events FROM marathon_app_role;
-- API: publication (P3-012) is the only photo update.
REVOKE UPDATE ON marathon.photos FROM marathon_app_role;
GRANT UPDATE (publication_status, published_at) ON marathon.photos TO marathon_app_role;
-- API: batch status only; original_count belongs to the 0011 acceptance trigger and
-- starts at its default (no API INSERT of the column).
REVOKE INSERT, UPDATE ON marathon.photo_upload_batches FROM marathon_app_role;
GRANT INSERT (id, organization_id, event_id, uploader_membership_id, status, created_at)
  ON marathon.photo_upload_batches TO marathon_app_role;
GRANT UPDATE (status) ON marathon.photo_upload_batches TO marathon_app_role;
-- API: reviews change only decision/review columns (P3-011 and the frozen consent
-- triggers); matches cannot be re-pointed to another photo, runner or tenant.
REVOKE UPDATE ON marathon.photo_registration_matches FROM marathon_app_role;
GRANT UPDATE (decision, reviewed_by_membership_id, reviewed_at, review_reason, source_kind)
  ON marathon.photo_registration_matches TO marathon_app_role;
-- API: no AI configuration writes (P3-015 L3); enablement needs a reviewed migration.
REVOKE INSERT, UPDATE ON marathon.event_ai_configs FROM marathon_app_role;
