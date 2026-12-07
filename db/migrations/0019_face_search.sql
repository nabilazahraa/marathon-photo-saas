-- 0019 P4-003 selfie face search with consent. Forward only, additive; frozen v0.2 and
-- migrations 0001-0018 are unchanged. Owner decisions (nabilazahraa, 7 Dec 2026,
-- biometric_policy and retention_deletion): event face data is deleted at gallery close
-- or 90 days after the event, whichever is first; face indexing for an event runs only
-- after the organizer's attestation for that event is recorded.
--
-- Step 1, event photo face indexing:
--   * event_face_attestations records the organizer's attestation per event. No role
--     can write it yet: P4-004 adds the organizer path and its grant, so on hosted
--     stacks indexing stays off with no route to turn it on.
--   * event_face_data_state() is the one definition of an event's face-data deadline
--     (gallery close = event archived; otherwise the earlier of face_retention_until
--     and 90 days after the event start, or after the first attestation when the
--     event has no start time). A revoked attestation with no active one is also due.
--   * The worker may only switch face features off and record deletion progress; a
--     guard refuses any worker change that enables a feature or rewinds deletion.
--   * A NOLOGIN definer lists due (organization, event) pairs for the scheduled
--     retention sweep, which then works per tenant under the worker's own RLS.

DO $role$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_face_retention') THEN
    CREATE ROLE marathon_face_retention NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_face_retention' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_face_retention'::regrole OR
      (m.roleid='marathon_face_retention'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe face retention authority'; END IF;
END; $role$;

CREATE TABLE marathon.event_face_attestations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  attested_by_user_id uuid NOT NULL REFERENCES marathon.app_users(id),
  attestation_version text NOT NULL CHECK (attestation_version ~ '^[A-Za-z0-9._-]{1,64}$'),
  attested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  revoked_by_user_id uuid REFERENCES marathon.app_users(id),
  revoked_at timestamptz,
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id) REFERENCES marathon.events(organization_id, id),
  CHECK ((revoked_at IS NULL) = (revoked_by_user_id IS NULL)),
  CHECK (revoked_at IS NULL OR revoked_at >= attested_at)
);
CREATE UNIQUE INDEX event_face_attestations_one_active
  ON marathon.event_face_attestations (organization_id, event_id) WHERE revoked_at IS NULL;
ALTER TABLE marathon.event_face_attestations ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.event_face_attestations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.event_face_attestations
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);

-- An attestation is never edited; it can only be revoked, once.
CREATE FUNCTION marathon.guard_event_face_attestation() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF (NEW.id, NEW.organization_id, NEW.event_id, NEW.attested_by_user_id,
      NEW.attestation_version, NEW.attested_at) IS DISTINCT FROM (OLD.id, OLD.organization_id,
      OLD.event_id, OLD.attested_by_user_id, OLD.attestation_version, OLD.attested_at)
    OR OLD.revoked_at IS NOT NULL THEN
    RAISE EXCEPTION 'face attestation is immutable' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER guard_event_face_attestation BEFORE UPDATE ON marathon.event_face_attestations
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_event_face_attestation();

REVOKE ALL ON marathon.event_face_attestations FROM PUBLIC, marathon_app_role,
  marathon_identity_role, marathon_public_role, marathon_worker_role;
GRANT SELECT ON marathon.event_face_attestations TO marathon_app_role, marathon_worker_role;

-- One definition of the event face-data deadline. Invoker rights: callers see only
-- what their own RLS shows them.
CREATE FUNCTION marathon.event_face_data_state(p_organization uuid, p_event uuid)
RETURNS TABLE(attested boolean, delete_after timestamptz, due boolean)
LANGUAGE sql STABLE SET search_path = pg_catalog, marathon, pg_temp AS $fn$
  WITH x AS (
    SELECT e.status, t.active, t.first_attested,
      LEAST(a.face_retention_until,
        COALESCE(e.starts_at, t.first_attested) + interval '90 days') AS delete_after
    FROM marathon.events e
    JOIN marathon.event_ai_configs a
      ON (a.organization_id, a.event_id) = (e.organization_id, e.id)
    CROSS JOIN LATERAL (
      SELECT COALESCE(bool_or(f.revoked_at IS NULL), false) AS active,
        min(f.attested_at) AS first_attested
      FROM marathon.event_face_attestations f
      WHERE (f.organization_id, f.event_id) = (e.organization_id, e.id)) t
    WHERE e.organization_id = p_organization AND e.id = p_event)
  SELECT x.active, x.delete_after,
    x.status = 'archived'
      OR (x.first_attested IS NOT NULL AND NOT x.active)
      OR (x.delete_after IS NOT NULL AND clock_timestamp() >= x.delete_after)
  FROM x
$fn$;
REVOKE ALL ON FUNCTION marathon.event_face_data_state(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.event_face_data_state(uuid, uuid)
  TO marathon_worker_role, marathon_app_role, marathon_face_retention;

-- The worker switches face features off and records deletion progress, nothing more.
GRANT UPDATE (face_indexing_enabled, face_search_enabled, collection_deletion_requested_at,
  collection_deleted_at, updated_at) ON marathon.event_ai_configs TO marathon_worker_role;
CREATE FUNCTION marathon.guard_worker_face_config() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF EXISTS (SELECT FROM pg_roles r WHERE r.rolname = current_user AND NOT r.rolsuper)
    AND pg_has_role(current_user, 'marathon_worker_role', 'USAGE')
    AND ((NEW.face_indexing_enabled AND NOT OLD.face_indexing_enabled)
      OR (NEW.face_search_enabled AND NOT OLD.face_search_enabled)
      OR (OLD.collection_deletion_requested_at IS NOT NULL AND
          NEW.collection_deletion_requested_at IS DISTINCT FROM OLD.collection_deletion_requested_at)
      OR (OLD.collection_deleted_at IS NOT NULL AND
          NEW.collection_deleted_at IS DISTINCT FROM OLD.collection_deleted_at)) THEN
    RAISE EXCEPTION 'worker may only disable face features' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER guard_worker_face_config BEFORE UPDATE ON marathon.event_ai_configs
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_worker_face_config();
-- Same rule for per-face deletion bookkeeping: requested and confirmed never rewind.
CREATE FUNCTION marathon.guard_worker_face_deletion() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF EXISTS (SELECT FROM pg_roles r WHERE r.rolname = current_user AND NOT r.rolsuper)
    AND pg_has_role(current_user, 'marathon_worker_role', 'USAGE')
    AND ((OLD.provider_deletion_requested_at IS NOT NULL AND
          NEW.provider_deletion_requested_at IS DISTINCT FROM OLD.provider_deletion_requested_at)
      OR (OLD.provider_deleted_at IS NOT NULL AND
          NEW.provider_deleted_at IS DISTINCT FROM OLD.provider_deleted_at)) THEN
    RAISE EXCEPTION 'face deletion is irreversible' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER guard_worker_face_deletion BEFORE UPDATE ON marathon.detected_faces
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_worker_face_deletion();
REVOKE ALL ON FUNCTION marathon.guard_event_face_attestation(), marathon.guard_worker_face_config(),
  marathon.guard_worker_face_deletion() FROM PUBLIC;

-- Definer authority for the scheduled sweep: identifiers of due events across tenants.
GRANT USAGE ON SCHEMA marathon TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, provider, face_collection_reference,
  face_retention_until, collection_deletion_requested_at, collection_deleted_at)
  ON marathon.event_ai_configs TO marathon_face_retention;
GRANT SELECT (id, organization_id, starts_at, status) ON marathon.events
  TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, attested_at, revoked_at)
  ON marathon.event_face_attestations TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, provider_deletion_requested_at, provider_deleted_at)
  ON marathon.detected_faces TO marathon_face_retention;
CREATE POLICY face_retention_scopes ON marathon.event_ai_configs FOR SELECT
  TO marathon_face_retention USING (true);
CREATE POLICY face_retention_scopes ON marathon.events FOR SELECT
  TO marathon_face_retention USING (true);
CREATE POLICY face_retention_scopes ON marathon.event_face_attestations FOR SELECT
  TO marathon_face_retention USING (true);
CREATE POLICY face_retention_scopes ON marathon.detected_faces FOR SELECT
  TO marathon_face_retention USING (true);

CREATE FUNCTION marathon.list_face_retention_scopes(p_limit integer)
RETURNS TABLE(organization_id uuid, event_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '22023';
  END IF;
  RETURN QUERY
    SELECT a.organization_id, a.event_id FROM marathon.event_ai_configs a
    CROSS JOIN LATERAL marathon.event_face_data_state(a.organization_id, a.event_id) s
    WHERE a.provider = 'aws_rekognition' AND a.face_collection_reference IS NOT NULL
      AND a.collection_deleted_at IS NULL
      AND (s.due OR a.collection_deletion_requested_at IS NOT NULL
        OR EXISTS (SELECT 1 FROM marathon.detected_faces f
          WHERE (f.organization_id, f.event_id) = (a.organization_id, a.event_id)
            AND f.provider_deletion_requested_at IS NOT NULL AND f.provider_deleted_at IS NULL))
    ORDER BY a.organization_id, a.event_id
    LIMIT p_limit;
END; $fn$;

DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_face_retention;
  ALTER FUNCTION marathon.list_face_retention_scopes(integer) OWNER TO marathon_face_retention;
  REVOKE ALL ON FUNCTION marathon.list_face_retention_scopes(integer) FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION marathon.list_face_retention_scopes(integer) TO marathon_worker_role;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_face_retention;
END; $ownership$;
