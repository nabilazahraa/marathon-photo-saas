-- P2-019: explicit, subject-bound invitation acceptance. Independent review pending.
ALTER TABLE marathon.organization_memberships
  ADD COLUMN invitation_revision bigint NOT NULL DEFAULT 1 CHECK (invitation_revision > 0);

-- Pre-0007 revoke/reinvite could leave active assignments on a non-active membership.
-- Clear only those legacy grants once, before explicit acceptance can reactivate them.
-- Preserve active memberships and assignments explicitly saved after this upgrade.
-- No staff actor performed this repair: use a system audit with fixed, non-personal metadata.
WITH invalidated AS (
  UPDATE marathon.event_staff_assignments a SET status = 'revoked'
  FROM marathon.organization_memberships m
  WHERE a.organization_id = m.organization_id AND a.membership_id = m.id
    AND a.status = 'active' AND m.status IN ('invited', 'revoked')
  RETURNING a.organization_id, a.event_id, a.membership_id
)
INSERT INTO marathon.audit_events
  (organization_id, actor_user_id, event_id, action, resource_type, resource_id, safe_metadata)
SELECT organization_id, NULL, event_id, 'staff_assignment.invalidated',
  'organization_membership', membership_id,
  '{"source":"migration_0007","reason":"legacy_inactive_membership"}'::jsonb
FROM invalidated;

-- Revoke/reissue and role edits invalidate old consent even when writers reuse the ID.
CREATE FUNCTION marathon.advance_invitation_revision() RETURNS trigger
LANGUAGE plpgsql SET search_path = marathon, pg_temp AS $function$
BEGIN
  IF NEW.user_id <> OLD.user_id OR NEW.organization_id <> OLD.organization_id THEN
    RAISE EXCEPTION 'membership identity is immutable' USING ERRCODE = '22023';
  END IF;
  NEW.invitation_revision := OLD.invitation_revision;
  IF NEW.role <> OLD.role OR (NEW.status <> OLD.status
      AND NOT (OLD.status = 'invited' AND NEW.status = 'active')) THEN
    NEW.invitation_revision := OLD.invitation_revision + 1;
  END IF;
  RETURN NEW;
END;
$function$;
REVOKE ALL ON FUNCTION marathon.advance_invitation_revision() FROM PUBLIC;
CREATE TRIGGER membership_invitation_revision BEFORE UPDATE
  ON marathon.organization_memberships FOR EACH ROW
  EXECUTE FUNCTION marathon.advance_invitation_revision();

-- Keep list_user_memberships active-only. The identity principal gets functions,
-- never direct tenant table access. The resolver remains read-only and NOLOGIN.
GRANT SELECT (id, status) ON marathon.app_users TO marathon_membership_resolver;
CREATE FUNCTION marathon.list_user_invitations(p_user_id uuid)
RETURNS TABLE (membership_id uuid, organization_id uuid, organization_name text,
               role text, invitation_revision bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
  SELECT m.id, m.organization_id, o.name, m.role, m.invitation_revision
  FROM marathon.organization_memberships m
  JOIN marathon.organizations o ON o.id = m.organization_id
  JOIN marathon.app_users u ON u.id = m.user_id
  WHERE m.user_id = p_user_id AND u.status = 'active'
    AND m.status = 'invited' AND o.status = 'active'
  ORDER BY m.organization_id, m.id;
$function$;
CREATE FUNCTION marathon.resolve_own_invitation(p_user_id uuid, p_membership_id uuid)
RETURNS TABLE (organization_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
  SELECT m.organization_id FROM marathon.organization_memberships m
  JOIN marathon.organizations o ON o.id = m.organization_id
  JOIN marathon.app_users u ON u.id = m.user_id
  WHERE m.id = p_membership_id AND m.user_id = p_user_id AND u.status = 'active'
    AND m.status IN ('invited', 'active') AND o.status = 'active';
$function$;
GRANT CREATE ON SCHEMA marathon TO marathon_membership_resolver;
ALTER FUNCTION marathon.list_user_invitations(uuid) OWNER TO marathon_membership_resolver;
ALTER FUNCTION marathon.resolve_own_invitation(uuid, uuid) OWNER TO marathon_membership_resolver;
REVOKE CREATE ON SCHEMA marathon FROM marathon_membership_resolver;
REVOKE ALL ON FUNCTION marathon.list_user_invitations(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.resolve_own_invitation(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.list_user_invitations(uuid) TO marathon_identity_role;
GRANT EXECUTE ON FUNCTION marathon.resolve_own_invitation(uuid, uuid) TO marathon_identity_role;
