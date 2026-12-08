-- 0028 P4-004 part 3: the record of staff clearing a registration's enrolled face. Forward
-- only, additive; frozen v0.2 and migrations 0001-0027 and 0023 are unchanged.
--
-- One enrolled face per registration, replaced only by staff (owner decision, nabilazahraa,
-- 7 Dec 2026, P4-003 step 2). A runner's own withdrawal revokes the face but does not let
-- them enrol a different one. Staff may clear the face on the runner's request, and a roster
-- email correction clears it because the face may belong to the wrong person (FR-AUT-06).
-- Each cleared enrollment gets one immutable row here; selfie enrollment accepts a new face
-- only when every earlier enrollment that is not 'failed' has one (P4-003 code, changed in
-- the same PR with Track B's agreement, 8 Dec 2026).
--
-- Rows are written only by marathon.record_face_enrollment_clearances, a SECURITY DEFINER
-- function owned by the 0027 NOLOGIN role marathon_face_settings, which requires an active
-- owner or admin as the actor. The API role can read clearances but not write them, so no
-- participant path can forge one.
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

-- The API reads clearances (selfie enrollment checks them); nobody edits or deletes one.
REVOKE ALL ON marathon.face_enrollment_clearances FROM PUBLIC, marathon_app_role,
  marathon_identity_role, marathon_public_role, marathon_worker_role;
GRANT SELECT ON marathon.face_enrollment_clearances TO marathon_app_role;

-- The writer's owner: only what the function and the guard trigger read and write, all
-- still under the tenant policies.
GRANT SELECT (id, organization_id, event_id) ON marathon.registrations TO marathon_face_settings;
GRANT SELECT (id, organization_id, event_id, registration_id, status)
  ON marathon.face_enrollments TO marathon_face_settings;
GRANT SELECT (organization_id, event_id, face_enrollment_id)
  ON marathon.face_enrollment_clearances TO marathon_face_settings;
GRANT INSERT (organization_id, event_id, registration_id, face_enrollment_id, reason,
  cleared_by_user_id) ON marathon.face_enrollment_clearances TO marathon_face_settings;

-- Records a clearance for each of the registration's enrollments that is out of service and
-- not yet cleared; returns how many. The caller has already taken the faces out of service
-- under the runner's consent lock. Errors: 42501 no tenant context or actor not an active
-- owner/admin, 23514 invalid arguments, P0002 unknown registration in this event.
CREATE FUNCTION marathon.record_face_enrollment_clearances(p_event uuid, p_registration uuid,
    p_actor uuid, p_reason text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  n integer;
BEGIN
  IF o IS NULL OR p_actor IS NULL OR NOT EXISTS (
      SELECT 1 FROM marathon.organization_memberships m
      WHERE m.organization_id = o AND m.user_id = p_actor AND m.status = 'active'
        AND m.role IN ('owner', 'admin')) THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  IF p_event IS NULL OR p_registration IS NULL
     OR p_reason IS NULL OR p_reason NOT IN ('staff_request', 'email_change') THEN
    RAISE EXCEPTION 'invalid clearance' USING ERRCODE = '23514';
  END IF;
  PERFORM 1 FROM marathon.registrations r
  WHERE r.organization_id = o AND r.event_id = p_event AND r.id = p_registration;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'registration not found' USING ERRCODE = 'P0002';
  END IF;
  INSERT INTO marathon.face_enrollment_clearances
    (organization_id, event_id, registration_id, face_enrollment_id, reason, cleared_by_user_id)
  SELECT f.organization_id, f.event_id, f.registration_id, f.id, p_reason, p_actor
  FROM marathon.face_enrollments f
  WHERE f.organization_id = o AND f.event_id = p_event AND f.registration_id = p_registration
    AND f.status IN ('revoked', 'deletion_pending', 'deleted')
    AND NOT EXISTS (SELECT 1 FROM marathon.face_enrollment_clearances c
      WHERE (c.organization_id, c.event_id, c.face_enrollment_id)
          = (f.organization_id, f.event_id, f.id));
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END; $fn$;

DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_face_settings;
  ALTER FUNCTION marathon.record_face_enrollment_clearances(uuid, uuid, uuid, text)
    OWNER TO marathon_face_settings;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_face_settings;
END; $ownership$;
REVOKE ALL ON FUNCTION marathon.record_face_enrollment_clearances(uuid, uuid, uuid, text)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.record_face_enrollment_clearances(uuid, uuid, uuid, text)
  TO marathon_app_role;
