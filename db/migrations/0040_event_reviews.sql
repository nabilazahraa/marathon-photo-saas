-- 0040 P6-067: fotosho checks an organization's first event, and every event banner (cover)
-- and logo, before the public sees them; and a platform admin can hide one event.
-- Forward only, additive; the frozen v0.2 schema and migrations 0001-0039 are unchanged.
--
-- 1. event_reviews: one row per event with what was approved, refused or is waiting. Tenant
--    roles may read their own rows and can never write one, so an organizer cannot approve
--    itself. The rows are written by a trigger on marathon.events and by the platform-admin
--    functions below, all owned by marathon_platform_admin_resolver.
-- 2. The trigger cannot be skipped by the API: any change of an event's status, details, logo
--    or cover passes it.
--      * First publication: the event is listed at once when the organization already has an
--        approved event that is not hidden, and waits otherwise. Two first events published
--        together both wait. An approved event stays approved when republished.
--      * A refused event waits again once its details change or it is published again.
--      * A new logo or cover waits. The one approved before it stays the public one until then.
--        Removing the image removes the public one too.
-- 3. An event with no row was last changed before this migration: it keeps what it showed. The
--    first change writes its row from the state before that change, so a published event stays
--    listed with its present images and only what changed waits.
-- 4. Public reads go through new functions, so the API that is still running during a deployment
--    keeps working. An event that waits, or was refused, still opens by its link and is only
--    missing from the directory. A hidden event is absent everywhere, as if unpublished.
-- Refusal notes are for the organizer's staff. Object keys go to the API server only.

CREATE TABLE marathon.event_reviews (
  event_id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  listing_status text NOT NULL DEFAULT 'none'
    CHECK (listing_status IN ('none', 'pending', 'approved', 'rejected')),
  listing_submitted_at timestamptz,
  listing_reason text,
  listing_note text CHECK (length(listing_note) <= 500),
  approved_logo_key text,
  rejected_logo_key text,
  logo_submitted_at timestamptz,
  logo_reason text,
  logo_note text CHECK (length(logo_note) <= 500),
  approved_cover_key text,
  rejected_cover_key text,
  cover_submitted_at timestamptz,
  cover_reason text,
  cover_note text CHECK (length(cover_note) <= 500),
  hidden_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id)
    REFERENCES marathon.events(organization_id, id) ON DELETE CASCADE,
  CHECK (listing_reason IN ('test_event', 'wrong_details', 'not_their_race', 'unsuitable')),
  CHECK (logo_reason IN ('unsuitable', 'other_brand', 'not_this_race', 'quality')),
  CHECK (cover_reason IN ('unsuitable', 'other_brand', 'not_this_race', 'quality')),
  CHECK ((listing_status = 'rejected') = (listing_reason IS NOT NULL)),
  CHECK ((rejected_logo_key IS NOT NULL) = (logo_reason IS NOT NULL)),
  CHECK ((rejected_cover_key IS NOT NULL) = (cover_reason IS NOT NULL))
);
ALTER TABLE marathon.event_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.event_reviews FORCE ROW LEVEL SECURITY;
REVOKE ALL ON marathon.event_reviews FROM PUBLIC;
REVOKE ALL ON marathon.event_reviews FROM marathon_app_role, marathon_worker_role,
  marathon_public_role, marathon_identity_role;
GRANT SELECT ON marathon.event_reviews TO marathon_app_role;
CREATE POLICY tenant_read ON marathon.event_reviews FOR SELECT TO marathon_app_role
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON marathon.event_reviews TO marathon_platform_admin_resolver;
CREATE POLICY platform_reviews ON marathon.event_reviews FOR ALL
  TO marathon_platform_admin_resolver USING (true) WITH CHECK (true);
GRANT SELECT (logo_object_key, cover_object_key) ON marathon.events
  TO marathon_platform_admin_resolver;
-- The owners' addresses, for the approval email only.
GRANT SELECT (email_normalized) ON marathon.app_users TO marathon_platform_admin_resolver;

GRANT SELECT (event_id, organization_id, listing_status, approved_logo_key, approved_cover_key,
  hidden_at) ON marathon.event_reviews TO marathon_public_directory_resolver;
-- Every row: one that this policy left out would read as an event without a review, which is listed.
CREATE POLICY public_directory_reviews ON marathon.event_reviews FOR SELECT
  TO marathon_public_directory_resolver USING (true);

CREATE FUNCTION marathon.record_event_review()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE
  r marathon.event_reviews%ROWTYPE;
  at timestamptz := clock_timestamp();
  published boolean := NEW.status = 'published' AND (TG_OP = 'INSERT' OR OLD.status <> 'published');
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.status = OLD.status
    AND NEW.name = OLD.name AND NEW.timezone_name = OLD.timezone_name
    AND NEW.starts_at IS NOT DISTINCT FROM OLD.starts_at
    AND NEW.location_label IS NOT DISTINCT FROM OLD.location_label
    AND NEW.logo_object_key IS NOT DISTINCT FROM OLD.logo_object_key
    AND NEW.cover_object_key IS NOT DISTINCT FROM OLD.cover_object_key THEN
    RETURN NULL;
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.status = 'published' THEN
    INSERT INTO marathon.event_reviews (event_id, organization_id, listing_status,
      approved_logo_key, approved_cover_key)
    VALUES (NEW.id, NEW.organization_id, 'approved', OLD.logo_object_key, OLD.cover_object_key)
    ON CONFLICT (event_id) DO NOTHING;
  ELSE
    INSERT INTO marathon.event_reviews (event_id, organization_id, logo_submitted_at,
      cover_submitted_at)
    VALUES (NEW.id, NEW.organization_id, CASE WHEN NEW.logo_object_key IS NOT NULL THEN at END,
      CASE WHEN NEW.cover_object_key IS NOT NULL THEN at END)
    ON CONFLICT (event_id) DO NOTHING;
  END IF;
  SELECT * INTO STRICT r FROM marathon.event_reviews x WHERE x.event_id = NEW.id FOR UPDATE;

  IF published AND r.listing_status = 'none' AND EXISTS (
      SELECT 1 FROM marathon.events e
      LEFT JOIN marathon.event_reviews o ON o.event_id = e.id
      WHERE e.organization_id = NEW.organization_id AND e.id <> NEW.id
        AND ((o.event_id IS NULL AND e.status = 'published')
          OR (o.listing_status = 'approved' AND o.hidden_at IS NULL))) THEN
    r.listing_status := 'approved';
  ELSIF (published AND r.listing_status IN ('none', 'rejected'))
    OR (NEW.status = 'published' AND r.listing_status = 'rejected'
      AND (NEW.name <> OLD.name OR NEW.timezone_name <> OLD.timezone_name
        OR NEW.starts_at IS DISTINCT FROM OLD.starts_at
        OR NEW.location_label IS DISTINCT FROM OLD.location_label)) THEN
    r.listing_status := 'pending';
    r.listing_submitted_at := at;
    r.listing_reason := NULL;
    r.listing_note := NULL;
  END IF;

  IF TG_OP = 'UPDATE' AND NEW.logo_object_key IS DISTINCT FROM OLD.logo_object_key THEN
    r.rejected_logo_key := NULL;
    r.logo_reason := NULL;
    r.logo_note := NULL;
    r.logo_submitted_at := CASE WHEN NEW.logo_object_key IS NOT NULL THEN at END;
    IF NEW.logo_object_key IS NULL THEN r.approved_logo_key := NULL; END IF;
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.cover_object_key IS DISTINCT FROM OLD.cover_object_key THEN
    r.rejected_cover_key := NULL;
    r.cover_reason := NULL;
    r.cover_note := NULL;
    r.cover_submitted_at := CASE WHEN NEW.cover_object_key IS NOT NULL THEN at END;
    IF NEW.cover_object_key IS NULL THEN r.approved_cover_key := NULL; END IF;
  END IF;

  UPDATE marathon.event_reviews x SET listing_status = r.listing_status,
    listing_submitted_at = r.listing_submitted_at, listing_reason = r.listing_reason,
    listing_note = r.listing_note, approved_logo_key = r.approved_logo_key,
    rejected_logo_key = r.rejected_logo_key, logo_submitted_at = r.logo_submitted_at,
    logo_reason = r.logo_reason, logo_note = r.logo_note,
    approved_cover_key = r.approved_cover_key, rejected_cover_key = r.rejected_cover_key,
    cover_submitted_at = r.cover_submitted_at, cover_reason = r.cover_reason,
    cover_note = r.cover_note, updated_at = at
  WHERE x.event_id = NEW.id;
  RETURN NULL;
END; $fn$;

-- Created while the migrating role still owns the function; EXECUTE is then revoked. Firing a
-- trigger checks no privilege on its function.
CREATE TRIGGER record_event_review AFTER INSERT OR UPDATE ON marathon.events
  FOR EACH ROW EXECUTE FUNCTION marathon.record_event_review();

-- What waits, oldest first: published events of active organizations that are not hidden. The
-- images of a refused event wait with it, until the organizer sends the event again.
CREATE FUNCTION marathon.admin_event_review_queue(p_actor uuid)
RETURNS TABLE (event_id uuid, organization_id uuid, organization_name text, name text,
  starts_at timestamptz, timezone_name text, location_label text, listing_version text,
  logo_version text, cover_version text, current_logo_version text, current_cover_version text,
  submitted_at timestamptz, earlier_events bigint, owner_email text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY
  WITH waiting AS (
    SELECT e.id, e.organization_id AS org, o.name AS org_name, e.name AS event_name,
      e.starts_at AS starts,
      e.timezone_name AS zone, e.location_label AS place, r.approved_logo_key, r.approved_cover_key,
      e.logo_object_key AS logo_key, e.cover_object_key AS cover_key,
      r.listing_status = 'pending' AS listing,
      (e.logo_object_key IS NOT NULL AND e.logo_object_key IS DISTINCT FROM r.approved_logo_key
        AND e.logo_object_key IS DISTINCT FROM r.rejected_logo_key) AS logo,
      (e.cover_object_key IS NOT NULL AND e.cover_object_key IS DISTINCT FROM r.approved_cover_key
        AND e.cover_object_key IS DISTINCT FROM r.rejected_cover_key) AS cover,
      r.listing_submitted_at, r.logo_submitted_at, r.cover_submitted_at, e.published_at AS live_from
    FROM marathon.event_reviews r
    JOIN marathon.events e ON e.id = r.event_id
    JOIN marathon.organizations o ON o.id = e.organization_id
    WHERE e.status = 'published' AND o.status = 'active' AND r.hidden_at IS NULL
      AND r.listing_status IN ('pending', 'approved')
  )
  SELECT w.id, w.org, w.org_name, w.event_name, w.starts, w.zone, w.place,
    CASE WHEN w.listing THEN
      md5(jsonb_build_array(w.event_name, w.starts, w.zone, w.place)::text) END,
    CASE WHEN w.logo THEN left(md5(w.logo_key), 16) END,
    CASE WHEN w.cover THEN left(md5(w.cover_key), 16) END,
    left(md5(w.approved_logo_key), 16), left(md5(w.approved_cover_key), 16),
    -- An image uploaded to a draft waits only from the moment the event is published.
    greatest(w.live_from, least(CASE WHEN w.listing THEN w.listing_submitted_at END,
      CASE WHEN w.logo THEN w.logo_submitted_at END,
      CASE WHEN w.cover THEN w.cover_submitted_at END)),
    (SELECT count(*) FROM marathon.events x WHERE x.organization_id = w.org AND x.id <> w.id
      AND x.published_at IS NOT NULL),
    (SELECT u.email_normalized FROM marathon.organization_memberships m
      JOIN marathon.app_users u ON u.id = m.user_id
      WHERE m.organization_id = w.org AND m.role = 'owner' AND m.status = 'active'
        AND u.status = 'active' ORDER BY m.created_at, m.id LIMIT 1)
  FROM waiting w WHERE w.listing OR w.logo OR w.cover
  ORDER BY 13, 1 LIMIT 200;
END; $fn$;

-- One decision about one part, refused (22023, a 409) when that part is not waiting or is not
-- what the admin saw. Returns the public image this one replaces, for the API to delete.
CREATE FUNCTION marathon.admin_review_event(p_actor uuid, p_event uuid, p_part text,
  p_version text, p_approve boolean, p_reason text, p_note text)
RETURNS TABLE (organization_id uuid, replaced_key text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE
  e record;
  r marathon.event_reviews%ROWTYPE;
  image text;
  old_key text;
  note text := nullif(btrim(p_note), '');
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  -- Locks serialize revocation of the admin with the audited write (as in 0036).
  PERFORM 1 FROM marathon.app_users u JOIN marathon.platform_admins a ON a.user_id = u.id
    WHERE u.id = p_actor AND u.status = 'active' AND a.status = 'active' FOR SHARE OF u, a;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE = '42501'; END IF;
  IF p_part IS NULL OR p_part NOT IN ('event', 'logo', 'cover') OR p_version IS NULL
    OR p_approve IS NULL OR p_approve <> (p_reason IS NULL) OR (p_approve AND note IS NOT NULL)
    OR length(note) > 500 THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE = '22023';
  END IF;
  -- The event row first, as an organizer's own change does before its trigger.
  SELECT x.id, x.organization_id, x.name, x.starts_at, x.timezone_name, x.location_label,
      x.logo_object_key, x.cover_object_key, x.status INTO e
    FROM marathon.events x WHERE x.id = p_event FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'not found' USING ERRCODE = 'P0002'; END IF;
  SELECT * INTO r FROM marathon.event_reviews x WHERE x.event_id = p_event FOR UPDATE;
  IF NOT FOUND OR e.status <> 'published' OR r.hidden_at IS NOT NULL
    OR r.listing_status NOT IN ('pending', 'approved') THEN
    RAISE EXCEPTION 'nothing is waiting' USING ERRCODE = '22023';
  END IF;

  IF p_part = 'event' THEN
    IF r.listing_status <> 'pending' OR p_version <>
      md5(jsonb_build_array(e.name, e.starts_at, e.timezone_name, e.location_label)::text) THEN
      RAISE EXCEPTION 'event changed' USING ERRCODE = '22023';
    END IF;
    UPDATE marathon.event_reviews x SET
      listing_status = CASE WHEN p_approve THEN 'approved' ELSE 'rejected' END,
      listing_reason = p_reason, listing_note = note, updated_at = clock_timestamp()
      WHERE x.event_id = p_event;
  ELSE
    image := CASE p_part WHEN 'logo' THEN e.logo_object_key ELSE e.cover_object_key END;
    old_key := CASE p_part WHEN 'logo' THEN r.approved_logo_key ELSE r.approved_cover_key END;
    IF image IS NULL OR image IS NOT DISTINCT FROM old_key OR p_version <> left(md5(image), 16)
      OR image IS NOT DISTINCT FROM
        (CASE p_part WHEN 'logo' THEN r.rejected_logo_key ELSE r.rejected_cover_key END) THEN
      RAISE EXCEPTION 'image changed' USING ERRCODE = '22023';
    END IF;
    IF p_part = 'logo' THEN
      UPDATE marathon.event_reviews x SET
        approved_logo_key = CASE WHEN p_approve THEN image ELSE x.approved_logo_key END,
        rejected_logo_key = CASE WHEN p_approve THEN NULL ELSE image END,
        logo_reason = p_reason, logo_note = note, updated_at = clock_timestamp()
        WHERE x.event_id = p_event;
    ELSE
      UPDATE marathon.event_reviews x SET
        approved_cover_key = CASE WHEN p_approve THEN image ELSE x.approved_cover_key END,
        rejected_cover_key = CASE WHEN p_approve THEN NULL ELSE image END,
        cover_reason = p_reason, cover_note = note, updated_at = clock_timestamp()
        WHERE x.event_id = p_event;
    END IF;
    IF NOT p_approve THEN old_key := NULL; END IF;
  END IF;
  INSERT INTO marathon.platform_audit_events (actor_user_id, organization_id, action,
    resource_type, resource_id, safe_metadata)
  VALUES (p_actor, e.organization_id, CASE p_part WHEN 'event' THEN 'event.listing'
      WHEN 'logo' THEN 'event.logo' ELSE 'event.cover' END
      || CASE WHEN p_approve THEN '_approved' ELSE '_rejected' END, 'event', p_event,
    CASE WHEN p_approve THEN '{}'::jsonb ELSE jsonb_build_object('reason', p_reason) END);
  RETURN QUERY SELECT e.organization_id, old_key;
END; $fn$;

-- Hiding works for an event in any status, so a hidden draft cannot appear by publishing it.
CREATE FUNCTION marathon.admin_set_event_hidden(p_actor uuid, p_event uuid, p_hidden boolean)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE e record; was timestamptz;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  PERFORM 1 FROM marathon.app_users u JOIN marathon.platform_admins a ON a.user_id = u.id
    WHERE u.id = p_actor AND u.status = 'active' AND a.status = 'active' FOR SHARE OF u, a;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE = '42501'; END IF;
  IF p_hidden IS NULL THEN RAISE EXCEPTION 'invalid request' USING ERRCODE = '22023'; END IF;
  SELECT x.organization_id, x.status, x.logo_object_key, x.cover_object_key INTO e
    FROM marathon.events x WHERE x.id = p_event FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'not found' USING ERRCODE = 'P0002'; END IF;
  INSERT INTO marathon.event_reviews AS x (event_id, organization_id, listing_status,
    approved_logo_key, approved_cover_key, logo_submitted_at, cover_submitted_at)
  VALUES (p_event, e.organization_id,
    CASE WHEN e.status = 'published' THEN 'approved' ELSE 'none' END,
    CASE WHEN e.status = 'published' THEN e.logo_object_key END,
    CASE WHEN e.status = 'published' THEN e.cover_object_key END,
    CASE WHEN e.logo_object_key IS NOT NULL THEN clock_timestamp() END,
    CASE WHEN e.cover_object_key IS NOT NULL THEN clock_timestamp() END)
  ON CONFLICT ON CONSTRAINT event_reviews_pkey DO NOTHING;
  SELECT x.hidden_at INTO was FROM marathon.event_reviews x WHERE x.event_id = p_event FOR UPDATE;
  IF (was IS NOT NULL) = p_hidden THEN RETURN p_hidden; END IF;
  UPDATE marathon.event_reviews x SET hidden_at = CASE WHEN p_hidden THEN clock_timestamp() END,
    updated_at = clock_timestamp() WHERE x.event_id = p_event;
  INSERT INTO marathon.platform_audit_events (actor_user_id, organization_id, action,
    resource_type, resource_id)
  VALUES (p_actor, e.organization_id,
    CASE WHEN p_hidden THEN 'event.hidden' ELSE 'event.shown' END, 'event', p_event);
  RETURN p_hidden;
END; $fn$;

-- The waiting or the public image of one event, for the admin's screen.
CREATE FUNCTION marathon.admin_event_review_image(p_actor uuid, p_event uuid, p_kind text,
  p_current boolean)
RETURNS TABLE (organization_id uuid, object_key text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY SELECT q.org, q.key FROM (
    SELECT e.organization_id AS org, CASE
      WHEN p_kind = 'logo' AND p_current THEN r.approved_logo_key
      WHEN p_kind = 'cover' AND p_current THEN r.approved_cover_key
      WHEN p_kind = 'logo' THEN e.logo_object_key
      WHEN p_kind = 'cover' THEN e.cover_object_key END AS key
    FROM marathon.events e LEFT JOIN marathon.event_reviews r ON r.event_id = e.id
    WHERE e.id = p_event) q WHERE q.key IS NOT NULL;
END; $fn$;

CREATE FUNCTION marathon.admin_event_owner_emails(p_actor uuid, p_event uuid)
RETURNS TABLE (event_name text, email text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY SELECT e.name, u.email_normalized FROM marathon.events e
    JOIN marathon.organization_memberships m ON m.organization_id = e.organization_id
    JOIN marathon.app_users u ON u.id = m.user_id
    WHERE e.id = p_event AND m.role = 'owner' AND m.status = 'active' AND u.status = 'active'
    ORDER BY m.created_at, m.id LIMIT 10;
END; $fn$;

-- The hidden and listing state for the admin event pages (at most 101 ids, one page).
CREATE FUNCTION marathon.admin_event_review_states(p_actor uuid, p_event_ids uuid[])
RETURNS TABLE (event_id uuid, hidden boolean, listing_status text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY SELECT e.id, r.hidden_at IS NOT NULL, coalesce(r.listing_status,
      CASE WHEN e.status = 'published' THEN 'approved' ELSE 'none' END)
    FROM marathon.events e LEFT JOIN marathon.event_reviews r ON r.event_id = e.id
    WHERE array_ndims(p_event_ids) = 1 AND e.id = ANY (p_event_ids[1:101]);
END; $fn$;

-- Public reads. The same columns, order and refusals as 0005 and 0035, plus the review. A
-- caller with a tenant setting is refused: the tenant policy would otherwise also match.
CREATE FUNCTION marathon.public_directory_page(
  p_query text, p_starts_from timestamptz, p_starts_before timestamptz,
  p_after_starts_at timestamptz, p_after_id uuid, p_limit integer)
RETURNS TABLE (id uuid, slug text, name text, starts_at timestamptz, timezone_name text,
  location_label text, gallery_mode text, published_at timestamptz, brand_primary_color text,
  organization_slug text, organization_name text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF coalesce(current_setting('marathon.organization_id', true), '') <> '' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT e.id, e.slug, e.name, e.starts_at, e.timezone_name, e.location_label,
         e.gallery_mode, e.published_at, e.brand_primary_color, o.slug, o.name
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  LEFT JOIN marathon.event_reviews AS r ON r.event_id = e.id
  WHERE e.status = 'published' AND o.status = 'active'
    AND (r.event_id IS NULL OR (r.listing_status = 'approved' AND r.hidden_at IS NULL))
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
END; $fn$;

CREATE FUNCTION marathon.public_visible_event(p_event_id uuid)
RETURNS TABLE (id uuid, slug text, name text, starts_at timestamptz, timezone_name text,
  location_label text, gallery_mode text, published_at timestamptz, brand_primary_color text,
  organization_slug text, organization_name text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF coalesce(current_setting('marathon.organization_id', true), '') <> '' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT e.id, e.slug, e.name, e.starts_at, e.timezone_name, e.location_label,
         e.gallery_mode, e.published_at, e.brand_primary_color, o.slug, o.name
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  LEFT JOIN marathon.event_reviews AS r ON r.event_id = e.id
  WHERE e.id = p_event_id AND e.status = 'published' AND o.status = 'active'
    AND r.hidden_at IS NULL;
END; $fn$;

CREATE FUNCTION marathon.public_approved_branding(p_event_ids uuid[])
RETURNS TABLE (event_id uuid, logo_version text, cover_version text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF coalesce(current_setting('marathon.organization_id', true), '') <> '' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT e.id,
    left(md5(CASE WHEN r.event_id IS NULL THEN e.logo_object_key
      ELSE r.approved_logo_key END), 16),
    left(md5(CASE WHEN r.event_id IS NULL THEN e.cover_object_key
      ELSE r.approved_cover_key END), 16)
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  LEFT JOIN marathon.event_reviews AS r ON r.event_id = e.id
  WHERE array_ndims(p_event_ids) = 1 AND e.id = ANY (p_event_ids[1:100])
    AND e.status = 'published' AND o.status = 'active' AND r.hidden_at IS NULL;
END; $fn$;

CREATE FUNCTION marathon.public_approved_branding_object(p_event_id uuid, p_kind text)
RETURNS TABLE (organization_id uuid, object_key text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF coalesce(current_setting('marathon.organization_id', true), '') <> '' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY SELECT q.org, q.key FROM (
    SELECT e.organization_id AS org, CASE
      WHEN p_kind = 'logo' AND r.event_id IS NULL THEN e.logo_object_key
      WHEN p_kind = 'logo' THEN r.approved_logo_key
      WHEN p_kind = 'cover' AND r.event_id IS NULL THEN e.cover_object_key
      WHEN p_kind = 'cover' THEN r.approved_cover_key END AS key
    FROM marathon.events AS e
    JOIN marathon.organizations AS o ON o.id = e.organization_id
    LEFT JOIN marathon.event_reviews AS r ON r.event_id = e.id
    WHERE e.id = p_event_id AND e.status = 'published' AND o.status = 'active'
      AND r.hidden_at IS NULL) q WHERE q.key IS NOT NULL;
END; $fn$;

-- As participant_event_organization (0018), without hidden events: no new sign-in code or
-- session. Open sessions are refused by the API's own check of the same column.
CREATE FUNCTION marathon.participant_visible_event_organization(p_event_id uuid)
RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
  SELECT e.organization_id
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  LEFT JOIN marathon.event_reviews AS r ON r.event_id = e.id
  WHERE e.id = p_event_id AND e.status = 'published' AND o.status = 'active'
    AND r.hidden_at IS NULL;
$fn$;

-- Ownership transfer requires CREATE temporarily, immediately revoked (as in 0005 and 0036).
DO $ownership$
DECLARE f text;
BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver,
    marathon_public_directory_resolver;
  FOREACH f IN ARRAY ARRAY['record_event_review()', 'admin_event_review_queue(uuid)',
    'admin_review_event(uuid,uuid,text,text,boolean,text,text)',
    'admin_set_event_hidden(uuid,uuid,boolean)',
    'admin_event_review_image(uuid,uuid,text,boolean)', 'admin_event_owner_emails(uuid,uuid)',
    'admin_event_review_states(uuid,uuid[])'] LOOP
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    IF f <> 'record_event_review()' THEN
      EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO marathon_identity_role';
    END IF;
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_platform_admin_resolver';
  END LOOP;
  FOREACH f IN ARRAY ARRAY[
    'public_directory_page(text,timestamptz,timestamptz,timestamptz,uuid,integer)',
    'public_visible_event(uuid)', 'public_approved_branding(uuid[])',
    'public_approved_branding_object(uuid,text)',
    'participant_visible_event_organization(uuid)'] LOOP
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO ' || CASE
      WHEN f LIKE 'participant%' THEN 'marathon_app_role' ELSE 'marathon_public_role' END;
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_public_directory_resolver';
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver,
    marathon_public_directory_resolver;
END; $ownership$;
