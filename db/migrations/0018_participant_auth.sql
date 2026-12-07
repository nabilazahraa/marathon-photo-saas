-- P4-001: participant email one-time-code login. Baseline v0.2 unchanged.
-- Adds only: one resolver function and one rate-limit store reached through one function.
--
-- 1. participant_event_organization(event): the organization of a published event of an
--    active organization, so the login request can open a tenant transaction for the event
--    the participant chose. Owned by the existing public directory resolver (migration
--    0005), which already sees exactly published events and active organizations.
--    Executable by the app role only.
-- 2. participant_auth_rate_limits: fixed-window counters keyed by a 32-byte keyed hash.
--    Keys are HMACs computed by the API, so the table holds no email, address or bib.
--    No tenant role has any grant on it; the app role calls participant_auth_rate_hit,
--    owned by a dedicated NOLOGIN role whose policy covers only this table.

DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'marathon_participant_rate_limiter') THEN
    CREATE ROLE marathon_participant_rate_limiter NOLOGIN NOBYPASSRLS NOSUPERUSER;
  END IF;
  -- Same guard as 0017: neither role may log in or hold elevated attributes, neither may
  -- be a member of anything, and the only membership in either is the hosted
  -- initializer's own automatic grant from creating it.
  IF EXISTS (SELECT 1 FROM pg_roles
             WHERE rolname IN ('marathon_participant_rate_limiter',
                               'marathon_public_directory_resolver')
               AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb
                    OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member IN ('marathon_participant_rate_limiter'::regrole,
                   'marathon_public_directory_resolver'::regrole) OR
      (m.roleid IN ('marathon_participant_rate_limiter'::regrole,
                    'marathon_public_directory_resolver'::regrole) AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN
    RAISE EXCEPTION 'unsafe participant auth role';
  END IF;
END;
$roles$;

CREATE FUNCTION marathon.participant_event_organization(p_event_id uuid)
RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
  SELECT e.organization_id
  FROM marathon.events AS e
  JOIN marathon.organizations AS o ON o.id = e.organization_id
  WHERE e.id = p_event_id AND e.status = 'published' AND o.status = 'active';
$function$;

CREATE TABLE marathon.participant_auth_rate_limits (
  bucket_key BYTEA NOT NULL CHECK (octet_length(bucket_key) = 32),
  window_start TIMESTAMPTZ NOT NULL,
  hits INTEGER NOT NULL CHECK (hits > 0),
  PRIMARY KEY (bucket_key, window_start)
);
CREATE INDEX participant_auth_rate_limits_by_window
  ON marathon.participant_auth_rate_limits(window_start);

ALTER TABLE marathon.participant_auth_rate_limits ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.participant_auth_rate_limits FORCE ROW LEVEL SECURITY;
REVOKE ALL ON marathon.participant_auth_rate_limits FROM PUBLIC;
REVOKE ALL ON marathon.participant_auth_rate_limits FROM marathon_app_role, marathon_worker_role,
  marathon_public_role, marathon_identity_role;
GRANT USAGE ON SCHEMA marathon TO marathon_participant_rate_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON marathon.participant_auth_rate_limits
  TO marathon_participant_rate_limiter;
CREATE POLICY participant_rate_limiter_only ON marathon.participant_auth_rate_limits
  FOR ALL TO marathon_participant_rate_limiter USING (true) WITH CHECK (true);

-- Counts one hit for p_bucket in the current fixed window of p_window_seconds and returns
-- whether the window's count is still within p_limit. Hits past the limit are still
-- counted (capped), so a caller cannot reset a window by retrying. Expired windows older
-- than one day are removed a few at a time.
CREATE FUNCTION marathon.participant_auth_rate_hit(
  p_bucket bytea, p_window_seconds integer, p_limit integer)
RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = marathon, pg_temp
AS $function$
DECLARE
  v_window timestamptz;
  v_hits integer;
BEGIN
  IF p_bucket IS NULL OR octet_length(p_bucket) <> 32
     OR p_window_seconds IS NULL OR p_window_seconds < 1 OR p_window_seconds > 86400
     OR p_limit IS NULL OR p_limit < 1 THEN
    RAISE EXCEPTION 'invalid rate limit request' USING ERRCODE = '22023';
  END IF;
  v_window := to_timestamp(
    floor(extract(epoch FROM clock_timestamp()) / p_window_seconds) * p_window_seconds);
  INSERT INTO marathon.participant_auth_rate_limits AS r (bucket_key, window_start, hits)
  VALUES (p_bucket, v_window, 1)
  ON CONFLICT (bucket_key, window_start)
  DO UPDATE SET hits = least(r.hits + 1, 1000000)
  RETURNING r.hits INTO v_hits;
  DELETE FROM marathon.participant_auth_rate_limits
   WHERE ctid IN (SELECT ctid FROM marathon.participant_auth_rate_limits
                   WHERE window_start < clock_timestamp() - interval '1 day'
                   LIMIT 20);
  RETURN v_hits <= p_limit;
END;
$function$;

-- Ownership transfer requires CREATE temporarily, immediately revoked.
GRANT CREATE ON SCHEMA marathon TO marathon_public_directory_resolver,
  marathon_participant_rate_limiter;
ALTER FUNCTION marathon.participant_event_organization(uuid)
  OWNER TO marathon_public_directory_resolver;
ALTER FUNCTION marathon.participant_auth_rate_hit(bytea, integer, integer)
  OWNER TO marathon_participant_rate_limiter;
REVOKE CREATE ON SCHEMA marathon FROM marathon_public_directory_resolver,
  marathon_participant_rate_limiter;

REVOKE ALL ON FUNCTION marathon.participant_event_organization(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.participant_auth_rate_hit(bytea, integer, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.participant_event_organization(uuid) TO marathon_app_role;
GRANT EXECUTE ON FUNCTION marathon.participant_auth_rate_hit(bytea, integer, integer)
  TO marathon_app_role;
