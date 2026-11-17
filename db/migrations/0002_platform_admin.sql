-- P2-002: S8 organization approval state and S12 audited platform-admin functions.
-- Decisions: docs/database/schema-decisions.md (Phase 2, P2-001). Baseline v0.2 unchanged.

-- S8: allow 'pending'. The default stays 'active' (frozen fixtures rely on it); the admin
-- creation function always inserts 'pending' explicitly.
ALTER TABLE marathon.organizations DROP CONSTRAINT organizations_status_check;
ALTER TABLE marathon.organizations ADD CONSTRAINT organizations_status_check
  CHECK (status IN ('pending','active','suspended','closed'));

-- S12: platform admins. Granted and revoked by operators through migration credentials only.
CREATE TABLE marathon.platform_admins (
  user_id UUID PRIMARY KEY REFERENCES marathon.app_users(id),
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
  granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  revoked_at TIMESTAMPTZ,
  CHECK ((status = 'revoked') = (revoked_at IS NOT NULL))
);
ALTER TABLE marathon.platform_admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.platform_admins FORCE ROW LEVEL SECURITY;
REVOKE ALL ON marathon.platform_admins FROM PUBLIC;

DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_platform_admin_resolver') THEN
    CREATE ROLE marathon_platform_admin_resolver NOLOGIN NOBYPASSRLS NOSUPERUSER;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_platform_admin_resolver'
    AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
    OR EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
               WHERE r.rolname = 'marathon_platform_admin_resolver') THEN
    RAISE EXCEPTION 'unsafe platform admin resolver role';
  END IF;
END;
$roles$;

GRANT USAGE ON SCHEMA marathon TO marathon_platform_admin_resolver;
GRANT SELECT ON marathon.platform_admins, marathon.app_users TO marathon_platform_admin_resolver;
GRANT SELECT, INSERT, UPDATE ON marathon.organizations, marathon.event_fee_contracts
  TO marathon_platform_admin_resolver;
GRANT SELECT, INSERT ON marathon.organization_memberships TO marathon_platform_admin_resolver;
GRANT INSERT ON marathon.platform_audit_events TO marathon_platform_admin_resolver;

CREATE POLICY platform_admin_resolver_read ON marathon.platform_admins
  FOR SELECT TO marathon_platform_admin_resolver USING (true);
CREATE POLICY platform_admin_resolver_all ON marathon.organizations
  FOR ALL TO marathon_platform_admin_resolver USING (true) WITH CHECK (true);
CREATE POLICY platform_admin_resolver_read ON marathon.organization_memberships
  FOR SELECT TO marathon_platform_admin_resolver USING (true);
CREATE POLICY platform_admin_resolver_insert ON marathon.organization_memberships
  FOR INSERT TO marathon_platform_admin_resolver WITH CHECK (true);
CREATE POLICY platform_admin_resolver_all ON marathon.event_fee_contracts
  FOR ALL TO marathon_platform_admin_resolver USING (true) WITH CHECK (true);
CREATE POLICY platform_admin_resolver_insert ON marathon.platform_audit_events
  FOR INSERT TO marathon_platform_admin_resolver WITH CHECK (true);

-- Internal guard. Executable only by its owner (the resolver role), never granted.
CREATE FUNCTION marathon.assert_platform_admin(p_actor uuid)
RETURNS void LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
BEGIN
  PERFORM 1 FROM marathon.platform_admins AS pa
    JOIN marathon.app_users AS u ON u.id = pa.user_id
   WHERE pa.user_id = p_actor AND pa.status = 'active' AND u.status = 'active';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'platform admin required' USING ERRCODE = '42501';
  END IF;
END;
$function$;

CREATE FUNCTION marathon.admin_list_organizations(p_actor uuid)
RETURNS TABLE (id uuid, name text, slug text, status text, created_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY
    SELECT o.id, o.name, o.slug, o.status, o.created_at
    FROM marathon.organizations AS o
    ORDER BY o.created_at DESC, o.id;
END;
$function$;

-- S3 pattern: the client supplies the new organization id; conflicts surface as errors.
CREATE FUNCTION marathon.admin_create_organization(
  p_actor uuid, p_id uuid, p_name text, p_slug text)
RETURNS TABLE (id uuid, name text, slug text, status text, created_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  INSERT INTO marathon.organizations AS o (id, name, slug, status)
  VALUES (p_id, p_name, p_slug, 'pending');
  INSERT INTO marathon.platform_audit_events
    (actor_user_id, organization_id, action, resource_type, resource_id)
  VALUES (p_actor, p_id, 'organization.created', 'organization', p_id);
  RETURN QUERY
    SELECT o.id, o.name, o.slug, o.status, o.created_at
    FROM marathon.organizations AS o WHERE o.id = p_id;
END;
$function$;

CREATE FUNCTION marathon.admin_set_organization_status(
  p_actor uuid, p_organization_id uuid, p_status text)
RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
DECLARE v_from text;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  SELECT o.status INTO v_from FROM marathon.organizations AS o
   WHERE o.id = p_organization_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'organization not found' USING ERRCODE = 'P0002';
  END IF;
  IF NOT ((v_from = 'pending' AND p_status = 'active')
       OR (v_from = 'active' AND p_status = 'suspended')
       OR (v_from = 'suspended' AND p_status = 'active')
       OR (v_from <> 'closed' AND p_status = 'closed')) THEN
    RAISE EXCEPTION 'invalid organization status transition' USING ERRCODE = '22023';
  END IF;
  UPDATE marathon.organizations SET status = p_status WHERE id = p_organization_id;
  INSERT INTO marathon.platform_audit_events
    (actor_user_id, organization_id, action, resource_type, resource_id, safe_metadata)
  VALUES (p_actor, p_organization_id, 'organization.status_changed', 'organization',
          p_organization_id, jsonb_build_object('from', v_from, 'to', p_status));
  RETURN p_status;
END;
$function$;

-- Adds the initial owner as an invited membership (S13: activation rule is decided later).
CREATE FUNCTION marathon.admin_add_organization_owner(
  p_actor uuid, p_organization_id uuid, p_user_id uuid)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
DECLARE v_membership uuid;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  PERFORM 1 FROM marathon.organizations AS o
   WHERE o.id = p_organization_id AND o.status IN ('pending','active');
  IF NOT FOUND THEN
    RAISE EXCEPTION 'organization not open for owners' USING ERRCODE = 'P0002';
  END IF;
  INSERT INTO marathon.organization_memberships (organization_id, user_id, role, status)
  VALUES (p_organization_id, p_user_id, 'owner', 'invited')
  RETURNING id INTO v_membership;
  INSERT INTO marathon.platform_audit_events
    (actor_user_id, organization_id, action, resource_type, resource_id)
  VALUES (p_actor, p_organization_id, 'organization.owner_invited', 'organization_membership',
          v_membership);
  RETURN v_membership;
END;
$function$;

-- Creates or updates a fee contract while it is still a draft.
CREATE FUNCTION marathon.admin_upsert_fee_contract(
  p_actor uuid, p_organization_id uuid, p_event_id uuid,
  p_participant_tier_limit integer, p_registered_participant_count integer,
  p_fixed_fee_minor bigint, p_included_unique_photo_count integer,
  p_per_extra_photo_minor bigint, p_currency char(3))
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
DECLARE v_id uuid;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  INSERT INTO marathon.event_fee_contracts AS c
    (organization_id, event_id, participant_tier_limit, registered_participant_count,
     fixed_fee_minor, included_unique_photo_count, per_extra_photo_minor, currency)
  VALUES (p_organization_id, p_event_id, p_participant_tier_limit,
          p_registered_participant_count, p_fixed_fee_minor, p_included_unique_photo_count,
          p_per_extra_photo_minor, p_currency)
  ON CONFLICT (organization_id, event_id) DO UPDATE SET
    participant_tier_limit = EXCLUDED.participant_tier_limit,
    registered_participant_count = EXCLUDED.registered_participant_count,
    fixed_fee_minor = EXCLUDED.fixed_fee_minor,
    included_unique_photo_count = EXCLUDED.included_unique_photo_count,
    per_extra_photo_minor = EXCLUDED.per_extra_photo_minor,
    currency = EXCLUDED.currency
  WHERE c.status = 'draft'
  RETURNING c.id INTO v_id;
  IF v_id IS NULL THEN
    RAISE EXCEPTION 'fee contract is no longer a draft' USING ERRCODE = '22023';
  END IF;
  INSERT INTO marathon.platform_audit_events
    (actor_user_id, organization_id, action, resource_type, resource_id)
  VALUES (p_actor, p_organization_id, 'fee_contract.saved', 'event_fee_contract', v_id);
  RETURN v_id;
END;
$function$;

-- Ownership transfer requires CREATE temporarily, immediately revoked.
GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.assert_platform_admin(uuid) OWNER TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_list_organizations(uuid) OWNER TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_create_organization(uuid, uuid, text, text)
  OWNER TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_set_organization_status(uuid, uuid, text)
  OWNER TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_add_organization_owner(uuid, uuid, uuid)
  OWNER TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_upsert_fee_contract(
  uuid, uuid, uuid, integer, integer, bigint, integer, bigint, char)
  OWNER TO marathon_platform_admin_resolver;
REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver;

REVOKE ALL ON FUNCTION marathon.assert_platform_admin(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.admin_list_organizations(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.admin_create_organization(uuid, uuid, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.admin_set_organization_status(uuid, uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.admin_add_organization_owner(uuid, uuid, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.admin_upsert_fee_contract(
  uuid, uuid, uuid, integer, integer, bigint, integer, bigint, char) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION marathon.admin_list_organizations(uuid) TO marathon_identity_role;
GRANT EXECUTE ON FUNCTION marathon.admin_create_organization(uuid, uuid, text, text)
  TO marathon_identity_role;
GRANT EXECUTE ON FUNCTION marathon.admin_set_organization_status(uuid, uuid, text)
  TO marathon_identity_role;
GRANT EXECUTE ON FUNCTION marathon.admin_add_organization_owner(uuid, uuid, uuid)
  TO marathon_identity_role;
GRANT EXECUTE ON FUNCTION marathon.admin_upsert_fee_contract(
  uuid, uuid, uuid, integer, integer, bigint, integer, bigint, char) TO marathon_identity_role;
