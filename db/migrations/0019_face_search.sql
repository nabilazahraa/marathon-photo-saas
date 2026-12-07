-- 0019 P4-003 selfie face search with consent. Forward only, additive; frozen v0.2 and
-- migrations 0001-0018, 0020 and 0021 are unchanged. Owner decisions (nabilazahraa, 7 Dec 2026,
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
--   * The worker keeps no write right on event_ai_configs (the P3-015 boundary). Two
--     definer functions, scoped to the caller's own organization, switch face
--     features off when the event is due and record a provider-confirmed collection
--     deletion. A guard stops the worker rewinding per-face deletion bookkeeping.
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

-- The worker may not rewind per-face deletion bookkeeping: requested and confirmed stay set.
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
REVOKE ALL ON FUNCTION marathon.guard_event_face_attestation(),
  marathon.guard_worker_face_deletion() FROM PUBLIC;

-- One advisory lock per event serializes indexing results with a deletion request.
CREATE FUNCTION marathon.face_event_lock_key(p_organization uuid, p_event uuid) RETURNS bigint
LANGUAGE sql IMMUTABLE STRICT SET search_path = pg_catalog, pg_temp AS $fn$
  SELECT hashtextextended('marathon.face:' || p_organization::text || ':' || p_event::text, 0)
$fn$;
REVOKE ALL ON FUNCTION marathon.face_event_lock_key(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.face_event_lock_key(uuid, uuid)
  TO marathon_worker_role, marathon_face_retention;

-- Database backstop for the attestation and deadline (review F1): for a real-provider
-- event, a face job may not start and an indexed face may not be recorded unless the
-- event is attested and not due. The v0.2 guard still checks the enabled flag.
CREATE FUNCTION marathon.guard_attested_face_index() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE required boolean := false; allowed boolean;
BEGIN
  IF TG_TABLE_NAME = 'detected_faces' THEN
    required := NEW.provider_face_reference IS NOT NULL;
  ELSIF TG_TABLE_NAME = 'photo_processing_jobs' THEN
    required := NEW.job_kind = 'face_index' AND NEW.status = 'running';
  END IF;
  -- Return before touching event_ai_configs: definers that insert other job kinds
  -- (bib re-matching) do not hold SELECT on it, and that check is not short-circuited.
  IF NOT required THEN
    RETURN NEW;
  END IF;
  IF EXISTS (SELECT 1 FROM marathon.event_ai_configs a
      WHERE a.organization_id = NEW.organization_id AND a.event_id = NEW.event_id
        AND a.provider = 'aws_rekognition') THEN
    SELECT s.attested AND NOT s.due INTO allowed
    FROM marathon.event_face_data_state(NEW.organization_id, NEW.event_id) s;
    IF NOT COALESCE(allowed, false) THEN
      RAISE EXCEPTION 'event face indexing is not attested' USING ERRCODE = '42501';
    END IF;
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER attested_face_index_job_guard
  BEFORE INSERT OR UPDATE OF job_kind, status, organization_id, event_id, photo_id
  ON marathon.photo_processing_jobs
  FOR EACH ROW WHEN (NEW.job_kind = 'face_index' AND NEW.status = 'running')
  EXECUTE FUNCTION marathon.guard_attested_face_index();
CREATE TRIGGER attested_detected_face_guard
  BEFORE INSERT OR UPDATE OF provider_face_reference, organization_id, event_id, photo_id
  ON marathon.detected_faces
  FOR EACH ROW WHEN (NEW.provider_face_reference IS NOT NULL)
  EXECUTE FUNCTION marathon.guard_attested_face_index();
REVOKE ALL ON FUNCTION marathon.guard_attested_face_index() FROM PUBLIC;

-- Review F6: the API never writes detected faces; drop the v0.2 table-wide rights so
-- it cannot rewrite face references or deletion bookkeeping.
REVOKE INSERT, UPDATE ON marathon.detected_faces FROM marathon_app_role;

-- Definer authority for the scheduled sweep: identifiers of due events across tenants.
GRANT USAGE ON SCHEMA marathon TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, provider, face_collection_reference,
  face_retention_until, collection_deletion_requested_at, collection_deleted_at)
  ON marathon.event_ai_configs TO marathon_face_retention;
GRANT SELECT (id, organization_id, starts_at, status) ON marathon.events
  TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, attested_at, revoked_at)
  ON marathon.event_face_attestations TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, provider_deletion_requested_at, provider_deleted_at),
  UPDATE (provider_deletion_requested_at, provider_deleted_at)
  ON marathon.detected_faces TO marathon_face_retention;
GRANT UPDATE (face_indexing_enabled, face_search_enabled, collection_deletion_requested_at,
  collection_deleted_at, updated_at) ON marathon.event_ai_configs TO marathon_face_retention;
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
    WHERE a.provider = 'aws_rekognition'
      AND a.face_collection_reference = 'marathon-' || replace(a.organization_id::text, '-', '')
        || '-' || replace(a.event_id::text, '-', '')
      AND a.collection_deleted_at IS NULL
      AND (s.due OR a.collection_deletion_requested_at IS NOT NULL
        OR EXISTS (SELECT 1 FROM marathon.detected_faces f
          WHERE (f.organization_id, f.event_id) = (a.organization_id, a.event_id)
            AND f.provider_deletion_requested_at IS NOT NULL AND f.provider_deleted_at IS NULL))
    -- Random order: a scope that keeps failing cannot starve the others.
    ORDER BY random()
    LIMIT p_limit;
END; $fn$;

-- Due event in the caller's organization: switch indexing and search off and request
-- deletion of the collection and every face. Returns whether deletion is requested.
-- Updates pass the ordinary tenant policy: only the transaction's organization.
CREATE FUNCTION marathon.request_face_data_deletion(p_event uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  requested timestamptz; is_due boolean;
BEGIN
  IF o IS NULL OR p_event IS NULL THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  PERFORM pg_advisory_xact_lock(marathon.face_event_lock_key(o, p_event));
  SELECT a.collection_deletion_requested_at INTO requested FROM marathon.event_ai_configs a
  WHERE a.organization_id = o AND a.event_id = p_event AND a.provider = 'aws_rekognition'
    AND a.collection_deleted_at IS NULL
  FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  IF requested IS NOT NULL THEN RETURN true; END IF;
  SELECT s.due INTO is_due FROM marathon.event_face_data_state(o, p_event) s;
  IF NOT COALESCE(is_due, false) THEN RETURN false; END IF;
  UPDATE marathon.event_ai_configs SET face_search_enabled = false,
    face_indexing_enabled = false, collection_deletion_requested_at = clock_timestamp(),
    updated_at = clock_timestamp()
  WHERE organization_id = o AND event_id = p_event;
  UPDATE marathon.detected_faces SET provider_deletion_requested_at = clock_timestamp()
  WHERE organization_id = o AND event_id = p_event AND provider_deletion_requested_at IS NULL;
  RETURN true;
END; $fn$;

-- Called only after the provider confirmed the collection is gone (or absent).
-- Returns the number of faces newly recorded as deleted; NULL when nothing was pending.
CREATE FUNCTION marathon.confirm_face_collection_deleted(p_event uuid) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  n integer;
BEGIN
  IF o IS NULL OR p_event IS NULL THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  PERFORM pg_advisory_xact_lock(marathon.face_event_lock_key(o, p_event));
  UPDATE marathon.event_ai_configs SET face_indexing_enabled = false,
    face_search_enabled = false, collection_deleted_at = clock_timestamp(),
    updated_at = clock_timestamp()
  WHERE organization_id = o AND event_id = p_event AND provider = 'aws_rekognition'
    AND collection_deletion_requested_at IS NOT NULL AND collection_deleted_at IS NULL;
  IF NOT FOUND THEN RETURN NULL; END IF;
  UPDATE marathon.detected_faces SET provider_deleted_at = clock_timestamp(),
    provider_deletion_requested_at = COALESCE(provider_deletion_requested_at, clock_timestamp())
  WHERE organization_id = o AND event_id = p_event AND provider_deleted_at IS NULL;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END; $fn$;

DO $ownership$ DECLARE f text; BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_face_retention;
  FOREACH f IN ARRAY ARRAY['list_face_retention_scopes(integer)',
    'request_face_data_deletion(uuid)', 'confirm_face_collection_deleted(uuid)'] LOOP
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_face_retention';
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO marathon_worker_role';
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_face_retention;
END; $ownership$;
