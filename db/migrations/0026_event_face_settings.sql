-- 0026 P4-004 part 2: organizer face settings with the recorded attestation. Forward only;
-- frozen v0.2 and migrations 0001-0022 are unchanged.
--
-- 0019 created event_face_attestations with no writer and 0016 removed the API's writes on
-- event_ai_configs ("enablement needs a reviewed migration"). This migration is that
-- review: one SECURITY DEFINER function, owned by a dedicated NOLOGIN role, is the only
-- way to record or revoke an attestation and to switch an event's face indexing and
-- selfie search on or off. The API calls it after its own owner/admin check for the
-- event; the function works only in the transaction's organization (tenant policies
-- apply to its owner too) and only on the real provider.
--
-- Rules (owner decisions, nabilazahraa, 7 Dec 2026, biometric_policy and
-- retention_deletion; P4-004 part 2):
--   * Turning indexing on records the organizer's attestation (user and wording version)
--     when none is active. Search needs indexing.
--   * Turning everything off revokes the attestation. Under 0019 a revoked attestation
--     with no active one makes the event's face data due, so the retention sweep deletes
--     it. Turning on again after that is refused: one attestation per event.
--   * An archived event (gallery closed), a due event, or an event whose collection
--     deletion has been requested cannot be turned on.
--   * Synthetic P3-015 configurations, and real ones under any collection name other than
--     the canonical marathon-<org>-<event>, are never turned on here.
--   * The deadline cannot be extended: turning on caps face_retention_until at 90 days
--     after the event start as it is then (or after the first attestation when it has none), so a later
--     edit of the start date can only shorten it (0019 takes the earlier of the two).
--   * Lowering access (pausing search, turning off) is allowed in every state.
--   * The actor must hold an active owner or admin membership in the organization.

DO $role$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_face_settings') THEN
    CREATE ROLE marathon_face_settings NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_face_settings' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_face_settings'::regrole OR
      (m.roleid='marathon_face_settings'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe face settings authority'; END IF;
END; $role$;

-- Only what the function needs, all still under the ordinary tenant policies.
GRANT USAGE ON SCHEMA marathon TO marathon_face_settings;
GRANT SELECT (id, organization_id, status, starts_at) ON marathon.events
  TO marathon_face_settings;
GRANT SELECT, INSERT (organization_id, event_id, attested_by_user_id, attestation_version)
  ON marathon.event_face_attestations TO marathon_face_settings;
GRANT UPDATE (revoked_at, revoked_by_user_id) ON marathon.event_face_attestations
  TO marathon_face_settings;
GRANT SELECT, INSERT (organization_id, event_id, provider, face_collection_reference,
    face_indexing_enabled, face_search_enabled, face_retention_until, updated_at)
  ON marathon.event_ai_configs TO marathon_face_settings;
GRANT UPDATE (face_indexing_enabled, face_search_enabled, face_retention_until, updated_at)
  ON marathon.event_ai_configs TO marathon_face_settings;
GRANT SELECT (organization_id, user_id, role, status) ON marathon.organization_memberships
  TO marathon_face_settings;
GRANT EXECUTE ON FUNCTION marathon.face_event_lock_key(uuid, uuid),
  marathon.event_face_data_state(uuid, uuid) TO marathon_face_settings;

-- Reports what it did. Errors: 42501 no tenant context or actor not an active owner/admin,
-- P0002 unknown event, 23514 invalid arguments, 22023 not allowed in the event's state.
CREATE FUNCTION marathon.set_event_face_features(p_event uuid, p_actor uuid,
    p_indexing boolean, p_search boolean, p_attestation_version text,
    OUT changed boolean, OUT attested boolean, OUT revoked boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE o uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  event_status text; event_start timestamptz; cfg marathon.event_ai_configs%ROWTYPE;
  has_cfg boolean; active boolean; revoked_before boolean; is_due boolean;
  canonical text; cap timestamptz; first_attested timestamptz;
BEGIN
  changed := false; attested := false; revoked := false;
  IF o IS NULL OR p_actor IS NULL OR NOT EXISTS (
      SELECT 1 FROM marathon.organization_memberships m
      WHERE m.organization_id = o AND m.user_id = p_actor AND m.status = 'active'
        AND m.role IN ('owner', 'admin')) THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  IF p_event IS NULL OR p_indexing IS NULL OR p_search IS NULL
     OR (p_search AND NOT p_indexing) THEN
    RAISE EXCEPTION 'invalid face settings' USING ERRCODE = '23514';
  END IF;
  -- Serializes with indexing (shared) and the retention functions (exclusive).
  PERFORM pg_advisory_xact_lock(marathon.face_event_lock_key(o, p_event));
  SELECT e.status, e.starts_at INTO event_status, event_start FROM marathon.events e
  WHERE e.organization_id = o AND e.id = p_event;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'event not found' USING ERRCODE = 'P0002';
  END IF;
  SELECT * INTO cfg FROM marathon.event_ai_configs a
  WHERE a.organization_id = o AND a.event_id = p_event FOR UPDATE;
  has_cfg := FOUND;
  SELECT COALESCE(bool_or(f.revoked_at IS NULL), false),
         COALESCE(bool_or(f.revoked_at IS NOT NULL), false), min(f.attested_at)
    INTO active, revoked_before, first_attested
  FROM marathon.event_face_attestations f
  WHERE f.organization_id = o AND f.event_id = p_event;

  -- Lowering access is always allowed: turn everything off, or pause search only.
  IF NOT p_indexing OR (NOT p_search AND active AND has_cfg AND cfg.face_indexing_enabled) THEN
    IF NOT p_indexing AND active THEN
      UPDATE marathon.event_face_attestations SET revoked_at = clock_timestamp(),
        revoked_by_user_id = p_actor
      WHERE organization_id = o AND event_id = p_event AND revoked_at IS NULL;
      changed := true; revoked := true;
    END IF;
    IF has_cfg AND (cfg.face_search_enabled
                    OR (NOT p_indexing AND cfg.face_indexing_enabled)) THEN
      UPDATE marathon.event_ai_configs SET face_search_enabled = false,
        face_indexing_enabled = p_indexing AND face_indexing_enabled,
        updated_at = clock_timestamp()
      WHERE organization_id = o AND event_id = p_event;
      changed := true;
    END IF;
    RETURN;
  END IF;

  canonical := 'marathon-' || replace(o::text, '-', '') || '-' || replace(p_event::text, '-', '');
  IF event_status = 'archived'
     OR (has_cfg AND (cfg.provider <> 'aws_rekognition'
                      OR cfg.face_collection_reference IS DISTINCT FROM canonical
                         AND cfg.face_collection_reference IS NOT NULL
                      OR cfg.collection_deletion_requested_at IS NOT NULL
                      OR cfg.collection_deleted_at IS NOT NULL))
     OR (NOT active AND revoked_before) THEN
    RAISE EXCEPTION 'face settings not available' USING ERRCODE = '22023';
  END IF;
  IF NOT active THEN
    IF p_attestation_version IS NULL
       OR p_attestation_version !~ '^[A-Za-z0-9._-]{1,64}$' THEN
      RAISE EXCEPTION 'invalid face settings' USING ERRCODE = '23514';
    END IF;
    INSERT INTO marathon.event_face_attestations
      (organization_id, event_id, attested_by_user_id, attestation_version)
    VALUES (o, p_event, p_actor, p_attestation_version)
    RETURNING LEAST(attested_at, COALESCE(first_attested, attested_at)) INTO first_attested;
    changed := true; attested := true;
  END IF;
  -- Cap the deadline now, so a later start-date edit cannot extend it.
  cap := COALESCE(event_start, first_attested, clock_timestamp()) + interval '90 days';
  IF NOT has_cfg THEN
    INSERT INTO marathon.event_ai_configs (organization_id, event_id, provider,
      face_collection_reference, face_indexing_enabled, face_search_enabled,
      face_retention_until, updated_at)
    VALUES (o, p_event, 'aws_rekognition', canonical, true, p_search, cap, clock_timestamp());
    changed := true;
  ELSIF NOT cfg.face_indexing_enabled OR cfg.face_search_enabled IS DISTINCT FROM p_search
     OR cfg.face_retention_until IS NULL OR cfg.face_retention_until > cap THEN
    IF cfg.face_collection_reference IS NULL THEN
      RAISE EXCEPTION 'face settings not available' USING ERRCODE = '22023';
    END IF;
    UPDATE marathon.event_ai_configs SET face_indexing_enabled = true,
      face_search_enabled = p_search,
      face_retention_until = LEAST(COALESCE(face_retention_until, cap), cap),
      updated_at = clock_timestamp()
    WHERE organization_id = o AND event_id = p_event;
    changed := true;
  END IF;
  -- The deadline is checked with the configuration in place (0019's definition).
  SELECT s.due INTO is_due FROM marathon.event_face_data_state(o, p_event) s;
  IF COALESCE(is_due, true) THEN
    RAISE EXCEPTION 'face settings not available' USING ERRCODE = '22023';
  END IF;
END; $fn$;

DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_face_settings;
  ALTER FUNCTION marathon.set_event_face_features(uuid, uuid, boolean, boolean, text)
    OWNER TO marathon_face_settings;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_face_settings;
END; $ownership$;
REVOKE ALL ON FUNCTION marathon.set_event_face_features(uuid, uuid, boolean, boolean, text)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.set_event_face_features(uuid, uuid, boolean, boolean, text)
  TO marathon_app_role;
