-- 0041 P6-069: "your photos are ready" emails. Forward only and additive.
--
-- 1. photo_emails: one row per address of an event, so nobody is told twice, even when a runner
--    is removed from the roster and added again. Tenant rows under forced RLS. The address is
--    kept as a SHA-256 key, never as text; a corrected address has another key, so the right
--    person still gets the email. Rows go with their registration. There is no message text,
--    link or provider reply.
-- 2. photo_email_stops: addresses that asked for no more of these emails, from any organizer.
--    Keys only.
-- 3. photo_email_settings: one row with the most of these emails the platform sends in a day.
--    It starts at 0, so nothing is sent until a platform admin sets a number, and it keeps
--    room in the email provider's daily quota for sign-in codes. Days are Pakistan days.
--    It also holds the key that signs the stop links, made here and used for nothing else: the
--    API's own signing key can then be changed without breaking links in emails already sent.
-- No runtime role can read or write tables 2 and 3: the API reaches them only through the
-- functions below. Sign-in codes are not affected by any of this.

CREATE TABLE marathon.photo_emails (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  address_key bytea NOT NULL CHECK (octet_length(address_key) = 32),
  registration_id uuid NOT NULL,
  -- sending: taken by a send that has not written how it ended, and never will if it died.
  -- unsure: the provider's answer got lost, so the email may or may not have gone out.
  -- released: taken by a send that ended early; this one was not sent.
  status text NOT NULL CHECK (status IN ('sending','sent','failed','unsure','released')),
  -- Sends whose outcome was written, so a released one has none.
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
  photo_count integer NOT NULL CHECK (photo_count > 0),
  requested_by uuid NOT NULL REFERENCES marathon.app_users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, event_id, address_key),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id) ON DELETE CASCADE
);
-- For the cascade. The registration alone: an index that also began with the event could be
-- chosen for a look-up by address while the table has no statistics, and read a whole event.
CREATE INDEX photo_emails_by_registration ON marathon.photo_emails (registration_id);
ALTER TABLE marathon.photo_emails ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_emails FORCE ROW LEVEL SECURITY;
REVOKE ALL ON marathon.photo_emails FROM PUBLIC, marathon_app_role, marathon_worker_role,
  marathon_public_role, marathon_identity_role;
GRANT SELECT, INSERT ON marathon.photo_emails TO marathon_app_role;
GRANT UPDATE (registration_id, status, attempts, photo_count, requested_by, updated_at)
  ON marathon.photo_emails TO marathon_app_role;
CREATE POLICY tenant_isolation ON marathon.photo_emails TO marathon_app_role
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);

CREATE TABLE marathon.photo_email_stops (
  address_key bytea PRIMARY KEY CHECK (octet_length(address_key) = 32),
  stopped_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE marathon.photo_email_settings (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  daily_limit integer NOT NULL DEFAULT 0 CHECK (daily_limit BETWEEN 0 AND 20000),
  used_on date NOT NULL DEFAULT '2027-01-01',
  used integer NOT NULL DEFAULT 0 CHECK (used >= 0),
  link_key bytea NOT NULL CHECK (octet_length(link_key) = 32) DEFAULT sha256(
    uuid_send(gen_random_uuid()) || uuid_send(gen_random_uuid()) || uuid_send(gen_random_uuid())),
  updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO marathon.photo_email_settings DEFAULT VALUES;

ALTER TABLE marathon.photo_email_stops ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_email_stops FORCE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_email_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_email_settings FORCE ROW LEVEL SECURITY;
REVOKE ALL ON marathon.photo_email_stops, marathon.photo_email_settings FROM PUBLIC,
  marathon_app_role, marathon_worker_role, marathon_public_role, marathon_identity_role;
GRANT SELECT, INSERT ON marathon.photo_email_stops TO marathon_platform_admin_resolver;
GRANT SELECT, UPDATE (daily_limit, used_on, used, updated_at)
  ON marathon.photo_email_settings TO marathon_platform_admin_resolver;
CREATE POLICY platform_stops_read ON marathon.photo_email_stops FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
CREATE POLICY platform_stops_add ON marathon.photo_email_stops FOR INSERT
  TO marathon_platform_admin_resolver WITH CHECK (true);
CREATE POLICY platform_settings_read ON marathon.photo_email_settings FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
CREATE POLICY platform_settings_change ON marathon.photo_email_settings FOR UPDATE
  TO marathon_platform_admin_resolver USING (true) WITH CHECK (true);

CREATE FUNCTION marathon.stop_photo_emails(p_key bytea)
RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
  INSERT INTO marathon.photo_email_stops (address_key) VALUES (p_key)
  ON CONFLICT (address_key) DO NOTHING;
$fn$;

-- Which of the keys the caller already holds have stopped. It lists no others.
CREATE FUNCTION marathon.stopped_photo_emails(p_keys bytea[])
RETURNS SETOF bytea LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
  SELECT s.address_key FROM marathon.photo_email_stops s WHERE s.address_key = ANY (p_keys);
$fn$;

-- Whoever has this key can make links that stop these emails, and nothing else.
CREATE FUNCTION marathon.photo_email_link_key()
RETURNS bytea LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
  SELECT s.link_key FROM marathon.photo_email_settings s;
$fn$;

-- For the organizer's page: whether these emails are on, and whether today's are used up.
CREATE FUNCTION marathon.photo_email_allowance()
RETURNS TABLE (daily_limit integer, left_today integer)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
  SELECT s.daily_limit, greatest(s.daily_limit - CASE
    WHEN s.used_on = (now() AT TIME ZONE 'Asia/Karachi')::date THEN s.used ELSE 0 END, 0)
  FROM marathon.photo_email_settings s;
$fn$;

-- Takes one of today's emails, just before it is sent; false when none is left. The row lock
-- makes sends at the same moment wait for each other, so together they cannot pass the limit.
CREATE FUNCTION marathon.take_photo_email()
RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE
  s marathon.photo_email_settings%ROWTYPE;
  today date := (clock_timestamp() AT TIME ZONE 'Asia/Karachi')::date;
  already integer;
BEGIN
  SELECT * INTO STRICT s FROM marathon.photo_email_settings FOR UPDATE;
  already := CASE WHEN s.used_on = today THEN s.used ELSE 0 END;
  IF already >= s.daily_limit THEN RETURN false; END IF;
  UPDATE marathon.photo_email_settings SET used = already + 1, used_on = today;
  RETURN true;
END; $fn$;

CREATE FUNCTION marathon.admin_photo_email_settings(p_actor uuid)
RETURNS TABLE (daily_limit integer, used_today integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  RETURN QUERY SELECT s.daily_limit, CASE
    WHEN s.used_on = (now() AT TIME ZONE 'Asia/Karachi')::date THEN s.used ELSE 0 END
    FROM marathon.photo_email_settings s;
END; $fn$;

CREATE FUNCTION marathon.admin_set_photo_email_limit(p_actor uuid, p_limit integer)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE was integer;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  PERFORM 1 FROM marathon.app_users u JOIN marathon.platform_admins a ON a.user_id = u.id
    WHERE u.id = p_actor AND u.status = 'active' AND a.status = 'active' FOR SHARE OF u, a;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE = '42501'; END IF;
  IF p_limit IS NULL OR p_limit NOT BETWEEN 0 AND 20000 THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE = '22023';
  END IF;
  SELECT s.daily_limit INTO STRICT was FROM marathon.photo_email_settings s FOR UPDATE;
  IF was = p_limit THEN RETURN; END IF;
  UPDATE marathon.photo_email_settings SET daily_limit = p_limit, updated_at = clock_timestamp();
  INSERT INTO marathon.platform_audit_events (actor_user_id, action, resource_type, safe_metadata)
  VALUES (p_actor, 'photo_emails.limit_changed', 'photo_email_settings',
    jsonb_build_object('from', was, 'to', p_limit));
END; $fn$;

-- Ownership transfer requires CREATE temporarily, immediately revoked (as 0039 and 0040).
DO $ownership$
DECLARE f text;
BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver;
  FOREACH f IN ARRAY ARRAY['stop_photo_emails(bytea)', 'stopped_photo_emails(bytea[])',
    'photo_email_link_key()', 'photo_email_allowance()', 'take_photo_email()',
    'admin_photo_email_settings(uuid)', 'admin_set_photo_email_limit(uuid,integer)'] LOOP
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO ' || CASE
      WHEN f LIKE 'admin%' THEN 'marathon_identity_role' ELSE 'marathon_app_role' END;
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_platform_admin_resolver';
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver;
END; $ownership$;
