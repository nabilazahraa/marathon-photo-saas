-- P2-014: narrow read capability; independent security review required before release.
-- Reuse S12's resolver and existing SELECT policy. No table grants or RLS changes.
CREATE FUNCTION marathon.admin_get_fee_contract(
  p_actor uuid, p_organization_id uuid, p_event_id uuid)
RETURNS TABLE (
  fee_contract_id uuid, organization_id uuid, event_id uuid,
  participant_tier_limit integer, registered_participant_count integer,
  fixed_fee_minor text, included_unique_photo_count integer,
  per_extra_photo_minor text, currency text, status text, accepted_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY
    SELECT c.id, c.organization_id, c.event_id,
           c.participant_tier_limit, c.registered_participant_count,
           c.fixed_fee_minor::text, c.included_unique_photo_count,
           c.per_extra_photo_minor::text, c.currency::text, c.status, c.accepted_at
      FROM marathon.event_fee_contracts AS c
     WHERE c.organization_id = p_organization_id AND c.event_id = p_event_id;
END;
$function$;

GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_get_fee_contract(uuid, uuid, uuid)
  OWNER TO marathon_platform_admin_resolver;
REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_get_fee_contract(uuid, uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_get_fee_contract(uuid, uuid, uuid)
  TO marathon_identity_role;
