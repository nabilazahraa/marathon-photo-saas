-- 0035 Event branding for runners: the public pages show a published event's logo and
-- cover. Forward only, additive; frozen v0.2 and migrations 0001-0034 are unchanged.
--
-- Until now the public principal (0005: no tenant context, SECURITY DEFINER functions owned
-- by marathon_public_directory_resolver) could read the brand colour but not whether an
-- event has a logo or cover, and nothing could serve the images without a staff session.
--
-- marathon.public_event_branding gives, for listed published events of active
-- organizations, a short version for the logo and cover: the first 16 hex digits of the
-- md5 of the object key, or NULL when there is none. The key changes on every upload, so
-- the version busts caches; a digest of a key that holds 122 random bits (uuid4) reveals nothing
-- of the key.
--
-- marathon.public_event_branding_object gives the API the organization and object key of
-- one image of one published event of an active organization, so it can stream the
-- image. The key goes to the API server only; the API never returns or logs it.
--
-- The resolver gains SELECT on the two key columns only. The existing 0005 policy already
-- limits its reads of marathon.events to published events.

GRANT SELECT (logo_object_key, cover_object_key)
  ON marathon.events TO marathon_public_directory_resolver;

-- At most 100 ids per call; only a one-dimensional array is read (as in 0029). A caller
-- with a tenant setting is refused: the public principal never sets one.
CREATE FUNCTION marathon.public_event_branding(p_event_ids uuid[])
RETURNS TABLE (event_id uuid, logo_version text, cover_version text)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp
AS $function$
BEGIN
  IF coalesce(current_setting('marathon.organization_id', true), '') <> '' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT e.id,
         left(md5(e.logo_object_key), 16),
         left(md5(e.cover_object_key), 16)
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  WHERE array_ndims(p_event_ids) = 1 AND e.id = ANY (p_event_ids[1:100])
    AND e.status = 'published' AND o.status = 'active';
END;
$function$;

CREATE FUNCTION marathon.public_event_branding_object(p_event_id uuid, p_kind text)
RETURNS TABLE (organization_id uuid, object_key text)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp
AS $function$
BEGIN
  IF coalesce(current_setting('marathon.organization_id', true), '') <> '' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT e.organization_id,
         CASE p_kind WHEN 'logo' THEN e.logo_object_key ELSE e.cover_object_key END
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  WHERE e.id = p_event_id AND p_kind IN ('logo', 'cover')
    AND e.status = 'published' AND o.status = 'active'
    AND CASE p_kind WHEN 'logo' THEN e.logo_object_key ELSE e.cover_object_key END
      IS NOT NULL;
END;
$function$;

-- Ownership transfer requires CREATE temporarily, immediately revoked (as in 0005).
DO $ownership$ BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_public_directory_resolver;
  ALTER FUNCTION marathon.public_event_branding(uuid[])
    OWNER TO marathon_public_directory_resolver;
  ALTER FUNCTION marathon.public_event_branding_object(uuid, text)
    OWNER TO marathon_public_directory_resolver;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_public_directory_resolver;
END; $ownership$;
REVOKE ALL ON FUNCTION marathon.public_event_branding(uuid[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.public_event_branding_object(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.public_event_branding(uuid[]) TO marathon_public_role;
GRANT EXECUTE ON FUNCTION marathon.public_event_branding_object(uuid, text)
  TO marathon_public_role;
