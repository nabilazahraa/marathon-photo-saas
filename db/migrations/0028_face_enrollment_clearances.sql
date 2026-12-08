-- 0028 P4-004 part 3: the record of staff clearing a registration's enrolled face. Forward
-- only, additive; frozen v0.2 and migrations 0001-0027 and 0023 are unchanged.
--
-- One enrolled face per registration, replaced only by staff (owner decision, nabilazahraa,
-- 7 Dec 2026, P4-003 step 2). A runner's own withdrawal revokes the face but does not let
-- them enrol a different one. Staff may clear the face on the runner's request, and a roster
-- email correction clears it because the face may belong to the wrong person (FR-AUT-06).
-- Each cleared enrollment gets one immutable row here; selfie enrollment (Track B) may allow
-- a new enrollment only when every earlier enrollment that is not 'failed' has one.
--
-- Rows hold ids, a reason and the staff user only: no face data, selfie or email.

CREATE TABLE marathon.face_enrollment_clearances (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  registration_id uuid NOT NULL,
  face_enrollment_id uuid NOT NULL,
  reason text NOT NULL CHECK (reason IN ('staff_request', 'email_change')),
  cleared_by_user_id uuid NOT NULL REFERENCES marathon.app_users(id),
  cleared_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (organization_id, event_id, face_enrollment_id),
  FOREIGN KEY (organization_id, event_id, registration_id, face_enrollment_id)
    REFERENCES marathon.face_enrollments(organization_id, event_id, registration_id, id)
);
ALTER TABLE marathon.face_enrollment_clearances ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.face_enrollment_clearances FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.face_enrollment_clearances
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);

-- A clearance is recorded only for a face already out of service (revoked, or on its way
-- to provider deletion, or deleted), so it can never sit beside a live enrollment.
CREATE FUNCTION marathon.guard_face_enrollment_clearance() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM 1 FROM marathon.face_enrollments f
  WHERE (f.organization_id, f.event_id, f.registration_id, f.id)
      = (NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.face_enrollment_id)
    AND f.status IN ('revoked', 'deletion_pending', 'deleted');
  IF NOT FOUND THEN
    RAISE EXCEPTION 'face enrollment is still in service' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER guard_face_enrollment_clearance
  BEFORE INSERT ON marathon.face_enrollment_clearances
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_face_enrollment_clearance();
REVOKE ALL ON FUNCTION marathon.guard_face_enrollment_clearance() FROM PUBLIC;

-- The API records clearances and reads them; nothing edits or deletes one.
REVOKE ALL ON marathon.face_enrollment_clearances FROM PUBLIC, marathon_app_role,
  marathon_identity_role, marathon_public_role, marathon_worker_role;
GRANT SELECT ON marathon.face_enrollment_clearances TO marathon_app_role;
GRANT INSERT (organization_id, event_id, registration_id, face_enrollment_id, reason,
  cleared_by_user_id) ON marathon.face_enrollment_clearances TO marathon_app_role;
