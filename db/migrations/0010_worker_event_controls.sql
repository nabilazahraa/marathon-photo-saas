-- P3-003 / P3-001 #5, #9, #13. Forward only; frozen v0.2 is unchanged.
-- LOGINs and passwords are provisioned separately, never embedded in migrations.
DO $roles$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_worker_role'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members WHERE member='marathon_worker_role'::regrole)
  THEN RAISE EXCEPTION 'unsafe worker group'; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_event_controls') THEN
    CREATE ROLE marathon_event_controls NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_event_controls'
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_event_controls'::regrole OR
      (m.roleid='marathon_event_controls'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe event controls role'; END IF;
END;
$roles$;

REVOKE SELECT ON marathon.registrations FROM marathon_worker_role;
-- Revoke any pre-existing column grants as well, before granting the exact projection.
REVOKE SELECT (id, organization_id, event_id, bib_number, email_normalized, display_name,
  race_category, import_batch_id, status, created_at, updated_at)
  ON marathon.registrations FROM marathon_worker_role;
GRANT SELECT (id, event_id, bib_number, status) ON marathon.registrations TO marathon_worker_role;

-- These invoker triggers are reachable through existing worker INSERT/UPDATE
-- grants, even before the Lambda implementation exists. They must use the same
-- narrow registration projection. events.id is globally unique; registrations
-- RLS and the existing composite match FK preserve the organization boundary.
-- Retain all existing face-consent, evidence, correction and history behavior.
CREATE OR REPLACE FUNCTION marathon.validate_photo_match()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE bib TEXT;
  runner_bib TEXT;
  enrollment_ok BOOLEAN;
  search_grant_ok BOOLEAN;
BEGIN
  IF NEW.decision = 'approved' AND NEW.source_kind = 'bib' THEN
    SELECT COALESCE(corrected_bib_number, bib_candidate) INTO bib
      FROM marathon.detected_bibs WHERE id = NEW.detected_bib_id
        AND organization_id = NEW.organization_id AND event_id = NEW.event_id;
    SELECT bib_number INTO runner_bib FROM marathon.registrations
     WHERE id = NEW.registration_id AND event_id = NEW.event_id;
    IF bib IS DISTINCT FROM runner_bib THEN
      RAISE EXCEPTION 'approved bib match contradicts OCR/correction evidence';
    END IF;
  END IF;
  IF NEW.decision = 'approved' AND NEW.source_kind = 'face' THEN
    PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.registration_id);
    SELECT EXISTS (
      SELECT 1 FROM marathon.face_enrollments
      WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
        AND registration_id = NEW.registration_id AND id = NEW.face_enrollment_id
        AND status = 'active' AND revoked_at IS NULL
    ) INTO enrollment_ok;
    SELECT EXISTS (
      SELECT 1 FROM marathon.participant_consent_events c
      WHERE c.organization_id = NEW.organization_id AND c.event_id = NEW.event_id
        AND c.registration_id = NEW.registration_id AND c.consent_kind = 'face_search'
        AND c.action = 'granted'
        AND (c.expires_at IS NULL OR c.expires_at > now())
        AND c.consent_version = (
          SELECT max(consent_version) FROM marathon.participant_consent_events
          WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
            AND registration_id = NEW.registration_id AND consent_kind = 'face_search'
        )
    ) INTO search_grant_ok;
    IF NOT enrollment_ok OR NOT search_grant_ok THEN
      RAISE EXCEPTION 'approved face match requires active enrollment and face-search consent';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE OR REPLACE FUNCTION marathon.validate_bib_correction()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE runner_bib TEXT;
BEGIN
  IF NEW.corrected_bib_number IS DISTINCT FROM OLD.corrected_bib_number THEN
    IF EXISTS (
      SELECT 1 FROM marathon.photo_registration_matches m
      JOIN marathon.registrations r
        ON r.event_id = m.event_id AND r.id = m.registration_id
      WHERE m.organization_id = NEW.organization_id AND m.event_id = NEW.event_id
        AND m.detected_bib_id = NEW.id AND m.decision = 'approved'
        AND r.bib_number IS DISTINCT FROM COALESCE(NEW.corrected_bib_number,NEW.bib_candidate)
    ) THEN RAISE EXCEPTION 'correction contradicts approved bib matches; review first'; END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

-- Literal alphabet, never a regex. Length covers the entire bib including prefix.
-- No normalization or integer conversion: leading zeroes and case are significant.
CREATE TABLE marathon.event_bib_rules (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  allowed_characters text NOT NULL DEFAULT '0123456789'
    CHECK (length(allowed_characters) > 0 AND allowed_characters !~ '[[:space:][:cntrl:]]'),
  min_length integer NOT NULL DEFAULT 1 CHECK (min_length > 0),
  max_length integer NOT NULL DEFAULT 6 CHECK (max_length >= min_length),
  prefix text CHECK (prefix IS NULL OR (length(prefix) > 0 AND length(prefix) <= max_length
    AND translate(prefix, allowed_characters, '') = '')),
  PRIMARY KEY (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id) REFERENCES marathon.events(organization_id, id)
    ON DELETE CASCADE
);

CREATE TABLE marathon.event_upload_windows (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  is_open boolean NOT NULL DEFAULT false,
  changed_by_membership_id uuid,
  changed_at timestamptz,
  PRIMARY KEY (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id) REFERENCES marathon.events(organization_id, id)
    ON DELETE CASCADE,
  FOREIGN KEY (organization_id, changed_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  CHECK ((changed_by_membership_id IS NULL) = (changed_at IS NULL)),
  CHECK (NOT is_open OR changed_at IS NOT NULL)
);

ALTER TABLE marathon.event_bib_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.event_bib_rules FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.event_bib_rules
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
ALTER TABLE marathon.event_upload_windows ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.event_upload_windows FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.event_upload_windows
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
REVOKE ALL ON marathon.event_bib_rules, marathon.event_upload_windows FROM PUBLIC,
  marathon_app_role, marathon_worker_role, marathon_identity_role, marathon_public_role;
GRANT SELECT ON marathon.event_bib_rules TO marathon_app_role, marathon_worker_role;
GRANT SELECT ON marathon.event_upload_windows TO marathon_app_role;
-- Workers need state only; no staff identity projection.
GRANT SELECT (organization_id, event_id, is_open) ON marathon.event_upload_windows
  TO marathon_worker_role;
GRANT USAGE ON SCHEMA marathon TO marathon_event_controls;
GRANT SELECT, INSERT, UPDATE ON marathon.event_bib_rules, marathon.event_upload_windows
  TO marathon_event_controls;
GRANT SELECT (id, status), UPDATE (id) ON marathon.organizations TO marathon_event_controls;
GRANT SELECT (id, organization_id, user_id, role, status), UPDATE (id)
  ON marathon.organization_memberships TO marathon_event_controls;
GRANT SELECT (id, organization_id), UPDATE (id) ON marathon.events TO marathon_event_controls;
GRANT INSERT ON marathon.audit_events TO marathon_event_controls;
GRANT EXECUTE ON FUNCTION marathon.lock_mutation_identity(uuid) TO marathon_event_controls;

-- Existing events receive the same safe defaults as future events. Migration owner
-- must have its normal privileged migration context; service roles cannot backfill.
INSERT INTO marathon.event_bib_rules (organization_id, event_id)
  SELECT organization_id, id FROM marathon.events;
INSERT INTO marathon.event_upload_windows (organization_id, event_id)
  SELECT organization_id, id FROM marathon.events;

CREATE FUNCTION marathon.initialize_event_controls() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $function$
DECLARE v_context text := pg_catalog.current_setting('marathon.organization_id', true);
BEGIN
  -- AFTER INSERT: NEW has already passed events RLS (or an explicit privileged
  -- operator write). Derive the defaults' context from that stored row, allowing
  -- multi-tenant migration/operator INSERTs without broadening any RLS policy.
  PERFORM pg_catalog.set_config('marathon.organization_id', NEW.organization_id::text, true);
  INSERT INTO marathon.event_bib_rules (organization_id, event_id)
    VALUES (NEW.organization_id, NEW.id);
  INSERT INTO marathon.event_upload_windows (organization_id, event_id)
    VALUES (NEW.organization_id, NEW.id);
  PERFORM pg_catalog.set_config('marathon.organization_id', COALESCE(v_context, ''), true);
  RETURN NEW;
END;
$function$;
CREATE TRIGGER event_controls_defaults AFTER INSERT ON marathon.events
  FOR EACH ROW EXECUTE FUNCTION marathon.initialize_event_controls();

-- Private helper: redeem a fresh migration-0008 identity ticket in this transaction.
-- No actor ID/GUC is accepted. Authority locks survive until the caller commits.
CREATE FUNCTION marathon.lock_event_controls_actor(p_ticket uuid, p_event uuid)
RETURNS uuid LANGUAGE plpgsql SET search_path = pg_catalog, marathon, pg_temp AS $function$
DECLARE v_user uuid; v_org uuid; v_member uuid;
BEGIN
  v_user := marathon.lock_mutation_identity(p_ticket);
  v_org := NULLIF(pg_catalog.current_setting('marathon.organization_id', true), '')::uuid;
  PERFORM 1 FROM marathon.organizations WHERE id=v_org AND status='active' FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  SELECT id INTO v_member FROM marathon.organization_memberships
    WHERE organization_id=v_org AND user_id=v_user AND status='active'
      AND role IN ('owner','admin') FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  PERFORM 1 FROM marathon.events WHERE organization_id=v_org AND id=p_event FOR NO KEY UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  RETURN v_member;
END;
$function$;

CREATE FUNCTION marathon.set_event_upload_window(p_ticket uuid, p_event uuid, p_open boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $function$
DECLARE v_member uuid; v_org uuid; v_previous boolean; v_time timestamptz;
BEGIN
  v_member := marathon.lock_event_controls_actor(p_ticket, p_event);
  v_org := NULLIF(pg_catalog.current_setting('marathon.organization_id', true), '')::uuid;
  IF p_open IS NULL THEN RAISE EXCEPTION 'invalid window state' USING ERRCODE='22023'; END IF;
  SELECT is_open INTO STRICT v_previous FROM marathon.event_upload_windows
    WHERE organization_id=v_org AND event_id=p_event FOR UPDATE;
  -- Idempotent state requests preserve the last actual actor/time and audit count.
  IF v_previous = p_open THEN RETURN; END IF;
  v_time := pg_catalog.clock_timestamp();
  UPDATE marathon.event_upload_windows SET is_open=p_open,
    changed_by_membership_id=v_member, changed_at=v_time
    WHERE organization_id=v_org AND event_id=p_event;
  INSERT INTO marathon.audit_events
    (organization_id, actor_user_id, event_id, action, resource_type, resource_id,
      safe_metadata, occurred_at)
    SELECT v_org, user_id, p_event, 'event.upload_window_changed', 'event', p_event,
      pg_catalog.jsonb_build_object('is_open',p_open), v_time
    FROM marathon.organization_memberships WHERE organization_id=v_org AND id=v_member;
END;
$function$;

CREATE FUNCTION marathon.set_event_bib_rules(p_ticket uuid, p_event uuid,
  p_characters text, p_min integer, p_max integer, p_prefix text DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $function$
DECLARE v_member uuid; v_org uuid;
BEGIN
  v_member := marathon.lock_event_controls_actor(p_ticket, p_event);
  v_org := NULLIF(pg_catalog.current_setting('marathon.organization_id', true), '')::uuid;
  UPDATE marathon.event_bib_rules SET allowed_characters=p_characters,
    min_length=p_min, max_length=p_max, prefix=p_prefix
    WHERE organization_id=v_org AND event_id=p_event;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  -- Do not copy the alphabet/prefix or any roster data into audit metadata.
  INSERT INTO marathon.audit_events
    (organization_id, actor_user_id, event_id, action, resource_type, resource_id)
    SELECT v_org, user_id, p_event, 'event.bib_rules_changed', 'event', p_event
    FROM marathon.organization_memberships WHERE organization_id=v_org AND id=v_member;
END;
$function$;

GRANT CREATE ON SCHEMA marathon TO marathon_event_controls;
ALTER FUNCTION marathon.initialize_event_controls() OWNER TO marathon_event_controls;
ALTER FUNCTION marathon.lock_event_controls_actor(uuid,uuid) OWNER TO marathon_event_controls;
ALTER FUNCTION marathon.set_event_upload_window(uuid,uuid,boolean) OWNER TO marathon_event_controls;
ALTER FUNCTION marathon.set_event_bib_rules(uuid,uuid,text,integer,integer,text)
  OWNER TO marathon_event_controls;
REVOKE CREATE ON SCHEMA marathon FROM marathon_event_controls;
REVOKE ALL ON FUNCTION marathon.initialize_event_controls() FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.lock_event_controls_actor(uuid,uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.set_event_upload_window(uuid,uuid,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.set_event_bib_rules(uuid,uuid,text,integer,integer,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.set_event_upload_window(uuid,uuid,boolean) TO marathon_app_role;
GRANT EXECUTE ON FUNCTION marathon.set_event_bib_rules(uuid,uuid,text,integer,integer,text)
  TO marathon_app_role;
