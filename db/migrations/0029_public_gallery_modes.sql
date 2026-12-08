-- 0029 P4-002 follow-up: the public event directory shows prepaid galleries as prepaid.
-- Forward only, additive; frozen v0.2 and migrations 0001-0028 are unchanged.
--
-- Schema v0.2 allows only events.gallery_mode = 'paid' or 'free'. P5-001 (0021) stores
-- prepaid as a paid event plus marathon.event_gallery_settings.prepaid, which has forced
-- tenant RLS, so the public directory (0005: no tenant context, public LOGIN principal,
-- SECURITY DEFINER functions owned by marathon_public_directory_resolver) cannot see it
-- and showed prepaid events as paid. The API derives the mode with P5-006's
-- gallery_modes.derive, so the public view and staff views agree.
--
-- marathon.public_event_prepaid returns which of the given events are prepaid, and only
-- for published events of active organizations: the same rows the 0005 functions already
-- expose. A published event's gallery mode is already public, so this reveals nothing new.
-- The resolver reads only the three columns it needs, through a policy limited to prepaid
-- rows of published events of active organizations.

GRANT SELECT (organization_id, event_id, prepaid)
  ON marathon.event_gallery_settings TO marathon_public_directory_resolver;
CREATE POLICY public_directory_gallery_settings ON marathon.event_gallery_settings
  FOR SELECT TO marathon_public_directory_resolver
  USING (prepaid AND EXISTS (
    SELECT 1 FROM marathon.events e
    JOIN marathon.organizations o ON o.id = e.organization_id
    WHERE e.organization_id = event_gallery_settings.organization_id
      AND e.id = event_gallery_settings.event_id
      AND e.status = 'published' AND o.status = 'active' AND e.gallery_mode = 'paid'));

-- At most 100 ids per call (a directory page holds at most 50 events); only a
-- one-dimensional array is read, since a slice of a multi-dimensional array keeps every
-- element of its other dimensions. The tenant setting is cleared inside the function, so a
-- caller's marathon.organization_id cannot make the tenant policy match for the resolver;
-- only the resolver's own published-only policies apply.
CREATE FUNCTION marathon.public_event_prepaid(p_event_ids uuid[])
RETURNS TABLE (event_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp
SET marathon.organization_id = ''
AS $function$
  SELECT s.event_id
  FROM marathon.event_gallery_settings AS s
  JOIN marathon.events AS e ON e.organization_id = s.organization_id AND e.id = s.event_id
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  WHERE array_ndims(p_event_ids) = 1 AND s.event_id = ANY (p_event_ids[1:100])
    AND s.prepaid AND e.status = 'published' AND o.status = 'active'
    AND e.gallery_mode = 'paid';
$function$;

-- Ownership transfer requires CREATE temporarily, immediately revoked (as in 0005).
DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_public_directory_resolver;
  ALTER FUNCTION marathon.public_event_prepaid(uuid[]) OWNER TO marathon_public_directory_resolver;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_public_directory_resolver;
END; $ownership$;
REVOKE ALL ON FUNCTION marathon.public_event_prepaid(uuid[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.public_event_prepaid(uuid[]) TO marathon_public_role;
