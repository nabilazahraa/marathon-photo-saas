-- P1-001: approved S2 resolver. Baseline schema remains unchanged.
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_membership_resolver') THEN
    CREATE ROLE marathon_membership_resolver NOLOGIN NOBYPASSRLS NOSUPERUSER;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_membership_resolver'
    AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
    OR EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
               WHERE r.rolname = 'marathon_membership_resolver') THEN
    RAISE EXCEPTION 'unsafe membership resolver role';
  END IF;
END;
$roles$;
GRANT USAGE ON SCHEMA marathon TO marathon_membership_resolver;
GRANT SELECT ON marathon.organizations, marathon.organization_memberships
  TO marathon_membership_resolver;
CREATE POLICY membership_resolver_read ON marathon.organizations
  FOR SELECT TO marathon_membership_resolver USING (true);
CREATE POLICY membership_resolver_read ON marathon.organization_memberships
  FOR SELECT TO marathon_membership_resolver USING (true);
CREATE FUNCTION marathon.list_user_memberships(p_user_id uuid)
RETURNS TABLE (organization_id uuid, organization_name text, role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
  SELECT m.organization_id, o.name, m.role
  FROM marathon.organization_memberships AS m
  JOIN marathon.organizations AS o ON o.id = m.organization_id
  WHERE m.user_id = p_user_id AND m.status = 'active' AND o.status = 'active'
  ORDER BY m.organization_id;
$function$;
-- Ownership transfer requires CREATE temporarily, immediately revoked.
GRANT CREATE ON SCHEMA marathon TO marathon_membership_resolver;
ALTER FUNCTION marathon.list_user_memberships(uuid) OWNER TO marathon_membership_resolver;
REVOKE CREATE ON SCHEMA marathon FROM marathon_membership_resolver;
REVOKE ALL ON FUNCTION marathon.list_user_memberships(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.list_user_memberships(uuid) TO marathon_identity_role;
