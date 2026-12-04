-- 0017 P3-021 photo deletion (decision #14 / S10, FR-ORG-06, FR-OPS-03). Forward only.
-- Frozen v0.2 and migrations 0001-0016 are unchanged. Owner decisions (nabilazahraa,
-- 3 Dec 2026): organization owners/admins delete; deletion is irreversible; usage is kept;
-- only a platform admin may reverse usage (one reversed_original per photo), which also
-- tombstones the photo. Further owner decisions (4 Dec 2026, retention_deletion): the
-- preview worker records each variant key before upload so the purge removes every
-- copy; the purge sweeps every event with due deletions; commerce rows (order items,
-- download entitlements and events) stay visible after deletion.
-- Independent security review and full QA found two Mediums, fixed here; re-check open.
--
-- No tenant role gains DELETE. A deletion is a tombstone row in photo_deletions:
--   * restrictive RLS hides the photo and every photo-scoped row from the API and public
--     roles (usage events and upload validation history stay visible);
--   * the worker skips processing, and its scheduled sweep purges the original and all
--     recorded variants through the fenced functions below;
--   * tombstone identity columns are immutable and no role may delete them.

DO $role$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_photo_deletion') THEN
    CREATE ROLE marathon_photo_deletion NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_photo_deletion' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_photo_deletion'::regrole OR
      (m.roleid='marathon_photo_deletion'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe photo deletion authority'; END IF;
END; $role$;

CREATE TABLE marathon.photo_deletions (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  photo_id uuid NOT NULL,
  source text NOT NULL CHECK (source IN ('organizer','platform_admin')),
  deleted_by_user_id uuid NOT NULL REFERENCES marathon.app_users(id),
  deleted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  purge_status text NOT NULL DEFAULT 'pending'
    CHECK (purge_status IN ('pending','running','completed','dead_letter')),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 5),
  next_attempt_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  lease_token uuid,
  lease_expires_at timestamptz,
  last_error_code text CHECK (last_error_code IN ('provider_unavailable','retries_exhausted',
    'key_out_of_scope','preview_in_progress')),
  purged_at timestamptz,
  PRIMARY KEY (organization_id, event_id, photo_id),
  UNIQUE (photo_id),
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id),
  CHECK ((lease_token IS NULL) = (lease_expires_at IS NULL)),
  CHECK ((purge_status = 'running') = (lease_token IS NOT NULL)),
  CHECK ((purge_status = 'completed') = (purged_at IS NOT NULL))
);
ALTER TABLE marathon.photo_deletions ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_deletions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.photo_deletions
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
-- The API may only create organizer tombstones with default purge state.
CREATE POLICY organizer_tombstone_only ON marathon.photo_deletions AS RESTRICTIVE
  FOR INSERT TO marathon_app_role WITH CHECK (source = 'organizer');
CREATE INDEX photo_deletions_purge_due ON marathon.photo_deletions
  (organization_id, event_id, next_attempt_at, photo_id)
  WHERE purge_status IN ('pending','running');
CREATE INDEX photo_deletions_tenant_photo ON marathon.photo_deletions (organization_id, photo_id);

-- Tombstone identity is immutable; only purge bookkeeping may change, and never backwards.
CREATE FUNCTION marathon.guard_photo_deletion() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF (NEW.organization_id, NEW.event_id, NEW.photo_id, NEW.source, NEW.deleted_by_user_id,
      NEW.deleted_at) IS DISTINCT FROM (OLD.organization_id, OLD.event_id, OLD.photo_id,
      OLD.source, OLD.deleted_by_user_id, OLD.deleted_at)
    OR OLD.purge_status = 'completed' THEN
    RAISE EXCEPTION 'photo deletion is immutable' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END; $fn$;
CREATE TRIGGER guard_photo_deletion BEFORE UPDATE ON marathon.photo_deletions
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_photo_deletion();

REVOKE ALL ON marathon.photo_deletions FROM PUBLIC, marathon_app_role, marathon_identity_role,
  marathon_public_role, marathon_worker_role;
GRANT SELECT (organization_id, event_id, photo_id),
  INSERT (organization_id, event_id, photo_id, source, deleted_by_user_id)
  ON marathon.photo_deletions TO marathon_app_role;
GRANT SELECT (organization_id, event_id, photo_id) ON marathon.photo_deletions
  TO marathon_worker_role, marathon_public_role;

-- Variant upload ledger (M-1): the preview worker commits each intended variant key here
-- before uploading, so the purge also removes copies whose result row was never written
-- (failed commit, lost lease, or a re-render with different bytes). Insert-only.
CREATE TABLE marathon.photo_variant_uploads (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  photo_id uuid NOT NULL,
  object_key text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (organization_id, event_id, object_key),
  -- No runtime role can delete photos; the cascade only serves superuser test teardown.
  FOREIGN KEY (organization_id, event_id, photo_id)
    REFERENCES marathon.photos(organization_id, event_id, id) ON DELETE CASCADE,
  CHECK (object_key ~ ('^(previews|thumbnails)/' || organization_id::text || '/'
    || event_id::text || '/[0-9a-f]{32}\.jpg$'))
);
ALTER TABLE marathon.photo_variant_uploads ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_variant_uploads FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.photo_variant_uploads
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
CREATE INDEX photo_variant_uploads_photo ON marathon.photo_variant_uploads
  (organization_id, event_id, photo_id);
REVOKE ALL ON marathon.photo_variant_uploads FROM PUBLIC, marathon_app_role,
  marathon_identity_role, marathon_public_role, marathon_worker_role;
GRANT INSERT (organization_id, event_id, photo_id, object_key)
  ON marathon.photo_variant_uploads TO marathon_worker_role;

-- Hidden everywhere: API and participant roles never see a deleted photo or its derived
-- rows. Usage events stay visible (organizer deletion keeps usage), upload validation
-- history stays visible to its uploader, and commerce rows (order items, download
-- entitlements and events) stay visible for financial reconciliation (owner, 4 Dec 2026);
-- the purged files cannot be downloaded. The worker is deliberately not restricted: it
-- must see tombstoned photos to skip work and purge storage.
DO $hide$ DECLARE t text; BEGIN
  EXECUTE 'CREATE POLICY deleted_photo_hidden ON marathon.photos AS RESTRICTIVE '
    || 'TO marathon_app_role, marathon_public_role '
    || 'USING (NOT EXISTS (SELECT 1 FROM marathon.photo_deletions d '
    || 'WHERE d.organization_id = photos.organization_id AND d.photo_id = photos.id)) '
    || 'WITH CHECK (NOT EXISTS (SELECT 1 FROM marathon.photo_deletions d '
    || 'WHERE d.organization_id = photos.organization_id AND d.photo_id = photos.id))';
  FOREACH t IN ARRAY ARRAY['photo_variants','photo_processing_jobs',
    'photo_registration_matches','photo_match_evidence','photo_bib_evaluations',
    'photo_bib_snapshots','detected_bibs','detected_faces','bib_rematch_jobs',
    'photo_variant_uploads'] LOOP
    IF NOT EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'marathon' AND c.relname = t AND c.relrowsecurity)
      OR NOT EXISTS (SELECT FROM information_schema.columns
        WHERE table_schema = 'marathon' AND table_name = t AND column_name = 'organization_id')
      OR NOT EXISTS (SELECT FROM information_schema.columns
        WHERE table_schema = 'marathon' AND table_name = t AND column_name = 'photo_id') THEN
      RAISE EXCEPTION 'deleted-photo policy prerequisites missing for %', t;
    END IF;
    EXECUTE format('CREATE POLICY deleted_photo_hidden ON marathon.%1$I AS RESTRICTIVE '
      || 'TO marathon_app_role, marathon_public_role '
      || 'USING (NOT EXISTS (SELECT 1 FROM marathon.photo_deletions d '
      || 'WHERE d.organization_id = %1$I.organization_id AND d.photo_id = %1$I.photo_id)) '
      || 'WITH CHECK (NOT EXISTS (SELECT 1 FROM marathon.photo_deletions d '
      || 'WHERE d.organization_id = %1$I.organization_id AND d.photo_id = %1$I.photo_id))', t);
  END LOOP;
END; $hide$;

-- Definer authority: minimal columns for purge and platform reversal.
GRANT USAGE ON SCHEMA marathon TO marathon_photo_deletion;
GRANT SELECT, INSERT (organization_id, event_id, photo_id, source, deleted_by_user_id),
  UPDATE (purge_status, attempt_count, next_attempt_at, lease_token, lease_expires_at,
    last_error_code, purged_at)
  ON marathon.photo_deletions TO marathon_photo_deletion;
GRANT SELECT (id, organization_id, event_id, original_object_key) ON marathon.photos
  TO marathon_photo_deletion;
-- Platform reversal resolves a photo's tenant before setting context (as 0014 does for
-- failed jobs). Only the reviewed definer functions run as this NOLOGIN role.
CREATE POLICY photo_deletion_resolve ON marathon.photos FOR SELECT
  TO marathon_photo_deletion USING (true);
GRANT SELECT (organization_id, event_id, photo_id, private_object_key)
  ON marathon.photo_variants TO marathon_photo_deletion;
GRANT SELECT (organization_id, event_id, photo_id, object_key)
  ON marathon.photo_variant_uploads TO marathon_photo_deletion;
-- The scheduled sweep lists due (organization, event) pairs across tenants; every other
-- definer statement filters by the transaction's own organization explicitly.
CREATE POLICY photo_deletion_scopes ON marathon.photo_deletions FOR SELECT
  TO marathon_photo_deletion USING (true);
-- Reversal locks the photo row first (same order as organizer deletion, no deadlock).
-- FOR UPDATE needs UPDATE on one column and a permissive UPDATE policy (the lock is taken
-- before tenant context is set). Permissive WITH CHECK clauses are OR'd with tenant
-- isolation, so a restrictive policy is what refuses any actual update by this role.
GRANT UPDATE (id) ON marathon.photos TO marathon_photo_deletion;
CREATE POLICY photo_deletion_lock ON marathon.photos FOR UPDATE
  TO marathon_photo_deletion USING (true) WITH CHECK (false);
CREATE POLICY photo_deletion_no_update ON marathon.photos AS RESTRICTIVE FOR UPDATE
  TO marathon_photo_deletion USING (true) WITH CHECK (false);
GRANT SELECT (organization_id, event_id, photo_id, job_kind, status)
  ON marathon.photo_processing_jobs TO marathon_photo_deletion;
GRANT SELECT (organization_id, event_id, photo_id, usage_kind),
  INSERT (organization_id, event_id, photo_id, usage_kind, photo_delta)
  ON marathon.photo_usage_events TO marathon_photo_deletion;
CREATE POLICY photo_deletion_reversal_only ON marathon.photo_usage_events AS RESTRICTIVE
  FOR INSERT TO marathon_photo_deletion
  WITH CHECK (usage_kind = 'reversed_original' AND photo_delta = -1);
-- The worker's existing INSERT (accepted usage) must not be able to reverse billing: for
-- every role, only the platform-admin reversal definer may write reversed_original.
CREATE POLICY reversal_requires_platform_admin ON marathon.photo_usage_events AS RESTRICTIVE
  FOR INSERT
  WITH CHECK (usage_kind = 'accepted_original' OR current_user = 'marathon_photo_deletion');
GRANT INSERT (actor_user_id, organization_id, action, resource_type, resource_id, safe_metadata)
  ON marathon.platform_audit_events TO marathon_photo_deletion;
CREATE POLICY photo_deletion_audit ON marathon.platform_audit_events FOR INSERT
  TO marathon_photo_deletion
  WITH CHECK (action IN ('photo.deleted','photo.usage_reversed') AND resource_type = 'photo');
-- Own platform-admin gate (P3-014's lock function keeps its exact ACL). FOR SHARE needs
-- UPDATE on one column; the read-only lock policy refuses any actual update.
GRANT EXECUTE ON FUNCTION marathon.assert_platform_admin(uuid) TO marathon_photo_deletion;
GRANT SELECT (id, status), UPDATE (id) ON marathon.app_users TO marathon_photo_deletion;
GRANT SELECT (user_id, status), UPDATE (user_id) ON marathon.platform_admins
  TO marathon_photo_deletion;
CREATE POLICY photo_deletion_admin_identity ON marathon.platform_admins FOR SELECT
  TO marathon_photo_deletion USING (true);
CREATE POLICY photo_deletion_admin_identity_lock ON marathon.platform_admins FOR UPDATE
  TO marathon_photo_deletion USING (true) WITH CHECK (false);

-- Worker sweep: claim one due tombstone (commit before provider calls). A tombstone
-- waits, without spending an attempt, while its photo still has a preview job in flight:
-- that job may PUT variants whose keys are recorded only when it completes.
CREATE FUNCTION marathon.claim_photo_purge(p_event uuid, p_token uuid)
RETURNS TABLE(photo_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE org uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  d record;
BEGIN
  IF org IS NULL OR p_event IS NULL OR p_token IS NULL THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  UPDATE marathon.photo_deletions x SET purge_status = 'dead_letter',
    last_error_code = 'retries_exhausted', lease_token = NULL, lease_expires_at = NULL
  WHERE (x.organization_id, x.event_id, x.photo_id) IN (
    SELECT y.organization_id, y.event_id, y.photo_id FROM marathon.photo_deletions y
    WHERE y.organization_id = org AND y.event_id = p_event AND y.attempt_count >= 5
      AND (y.purge_status = 'pending'
        OR y.purge_status = 'running' AND y.lease_expires_at <= clock_timestamp())
    FOR UPDATE SKIP LOCKED);
  FOR d IN SELECT x.photo_id AS id FROM marathon.photo_deletions x
    WHERE x.organization_id = org AND x.event_id = p_event AND x.attempt_count < 5
      AND x.next_attempt_at <= clock_timestamp()
      AND (x.purge_status = 'pending'
        OR x.purge_status = 'running' AND x.lease_expires_at <= clock_timestamp())
    ORDER BY x.next_attempt_at, x.photo_id
    LIMIT 100 FOR UPDATE SKIP LOCKED
  LOOP
    IF EXISTS (SELECT 1 FROM marathon.photo_processing_jobs j
        WHERE j.organization_id = org AND j.event_id = p_event AND j.photo_id = d.id
          AND j.job_kind = 'preview' AND j.status IN ('queued','running')) THEN
      -- A preview stuck for 12 hours would otherwise block the 24-hour target silently.
      UPDATE marathon.photo_deletions x
        SET next_attempt_at = clock_timestamp() + interval '5 minutes',
          purge_status = CASE WHEN x.deleted_at < clock_timestamp() - interval '12 hours'
            THEN 'dead_letter' WHEN x.purge_status = 'running' THEN 'pending'
            ELSE x.purge_status END,
          last_error_code = CASE WHEN x.deleted_at < clock_timestamp() - interval '12 hours'
            THEN 'preview_in_progress' ELSE x.last_error_code END,
          lease_token = NULL, lease_expires_at = NULL
      WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = d.id;
      CONTINUE;
    END IF;
    UPDATE marathon.photo_deletions x SET purge_status = 'running',
      attempt_count = x.attempt_count + 1, lease_token = p_token,
      lease_expires_at = clock_timestamp() + interval '150 seconds'
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = d.id;
    photo_id := d.id;
    RETURN NEXT;
    RETURN;
  END LOOP;
END; $fn$;

-- Lock a held claim and return the exact server-held keys to remove: the original and
-- every recorded variant. The caller keeps this transaction (and row lock) open through
-- the provider deletions and the acknowledgement.
CREATE FUNCTION marathon.lock_photo_purge(p_event uuid, p_photo uuid, p_token uuid)
RETURNS TABLE(object_key text, object_kind text) LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE org uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
BEGIN
  IF org IS NULL OR p_event IS NULL OR p_photo IS NULL OR p_token IS NULL THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  PERFORM 1 FROM marathon.photo_deletions x
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = p_photo
      AND x.purge_status = 'running' AND x.lease_token = p_token
      AND x.lease_expires_at > clock_timestamp()
    FOR UPDATE;
  IF NOT FOUND THEN RETURN; END IF;
  IF EXISTS (SELECT 1 FROM marathon.photo_processing_jobs j
      WHERE j.organization_id = org AND j.event_id = p_event AND j.photo_id = p_photo
        AND j.job_kind = 'preview' AND j.status IN ('queued','running')) THEN
    RAISE EXCEPTION 'purge blocked' USING ERRCODE = '55P03';
  END IF;
  RETURN QUERY
    SELECT p.original_object_key, 'original'::text FROM marathon.photos p
      WHERE p.organization_id = org AND p.event_id = p_event AND p.id = p_photo
    UNION ALL
    SELECT v.private_object_key, 'variant'::text FROM marathon.photo_variants v
      WHERE v.organization_id = org AND v.event_id = p_event AND v.photo_id = p_photo
    UNION
    SELECT u.object_key, 'variant'::text FROM marathon.photo_variant_uploads u
      WHERE u.organization_id = org AND u.event_id = p_event AND u.photo_id = p_photo
    ORDER BY 2, 1;
END; $fn$;

-- Acknowledge a held claim. Retry backoff: 5, 20, 80 and 240 minutes (about 6 hours in
-- total, inside the 24-hour target); the fifth failure dead-letters for an operator. A key
-- outside the photo's own tenant/event dead-letters at once (key_out_of_scope).
CREATE FUNCTION marathon.finish_photo_purge(p_event uuid, p_photo uuid, p_token uuid,
  p_result text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE org uuid := NULLIF(current_setting('marathon.organization_id', true), '')::uuid;
  attempts integer;
BEGIN
  IF org IS NULL OR p_event IS NULL OR p_photo IS NULL OR p_token IS NULL OR p_result IS NULL
    OR p_result NOT IN ('completed','retry','scope_error') THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '42501';
  END IF;
  SELECT x.attempt_count INTO attempts FROM marathon.photo_deletions x
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = p_photo
      AND x.purge_status = 'running' AND x.lease_token = p_token
    FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  IF p_result = 'completed' THEN
    UPDATE marathon.photo_deletions x SET purge_status = 'completed',
      purged_at = clock_timestamp(), lease_token = NULL, lease_expires_at = NULL,
      last_error_code = NULL
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = p_photo;
  ELSIF p_result = 'scope_error' THEN
    UPDATE marathon.photo_deletions x SET purge_status = 'dead_letter',
      last_error_code = 'key_out_of_scope', lease_token = NULL, lease_expires_at = NULL
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = p_photo;
  ELSIF attempts >= 5 THEN
    UPDATE marathon.photo_deletions x SET purge_status = 'dead_letter',
      last_error_code = 'retries_exhausted', lease_token = NULL, lease_expires_at = NULL
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = p_photo;
  ELSE
    UPDATE marathon.photo_deletions x SET purge_status = 'pending',
      last_error_code = 'provider_unavailable', lease_token = NULL, lease_expires_at = NULL,
      next_attempt_at = clock_timestamp()
        + make_interval(mins => LEAST(240, 5 * (4 ^ (attempts - 1))::int))
    WHERE x.organization_id = org AND x.event_id = p_event AND x.photo_id = p_photo;
  END IF;
  RETURN true;
END; $fn$;

-- Scheduled sweep (M-2): the (organization, event) pairs with due tombstones, oldest
-- first. Returns identifiers only; the caller then purges each scope in its own tenant
-- context through the functions above.
CREATE FUNCTION marathon.list_photo_purge_scopes(p_limit integer)
RETURNS TABLE(organization_id uuid, event_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
BEGIN
  IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '22023';
  END IF;
  RETURN QUERY
    SELECT x.organization_id, x.event_id FROM marathon.photo_deletions x
    WHERE x.purge_status IN ('pending','running') AND x.next_attempt_at <= clock_timestamp()
      AND (x.purge_status = 'pending' OR x.lease_expires_at <= clock_timestamp())
    GROUP BY x.organization_id, x.event_id
    ORDER BY min(x.next_attempt_at), x.organization_id, x.event_id
    LIMIT p_limit;
END; $fn$;

-- Platform-admin billing reversal for errors (D-04). No client organization or event
-- selector. Exactly one reversed_original per photo (the v0.2 unique key plus ON
-- CONFLICT); a repeat call changes nothing and writes no audit. The photo is tombstoned
-- too, so a reversed photo can never be shown or sold.
CREATE FUNCTION marathon.admin_reverse_photo_usage(p_actor uuid, p_photo uuid, p_reason text)
RETURNS TABLE(photo_id uuid, organization_id uuid, event_id uuid, reversed boolean,
  deleted boolean) LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE p record; n integer; was_deleted boolean := false; was_reversed boolean := false;
  prior_context text := current_setting('marathon.organization_id', true);
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  PERFORM 1 FROM marathon.app_users u JOIN marathon.platform_admins a ON a.user_id = u.id
    WHERE u.id = p_actor AND u.status = 'active' AND a.status = 'active' FOR SHARE OF u, a;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE = '42501'; END IF;
  IF p_reason IS NULL OR p_reason NOT IN
      ('billing_error','duplicate_upload','test_upload','processing_error') THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '22023';
  END IF;
  SELECT x.id, x.organization_id, x.event_id INTO p FROM marathon.photos x WHERE x.id = p_photo
    FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE = 'P0002'; END IF;
  PERFORM set_config('marathon.organization_id', p.organization_id::text, true);
  IF NOT EXISTS (SELECT 1 FROM marathon.photo_usage_events u
      WHERE u.organization_id = p.organization_id AND u.event_id = p.event_id
        AND u.photo_id = p.id AND u.usage_kind = 'accepted_original') THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '22023';
  END IF;
  INSERT INTO marathon.photo_deletions (organization_id, event_id, photo_id, source,
    deleted_by_user_id) VALUES (p.organization_id, p.event_id, p.id, 'platform_admin', p_actor)
    ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS n = ROW_COUNT;
  was_deleted := n = 1;
  INSERT INTO marathon.photo_usage_events (organization_id, event_id, photo_id, usage_kind,
    photo_delta) VALUES (p.organization_id, p.event_id, p.id, 'reversed_original', -1)
    ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS n = ROW_COUNT;
  was_reversed := n = 1;
  IF was_deleted THEN
    INSERT INTO marathon.platform_audit_events (actor_user_id, organization_id, action,
      resource_type, resource_id, safe_metadata) VALUES (p_actor, p.organization_id,
      'photo.deleted', 'photo', p.id,
      jsonb_build_object('event_id', p.event_id, 'source', 'platform_admin'));
  END IF;
  IF was_reversed THEN
    INSERT INTO marathon.platform_audit_events (actor_user_id, organization_id, action,
      resource_type, resource_id, safe_metadata) VALUES (p_actor, p.organization_id,
      'photo.usage_reversed', 'photo', p.id,
      jsonb_build_object('event_id', p.event_id, 'reason', p_reason,
        'usage_kind', 'reversed_original', 'photo_delta', -1));
  END IF;
  PERFORM set_config('marathon.organization_id', COALESCE(prior_context, ''), true);
  RETURN QUERY SELECT p.id, p.organization_id, p.event_id, was_reversed, was_deleted;
END; $fn$;

DO $ownership$ DECLARE f text; BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_photo_deletion;
  FOREACH f IN ARRAY ARRAY['claim_photo_purge(uuid,uuid)', 'lock_photo_purge(uuid,uuid,uuid)',
    'finish_photo_purge(uuid,uuid,uuid,text)', 'list_photo_purge_scopes(integer)',
    'admin_reverse_photo_usage(uuid,uuid,text)'] LOOP
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_photo_deletion';
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    IF f = 'admin_reverse_photo_usage(uuid,uuid,text)' THEN
      EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO marathon_identity_role';
    ELSE
      EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO marathon_worker_role';
    END IF;
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_photo_deletion;
  REVOKE ALL ON FUNCTION marathon.guard_photo_deletion() FROM PUBLIC;
END; $ownership$;
