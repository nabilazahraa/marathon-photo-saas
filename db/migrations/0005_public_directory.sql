-- P2-005: S4/S5 public event directory. Baseline v0.2 unchanged.
-- Decisions: docs/database/schema-decisions.md (Phase 2, P2-001).
-- Published events of active organizations only; archived events stay private (S5).
-- The public role gains no grant on organizations; it calls these functions instead.

DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_public_directory_resolver') THEN
    CREATE ROLE marathon_public_directory_resolver NOLOGIN NOBYPASSRLS NOSUPERUSER;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_public_directory_resolver'
    AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
    OR EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
               WHERE r.rolname = 'marathon_public_directory_resolver') THEN
    RAISE EXCEPTION 'unsafe public directory resolver role';
  END IF;
END;
$roles$;

GRANT USAGE ON SCHEMA marathon TO marathon_public_directory_resolver;
GRANT SELECT (id, organization_id, slug, name, starts_at, timezone_name, location_label,
  gallery_mode, status, published_at, brand_primary_color)
  ON marathon.events TO marathon_public_directory_resolver;
GRANT SELECT (id, name, slug, status)
  ON marathon.organizations TO marathon_public_directory_resolver;
CREATE POLICY public_directory_events ON marathon.events
  FOR SELECT TO marathon_public_directory_resolver USING (status = 'published');
CREATE POLICY public_directory_organizations ON marathon.organizations
  FOR SELECT TO marathon_public_directory_resolver USING (status = 'active');

-- Keyset pagination on (starts_at DESC NULLS LAST, id). The name filter uses a literal
-- substring match, so wildcard characters in the query have no special meaning.
CREATE FUNCTION marathon.public_list_events(
  p_query text DEFAULT NULL,
  p_starts_from timestamptz DEFAULT NULL,
  p_starts_before timestamptz DEFAULT NULL,
  p_after_starts_at timestamptz DEFAULT NULL,
  p_after_id uuid DEFAULT NULL,
  p_limit integer DEFAULT 50)
RETURNS TABLE (id uuid, slug text, name text, starts_at timestamptz, timezone_name text,
  location_label text, gallery_mode text, published_at timestamptz, brand_primary_color text,
  organization_slug text, organization_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
  SELECT e.id, e.slug, e.name, e.starts_at, e.timezone_name, e.location_label,
         e.gallery_mode, e.published_at, e.brand_primary_color, o.slug, o.name
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  WHERE e.status = 'published' AND o.status = 'active'
    AND (p_query IS NULL OR strpos(lower(e.name), lower(p_query)) > 0)
    AND (p_starts_from IS NULL OR e.starts_at >= p_starts_from)
    AND (p_starts_before IS NULL OR e.starts_at < p_starts_before)
    AND (p_after_id IS NULL OR (
          CASE
            WHEN p_after_starts_at IS NULL THEN e.starts_at IS NULL AND e.id > p_after_id
            ELSE e.starts_at < p_after_starts_at
              OR (e.starts_at = p_after_starts_at AND e.id > p_after_id)
              OR e.starts_at IS NULL
          END))
  ORDER BY e.starts_at DESC NULLS LAST, e.id
  LIMIT least(greatest(coalesce(p_limit, 50), 1), 100);
$function$;

CREATE FUNCTION marathon.public_get_event(p_event_id uuid)
RETURNS TABLE (id uuid, slug text, name text, starts_at timestamptz, timezone_name text,
  location_label text, gallery_mode text, published_at timestamptz, brand_primary_color text,
  organization_slug text, organization_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
  SELECT e.id, e.slug, e.name, e.starts_at, e.timezone_name, e.location_label,
         e.gallery_mode, e.published_at, e.brand_primary_color, o.slug, o.name
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  WHERE e.id = p_event_id AND e.status = 'published' AND o.status = 'active';
$function$;

-- Ownership transfer requires CREATE temporarily, immediately revoked.
GRANT CREATE ON SCHEMA marathon TO marathon_public_directory_resolver;
ALTER FUNCTION marathon.public_list_events(text, timestamptz, timestamptz, timestamptz, uuid, integer)
  OWNER TO marathon_public_directory_resolver;
ALTER FUNCTION marathon.public_get_event(uuid) OWNER TO marathon_public_directory_resolver;
REVOKE CREATE ON SCHEMA marathon FROM marathon_public_directory_resolver;

REVOKE ALL ON FUNCTION marathon.public_list_events(
  text, timestamptz, timestamptz, timestamptz, uuid, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.public_get_event(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.public_list_events(
  text, timestamptz, timestamptz, timestamptz, uuid, integer) TO marathon_public_role;
GRANT EXECUTE ON FUNCTION marathon.public_get_event(uuid) TO marathon_public_role;
