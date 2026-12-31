-- P6-065: daily totals for the platform admin's Statistics page. Forward only and additive.
--
-- marathon.daily_statistics holds counts per day and nothing else: no visitor, runner,
-- registration, address, cookie or exact time. No runtime role can read or write it. The API
-- adds one to a total through count_statistic, which accepts only the listed kinds and only
-- published events, and platform admins read it through admin_statistics.
-- Days are Pakistan days (Asia/Karachi), as the page says.
CREATE TABLE marathon.daily_statistics (
  day date NOT NULL,
  metric text NOT NULL CHECK (metric IN ('visit','event_page','sign_in','gallery')),
  event_id uuid REFERENCES marathon.events(id) ON DELETE CASCADE,
  source text CHECK (source IN ('instagram','google','facebook','other','unknown')),
  total bigint NOT NULL CHECK (total > 0),
  CHECK ((metric = 'visit') = (event_id IS NULL)),
  CHECK ((metric IN ('visit','event_page')) = (source IS NOT NULL)),
  UNIQUE NULLS NOT DISTINCT (day, metric, event_id, source)
);
CREATE INDEX daily_statistics_by_event ON marathon.daily_statistics(event_id, day);
ALTER TABLE marathon.daily_statistics ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.daily_statistics FORCE ROW LEVEL SECURITY;
REVOKE ALL ON marathon.daily_statistics FROM PUBLIC, marathon_app_role, marathon_worker_role,
  marathon_public_role, marathon_identity_role;
GRANT SELECT, INSERT, UPDATE (total) ON marathon.daily_statistics
  TO marathon_platform_admin_resolver;
CREATE POLICY platform_statistics_read ON marathon.daily_statistics FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
CREATE POLICY platform_statistics_add ON marathon.daily_statistics FOR INSERT
  TO marathon_platform_admin_resolver WITH CHECK (true);
CREATE POLICY platform_statistics_count ON marathon.daily_statistics FOR UPDATE
  TO marathon_platform_admin_resolver USING (true) WITH CHECK (true);

-- Orders started and paid come from the orders themselves; 0036 gave the other columns.
GRANT SELECT (created_at, paid_at) ON marathon.orders TO marathon_platform_admin_resolver;

-- Adds one. Returns false, and counts nothing, for an event that is not public.
CREATE FUNCTION marathon.count_statistic(p_metric text, p_event uuid, p_source text)
RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF p_event IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM marathon.events e JOIN marathon.organizations o ON o.id = e.organization_id
     WHERE e.id = p_event AND e.status = 'published' AND o.status = 'active') THEN
    RETURN false;
  END IF;
  INSERT INTO marathon.daily_statistics AS s (day, metric, event_id, source, total)
  VALUES ((now() AT TIME ZONE 'Asia/Karachi')::date, p_metric, p_event, p_source, 1)
  ON CONFLICT (day, metric, event_id, source) DO UPDATE SET total = s.total + 1;
  RETURN true;
END; $fn$;

-- The last p_days days, for the whole platform or one event. Days before the first counted one
-- are left out, so orders are never compared with visits nobody counted. For one event, visits
-- are the openings of its page. Test-mode and free orders are not counted as buying.
CREATE FUNCTION marathon.admin_statistics(p_actor uuid, p_days integer, p_event uuid DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE
  result jsonb;
  last_day date := (now() AT TIME ZONE 'Asia/Karachi')::date;
  since date;
  first_day date;
  visit_metric text := CASE WHEN p_event IS NULL THEN 'visit' ELSE 'event_page' END;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF p_days IS NULL OR p_days NOT BETWEEN 1 AND 366 THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE = '22023';
  END IF;
  IF p_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM marathon.events e WHERE e.id = p_event) THEN
    RAISE EXCEPTION 'not found' USING ERRCODE = 'P0002';
  END IF;
  SELECT min(s.day) INTO since FROM marathon.daily_statistics s;
  IF since IS NOT NULL THEN  -- greatest() would skip the null
    first_day := greatest(last_day - (p_days - 1), since);
  END IF;
  WITH counted AS (
    SELECT s.day, s.metric, s.event_id, s.source, s.total FROM marathon.daily_statistics s
     WHERE since IS NOT NULL AND s.day BETWEEN first_day AND last_day
       AND (p_event IS NULL OR s.event_id = p_event)
  ), bought AS (
    SELECT o.event_id, o.paid_at IS NOT NULL AS paid
      FROM marathon.orders o JOIN marathon.merchant_accounts m
        ON m.organization_id = o.organization_id AND m.id = o.merchant_account_id
     WHERE since IS NOT NULL AND m.provider <> 'test' AND o.total_minor > 0
       AND o.created_at >= first_day::timestamp AT TIME ZONE 'Asia/Karachi'
       AND (p_event IS NULL OR o.event_id = p_event)
  ), per_event AS (
    SELECT c.event_id,
      coalesce(sum(c.total) FILTER (WHERE c.metric = 'event_page'), 0) AS visits,
      coalesce(sum(c.total) FILTER (WHERE c.metric = 'sign_in'), 0) AS sign_ins,
      coalesce(sum(c.total) FILTER (WHERE c.metric = 'gallery'), 0) AS galleries
      FROM counted c WHERE c.event_id IS NOT NULL GROUP BY c.event_id
  ), per_event_orders AS (
    SELECT b.event_id, count(*) FILTER (WHERE b.paid) AS orders_paid FROM bought b GROUP BY b.event_id
  )
  SELECT jsonb_build_object(
    'counting_since', since,
    'first_day', first_day,
    'last_day', last_day,
    'visits', (SELECT coalesce(sum(total), 0) FROM counted WHERE metric = visit_metric),
    'event_pages', (SELECT coalesce(sum(total), 0) FROM counted WHERE metric = 'event_page'),
    'sign_ins', (SELECT coalesce(sum(total), 0) FROM counted WHERE metric = 'sign_in'),
    'galleries', (SELECT coalesce(sum(total), 0) FROM counted WHERE metric = 'gallery'),
    'orders_started', (SELECT count(*) FROM bought),
    'orders_paid', (SELECT count(*) FROM bought WHERE paid),
    'days', CASE WHEN since IS NULL THEN '[]'::jsonb ELSE
      (SELECT jsonb_agg(jsonb_build_object('day', d.day, 'visits', d.visits) ORDER BY d.day) FROM (
        SELECT first_day + n AS day, coalesce(v.visits, 0) AS visits
          FROM generate_series(0, last_day - first_day) AS n
          LEFT JOIN (SELECT c.day, sum(c.total) AS visits FROM counted c
                      WHERE c.metric = visit_metric GROUP BY c.day) v ON v.day = first_day + n) d) END,
    'sources', coalesce((SELECT jsonb_object_agg(x.source, x.visits) FROM (
      SELECT c.source, sum(c.total) AS visits FROM counted c
       WHERE c.metric = visit_metric GROUP BY c.source) x), '{}'::jsonb),
    'events', coalesce((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.visits DESC, r.name, r.id) FROM (
      SELECT e.id, e.name, e.starts_at, e.timezone_name, coalesce(p.visits, 0) AS visits,
        coalesce(p.sign_ins, 0) AS sign_ins, coalesce(p.galleries, 0) AS galleries,
        coalesce(b.orders_paid, 0) AS orders_paid
        FROM marathon.events e LEFT JOIN per_event p ON p.event_id = e.id
        LEFT JOIN per_event_orders b ON b.event_id = e.id
       WHERE p.event_id IS NOT NULL OR b.event_id IS NOT NULL
       ORDER BY coalesce(p.visits, 0) DESC, e.name, e.id LIMIT 200) r), '[]'::jsonb),
    'choices', coalesce((SELECT jsonb_agg(jsonb_build_object('id', c.id, 'name', c.name)
        ORDER BY c.name, c.id) FROM (
      SELECT e.id, e.name FROM marathon.events e
       WHERE e.id = p_event OR EXISTS (
         SELECT 1 FROM marathon.daily_statistics s WHERE s.event_id = e.id)
       ORDER BY (e.id = p_event) IS TRUE DESC, e.name, e.id LIMIT 200) c), '[]'::jsonb)
  ) INTO result;
  RETURN result;
END; $fn$;

-- Ownership transfer requires CREATE temporarily, immediately revoked (as 0018 and 0036).
GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.count_statistic(text, uuid, text) OWNER TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_statistics(uuid, integer, uuid)
  OWNER TO marathon_platform_admin_resolver;
REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.count_statistic(text, uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.admin_statistics(uuid, integer, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.count_statistic(text, uuid, text) TO marathon_app_role;
GRANT EXECUTE ON FUNCTION marathon.admin_statistics(uuid, integer, uuid) TO marathon_identity_role;
