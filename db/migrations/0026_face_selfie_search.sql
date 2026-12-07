-- 0026 P4-003 step 2: consents, selfie enrollment and face search. Forward only,
-- additive; frozen v0.2 and earlier migrations are unchanged. Owner decisions
-- (nabilazahraa, 7 Dec 2026): identity is the roster email (participant sessions come
-- only from the emailed code); one enrolled face per registration, replaced only by
-- staff; every search is recorded before the provider call; strong matches are shown at
-- once with no staff review and weak matches are never stored; the threshold is a
-- setting, recorded on each search, and this database refuses evidence below it.
-- Migration number 0026 assigned by the owner (nabilazahraa, 7 Dec 2026).

DO $role$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_face_search') THEN
    CREATE ROLE marathon_face_search NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_face_search' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_face_search'::regrole OR
      (m.roleid='marathon_face_search'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe face search authority'; END IF;
END; $role$;

-- The threshold each search used, and how many strong matches it stored.
ALTER TABLE marathon.face_search_requests
  ADD COLUMN match_threshold numeric(5,2)
    CHECK (match_threshold IS NULL OR match_threshold BETWEEN 50 AND 100),
  ADD COLUMN result_count integer CHECK (result_count IS NULL OR result_count >= 0),
  ADD CONSTRAINT face_search_threshold_recorded
    CHECK (status NOT IN ('processing','completed') OR match_threshold IS NOT NULL);

-- API rights narrowed to the columns its routes and the v0.2 withdrawal and
-- inactive-registration triggers (which run with the caller's rights) write.
REVOKE INSERT ON marathon.participant_consent_events FROM marathon_app_role;
GRANT INSERT (organization_id, event_id, registration_id, consent_kind, action, policy_version)
  ON marathon.participant_consent_events TO marathon_app_role;
REVOKE INSERT, UPDATE ON marathon.face_enrollments FROM marathon_app_role;
GRANT INSERT (id, organization_id, event_id, registration_id, consent_event_id, binding_method,
  status, source_image_deleted_at, retention_until) ON marathon.face_enrollments
  TO marathon_app_role;
GRANT UPDATE (status, provider_face_reference, revoked_at, provider_deletion_requested_at)
  ON marathon.face_enrollments TO marathon_app_role;
REVOKE INSERT, UPDATE ON marathon.face_search_requests FROM marathon_app_role;
GRANT INSERT (id, organization_id, event_id, registration_id, participant_session_id,
  face_enrollment_id, consent_event_id, status, match_threshold)
  ON marathon.face_search_requests TO marathon_app_role;
GRANT UPDATE (status, processed_at, result_count) ON marathon.face_search_requests
  TO marathon_app_role;

-- The API holds the event face lock in shared mode around its provider calls, so a
-- retention deletion request (exclusive) cannot interleave with an enrollment or search.
GRANT EXECUTE ON FUNCTION marathon.face_event_lock_key(uuid, uuid) TO marathon_app_role;

-- Enrollment lifecycle: forward only. The provider reference is set once, while a
-- pending enrollment becomes active; deletion bookkeeping is never rewound.
CREATE FUNCTION marathon.guard_face_enrollment_lifecycle() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'pending' OR NEW.provider_face_reference IS NOT NULL
      OR NEW.revoked_at IS NOT NULL OR NEW.provider_deletion_requested_at IS NOT NULL
      OR NEW.provider_deleted_at IS NOT NULL THEN
      RAISE EXCEPTION 'face enrollment must start pending' USING ERRCODE = '22023';
    END IF;
    RETURN NEW;
  END IF;
  IF ROW(NEW.id, NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.consent_event_id,
      NEW.binding_method, NEW.created_at, NEW.source_image_deleted_at, NEW.retention_until)
    IS DISTINCT FROM ROW(OLD.id, OLD.organization_id, OLD.event_id, OLD.registration_id,
      OLD.consent_event_id, OLD.binding_method, OLD.created_at, OLD.source_image_deleted_at,
      OLD.retention_until)
    OR (OLD.provider_face_reference IS NOT NULL
      AND NEW.provider_face_reference IS DISTINCT FROM OLD.provider_face_reference)
    OR (NEW.provider_face_reference IS NOT NULL AND OLD.provider_face_reference IS NULL
      AND NOT (OLD.status = 'pending' AND NEW.status = 'active'))
    OR (OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at)
    OR (OLD.provider_deletion_requested_at IS NOT NULL
      AND NEW.provider_deletion_requested_at IS DISTINCT FROM OLD.provider_deletion_requested_at)
    OR (OLD.provider_deleted_at IS NOT NULL
      AND NEW.provider_deleted_at IS DISTINCT FROM OLD.provider_deleted_at)
    OR (NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'pending' AND NEW.status IN ('active','failed','revoked','deletion_pending'))
      OR (OLD.status = 'active' AND NEW.status IN ('revoked','deletion_pending'))
      OR (OLD.status = 'deletion_pending' AND NEW.status = 'deleted')))
    -- An indexed face can only leave service through deletion_pending, which the
    -- retention sweep finds; revoked is only for rows that never held a provider face.
    OR (NEW.status = 'revoked' AND NEW.provider_face_reference IS NOT NULL)
    OR (NEW.status = 'deletion_pending' AND NEW.provider_deletion_requested_at IS NULL)
    OR (NEW.provider_deletion_requested_at IS NOT NULL
      AND NEW.status NOT IN ('deletion_pending','deleted'))
  THEN
    RAISE EXCEPTION 'face enrollment change not allowed' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER face_enrollment_lifecycle_guard
  BEFORE INSERT OR UPDATE ON marathon.face_enrollments
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_face_enrollment_lifecycle();
REVOKE ALL ON FUNCTION marathon.guard_face_enrollment_lifecycle() FROM PUBLIC;

-- Search lifecycle: forward only; a finished request is immutable.
CREATE FUNCTION marathon.guard_face_search_lifecycle() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'authorized' OR NEW.processed_at IS NOT NULL
      OR NEW.result_count IS NOT NULL OR NEW.query_object_key IS NOT NULL THEN
      RAISE EXCEPTION 'face search must start authorized' USING ERRCODE = '22023';
    END IF;
    RETURN NEW;
  END IF;
  IF ROW(NEW.id, NEW.organization_id, NEW.event_id, NEW.registration_id,
      NEW.participant_session_id, NEW.face_enrollment_id, NEW.consent_event_id,
      NEW.match_threshold, NEW.requested_at, NEW.query_object_key)
    IS DISTINCT FROM ROW(OLD.id, OLD.organization_id, OLD.event_id, OLD.registration_id,
      OLD.participant_session_id, OLD.face_enrollment_id, OLD.consent_event_id,
      OLD.match_threshold, OLD.requested_at, OLD.query_object_key)
    OR OLD.status IN ('completed','rejected','failed')
    OR (NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'authorized' AND NEW.status IN ('processing','rejected','failed'))
      OR (OLD.status = 'processing' AND NEW.status IN ('completed','rejected','failed'))))
    OR (NEW.result_count IS NOT NULL AND NEW.status <> 'completed')
  THEN
    RAISE EXCEPTION 'face search change not allowed' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER face_search_lifecycle_guard
  BEFORE INSERT OR UPDATE ON marathon.face_search_requests
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_face_search_lifecycle();
REVOKE ALL ON FUNCTION marathon.guard_face_search_lifecycle() FROM PUBLIC;

-- Strong face matches enter the P3 evidence path (photo_match_evidence, judged by
-- marathon.photo_purchasable) only through this definer, for a processing search of the
-- caller's organization, a recorded face of that event and photo, at or above the
-- threshold the search recorded. The API cannot call contribute_photo_match itself.
GRANT USAGE ON SCHEMA marathon TO marathon_face_search;
GRANT SELECT (id, organization_id, event_id, registration_id, face_enrollment_id, status,
  match_threshold) ON marathon.face_search_requests TO marathon_face_search;
GRANT SELECT (id, organization_id, event_id, photo_id, provider_face_reference,
  provider_deletion_requested_at, provider_deleted_at) ON marathon.detected_faces
  TO marathon_face_search;
GRANT SELECT (organization_id, event_id, id) ON marathon.photos TO marathon_face_search;
GRANT SELECT (organization_id, event_id, photo_id) ON marathon.photo_deletions
  TO marathon_face_search;
GRANT EXECUTE ON FUNCTION marathon.contribute_photo_match(uuid, uuid, uuid, text, uuid, uuid,
  uuid, numeric) TO marathon_face_search;

CREATE FUNCTION marathon.contribute_face_search_match(p_request uuid, p_face uuid,
    p_similarity numeric) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  r record; f record;
BEGIN
  IF o IS NULL OR p_request IS NULL OR p_face IS NULL OR p_similarity IS NULL
    OR p_similarity < 0 OR p_similarity > 100 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  SELECT q.event_id, q.registration_id, q.face_enrollment_id, q.match_threshold INTO r
  FROM marathon.face_search_requests q
  WHERE q.organization_id = o AND q.id = p_request AND q.status = 'processing';
  IF NOT FOUND OR r.match_threshold IS NULL OR p_similarity < r.match_threshold THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  SELECT d.photo_id INTO f FROM marathon.detected_faces d
  JOIN marathon.photos p ON (p.organization_id, p.event_id, p.id)
    = (d.organization_id, d.event_id, d.photo_id)
  WHERE d.organization_id = o AND d.event_id = r.event_id AND d.id = p_face
    AND d.provider_face_reference IS NOT NULL
    AND d.provider_deletion_requested_at IS NULL AND d.provider_deleted_at IS NULL
    AND NOT EXISTS (SELECT 1 FROM marathon.photo_deletions x
      WHERE (x.organization_id, x.event_id, x.photo_id) = (d.organization_id, d.event_id, d.photo_id));
  IF NOT FOUND THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN marathon.contribute_photo_match(r.event_id, f.photo_id, r.registration_id, 'face',
    NULL, p_face, r.face_enrollment_id, round(p_similarity, 2));
END; $fn$;

-- Withdrawal and collection deletion: the worker removes enrolled faces from the
-- provider and records deletion only on the provider's confirmation. It holds no rights
-- on enrollments; these definers read and mark only what deletion needs.
GRANT SELECT (id, organization_id, event_id, registration_id, consent_event_id, status,
  provider_face_reference, revoked_at, provider_deletion_requested_at, provider_deleted_at)
  ON marathon.face_enrollments TO marathon_face_retention;
GRANT UPDATE (status, revoked_at, provider_deletion_requested_at, provider_deleted_at)
  ON marathon.face_enrollments TO marathon_face_retention;
-- validate_face_enrollment (v0.2, caller's rights) reads the referenced grant.
GRANT SELECT (id, organization_id, event_id, registration_id, consent_kind, action)
  ON marathon.participant_consent_events TO marathon_face_retention;
GRANT SELECT (organization_id, event_id, registration_id, status, requested_at)
  ON marathon.face_search_requests TO marathon_face_retention;
GRANT UPDATE (status, processed_at) ON marathon.face_search_requests
  TO marathon_face_retention;
CREATE POLICY face_retention_enrollment_scopes ON marathon.face_enrollments FOR SELECT
  TO marathon_face_retention USING (true);

CREATE OR REPLACE FUNCTION marathon.list_face_retention_scopes(p_limit integer)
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
            AND f.provider_deletion_requested_at IS NOT NULL AND f.provider_deleted_at IS NULL)
        OR EXISTS (SELECT 1 FROM marathon.face_enrollments e
          WHERE (e.organization_id, e.event_id) = (a.organization_id, a.event_id)
            AND e.provider_face_reference IS NOT NULL
            AND e.provider_deletion_requested_at IS NOT NULL AND e.provider_deleted_at IS NULL))
    ORDER BY random()
    LIMIT p_limit;
END; $fn$;

CREATE OR REPLACE FUNCTION marathon.request_face_data_deletion(p_event uuid) RETURNS boolean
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
  UPDATE marathon.face_search_requests SET status = 'rejected',
    processed_at = GREATEST(clock_timestamp(), requested_at)
  WHERE organization_id = o AND event_id = p_event AND status IN ('authorized','processing');
  UPDATE marathon.face_enrollments SET
    status = CASE WHEN provider_face_reference IS NULL THEN 'revoked' ELSE 'deletion_pending' END,
    revoked_at = COALESCE(revoked_at, clock_timestamp()),
    provider_deletion_requested_at = CASE WHEN provider_face_reference IS NULL
      THEN provider_deletion_requested_at
      ELSE COALESCE(provider_deletion_requested_at, clock_timestamp()) END
  WHERE organization_id = o AND event_id = p_event AND status IN ('pending','active');
  RETURN true;
END; $fn$;

CREATE OR REPLACE FUNCTION marathon.confirm_face_collection_deleted(p_event uuid) RETURNS integer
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
  -- Every enrolled face lived in the deleted collection.
  UPDATE marathon.face_enrollments SET status = 'deleted',
    provider_deleted_at = clock_timestamp()
  WHERE organization_id = o AND event_id = p_event AND status = 'deletion_pending'
    AND provider_deleted_at IS NULL;
  RETURN n;
END; $fn$;

-- Enrolled faces whose deletion was requested (withdrawal, inactive registration), in
-- the caller's organization and event.
CREATE FUNCTION marathon.pending_face_enrollment_deletions(p_event uuid, p_limit integer)
RETURNS TABLE(enrollment_id uuid, provider_face_reference text) LANGUAGE plpgsql
SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
BEGIN
  IF o IS NULL OR p_event IS NULL OR p_limit IS NULL OR p_limit < 1 OR p_limit > 1000 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY SELECT e.id, e.provider_face_reference FROM marathon.face_enrollments e
    WHERE e.organization_id = o AND e.event_id = p_event AND e.status = 'deletion_pending'
      AND e.provider_face_reference IS NOT NULL AND e.provider_deleted_at IS NULL
    ORDER BY e.provider_deletion_requested_at, e.id LIMIT p_limit;
END; $fn$;

-- Called only with ids whose provider deletion was confirmed. Returns how many changed.
CREATE FUNCTION marathon.confirm_face_enrollment_deleted(p_event uuid, p_ids uuid[])
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  n integer;
BEGIN
  IF o IS NULL OR p_event IS NULL OR p_ids IS NULL OR cardinality(p_ids) > 1000 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  UPDATE marathon.face_enrollments SET status = 'deleted',
    provider_deleted_at = clock_timestamp()
  WHERE organization_id = o AND event_id = p_event AND id = ANY(p_ids)
    AND status = 'deletion_pending' AND provider_deleted_at IS NULL;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END; $fn$;

DO $ownership$ DECLARE f text; BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_face_retention, marathon_face_search;
  FOREACH f IN ARRAY ARRAY['pending_face_enrollment_deletions(uuid,integer)',
    'confirm_face_enrollment_deleted(uuid,uuid[])'] LOOP
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_face_retention';
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO marathon_worker_role';
  END LOOP;
  ALTER FUNCTION marathon.contribute_face_search_match(uuid, uuid, numeric)
    OWNER TO marathon_face_search;
  REVOKE ALL ON FUNCTION marathon.contribute_face_search_match(uuid, uuid, numeric) FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION marathon.contribute_face_search_match(uuid, uuid, numeric)
    TO marathon_app_role;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_face_retention, marathon_face_search;
END; $ownership$;
