-- P3-010 bounded local candidate; independent schema/security approval outstanding.
-- Forward-only. Historical migrations and the frozen schema remain unchanged.
DO $role$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_upload_cleanup') THEN
    CREATE ROLE marathon_upload_cleanup NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_upload_cleanup' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_upload_cleanup'::regrole OR
      (m.roleid='marathon_upload_cleanup'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe cleanup authority'; END IF;
END; $role$;
CREATE TABLE marathon.upload_cleanup_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), organization_id uuid NOT NULL,
  event_id uuid NOT NULL, upload_session_id uuid NOT NULL,
  reason text NOT NULL CHECK(reason IN ('abandoned','rejected')),
  status text NOT NULL DEFAULT 'pending'
    CHECK(status IN ('pending','running','completed','protected','dead_letter')),
  attempt_count integer NOT NULL DEFAULT 0 CHECK(attempt_count BETWEEN 0 AND 5),
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  lease_token uuid, lease_expires_at timestamptz, abort_confirmed_at timestamptz,
  last_error_code text CHECK(last_error_code IN ('provider_unavailable','retries_exhausted')),
  created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  UNIQUE(organization_id,event_id,upload_session_id),
  FOREIGN KEY(organization_id,event_id,upload_session_id)
    REFERENCES marathon.photo_upload_sessions(organization_id,event_id,id) ON DELETE CASCADE,
  CHECK((lease_token IS NULL)=(lease_expires_at IS NULL)),
  CHECK((status='running')=(lease_token IS NOT NULL))
);
ALTER TABLE marathon.upload_cleanup_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.upload_cleanup_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.upload_cleanup_jobs
  USING(organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid)
  WITH CHECK(organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid);
REVOKE ALL ON marathon.upload_cleanup_jobs FROM PUBLIC,marathon_app_role,
  marathon_identity_role,marathon_public_role,marathon_worker_role;
CREATE INDEX upload_cleanup_due ON marathon.upload_cleanup_jobs
  (organization_id,event_id,next_attempt_at,id) WHERE status IN ('pending','running');
CREATE INDEX upload_expiry_due ON marathon.photo_upload_sessions
  (organization_id,event_id,expires_at,id) WHERE status IN ('initiated','uploading');
CREATE INDEX upload_original_lookup ON marathon.photo_upload_sessions(organization_id,object_key);
CREATE INDEX original_reference_lookup ON marathon.photos(original_object_key);
CREATE INDEX cleanup_photos_by_batch ON marathon.photos(organization_id,event_id,upload_batch_id);
-- Worker-only scheduling state keeps the core API/ORM batch shape unchanged.
CREATE TABLE marathon.upload_batch_cleanup_state (
  organization_id uuid NOT NULL,event_id uuid NOT NULL,upload_batch_id uuid NOT NULL,
  reconcile_after timestamptz NOT NULL,
  PRIMARY KEY(organization_id,event_id,upload_batch_id),
  FOREIGN KEY(organization_id,event_id,upload_batch_id)
    REFERENCES marathon.photo_upload_batches(organization_id,event_id,id) ON DELETE CASCADE
);
ALTER TABLE marathon.upload_batch_cleanup_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.upload_batch_cleanup_state FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.upload_batch_cleanup_state
  USING(organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid)
  WITH CHECK(organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid);
REVOKE ALL ON marathon.upload_batch_cleanup_state FROM PUBLIC,marathon_app_role,
  marathon_worker_role,marathon_identity_role,marathon_public_role;
INSERT INTO marathon.upload_batch_cleanup_state(organization_id,event_id,upload_batch_id,reconcile_after)
  SELECT organization_id,event_id,id,CASE WHEN status='processing' THEN now()
    ELSE created_at+interval '24 hours' END FROM marathon.photo_upload_batches
    WHERE status IN ('uploading','processing');
CREATE INDEX upload_batches_reconcile_due ON marathon.upload_batch_cleanup_state
  (organization_id,event_id,reconcile_after,upload_batch_id);
GRANT USAGE ON SCHEMA marathon TO marathon_upload_cleanup;
GRANT SELECT ON marathon.upload_cleanup_jobs,marathon.photo_upload_sessions,
  marathon.photo_upload_batches,marathon.photo_validation_jobs,marathon.photo_processing_jobs
  TO marathon_upload_cleanup;
GRANT SELECT(id,organization_id,event_id,upload_batch_id,original_object_key)
  ON marathon.photos TO marathon_upload_cleanup;
-- Internal reference safety sees keys only, including malformed legacy cross-tenant
-- references. No service can assume this NOLOGIN role or select through this policy.
CREATE POLICY cleanup_reference_safety ON marathon.photos FOR SELECT
  TO marathon_upload_cleanup USING (true);
GRANT SELECT(id,organization_id) ON marathon.events TO marathon_upload_cleanup;
GRANT INSERT,UPDATE ON marathon.upload_cleanup_jobs TO marathon_upload_cleanup;
GRANT UPDATE(status,provider_multipart_upload_id) ON marathon.photo_upload_sessions TO marathon_upload_cleanup;
GRANT UPDATE(status) ON marathon.photo_upload_batches TO marathon_upload_cleanup;
GRANT SELECT,INSERT,UPDATE,DELETE ON marathon.upload_batch_cleanup_state TO marathon_upload_cleanup;

-- Terminal session identity is a durable tombstone even after provider acknowledgement.
CREATE FUNCTION marathon.guard_upload_cleanup() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE prior_context text:=current_setting('marathon.organization_id',true);
BEGIN
  PERFORM set_config('marathon.organization_id',NEW.organization_id::text,true);
  IF TG_TABLE_NAME='photo_upload_batches' THEN
    IF NEW.status IN ('completed','failed') THEN
      DELETE FROM marathon.upload_batch_cleanup_state WHERE organization_id=NEW.organization_id
        AND event_id=NEW.event_id AND upload_batch_id=NEW.id;
    ELSIF TG_OP='INSERT' OR OLD.status='uploading' AND NEW.status='processing' THEN
      INSERT INTO marathon.upload_batch_cleanup_state
        (organization_id,event_id,upload_batch_id,reconcile_after)
        VALUES(NEW.organization_id,NEW.event_id,NEW.id,CASE WHEN NEW.status='processing'
          THEN clock_timestamp() ELSE NEW.created_at+interval '24 hours' END)
        ON CONFLICT(organization_id,event_id,upload_batch_id) DO UPDATE
          SET reconcile_after=EXCLUDED.reconcile_after;
    END IF;
    PERFORM set_config('marathon.organization_id',COALESCE(prior_context,''),true);
    RETURN NEW;
  END IF;
  IF TG_TABLE_NAME='photo_upload_sessions' THEN
    IF TG_OP='UPDATE' AND OLD.status IN ('expired','aborted') AND (
      (NEW.id,NEW.organization_id,NEW.event_id,NEW.upload_batch_id,NEW.object_key,NEW.status)
      IS DISTINCT FROM
      (OLD.id,OLD.organization_id,OLD.event_id,OLD.upload_batch_id,OLD.object_key,OLD.status)
      OR NEW.provider_multipart_upload_id IS NOT NULL AND
        NEW.provider_multipart_upload_id IS DISTINCT FROM OLD.provider_multipart_upload_id)
    THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
    IF NEW.status IN ('expired','aborted') THEN
      PERFORM pg_advisory_xact_lock(hashtextextended('photo-original:'||NEW.object_key,0));
      INSERT INTO marathon.upload_cleanup_jobs(organization_id,event_id,upload_session_id,reason)
        VALUES(NEW.organization_id,NEW.event_id,NEW.id,'abandoned') ON CONFLICT DO NOTHING;
    END IF;
  ELSIF NEW.status='rejected' THEN
    INSERT INTO marathon.upload_cleanup_jobs(organization_id,event_id,upload_session_id,reason)
      VALUES(NEW.organization_id,NEW.event_id,NEW.upload_session_id,'rejected') ON CONFLICT DO NOTHING;
  END IF;
  PERFORM set_config('marathon.organization_id',COALESCE(prior_context,''),true);
  RETURN NEW;
END; $fn$;
-- AFTER session trigger permits its FK to see newly inserted terminal receipts.
CREATE TRIGGER upload_cleanup_intent AFTER INSERT OR UPDATE ON marathon.photo_upload_sessions
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_upload_cleanup();
CREATE TRIGGER rejected_cleanup_intent AFTER INSERT OR UPDATE ON marathon.photo_validation_jobs
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_upload_cleanup();
CREATE TRIGGER upload_batch_reconcile AFTER INSERT OR UPDATE ON marathon.photo_upload_batches
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_upload_cleanup();

-- Same lock and original validation tombstones, now across all events in the tenant.
CREATE OR REPLACE FUNCTION marathon.guard_original_reference() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE prior_context text:=current_setting('marathon.organization_id',true);
BEGIN
  -- Reference safety requires a fresh snapshot after waiting for the shared lock.
  IF current_setting('transaction_isolation')<>'read committed' THEN
    RAISE EXCEPTION 'cleanup isolation denied' USING ERRCODE='42501';
  END IF;
  IF left(NEW.original_object_key,10)='originals/' AND
    split_part(NEW.original_object_key,'/',2)<>NEW.organization_id::text THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE='42501';
  END IF;
  PERFORM set_config('marathon.organization_id',NEW.organization_id::text,true);
  PERFORM pg_advisory_xact_lock(hashtextextended('photo-original:'||NEW.original_object_key,0));
  IF EXISTS (SELECT 1 FROM marathon.photo_upload_sessions s
    WHERE s.organization_id=NEW.organization_id AND s.object_key=NEW.original_object_key
      AND (s.status IN ('expired','aborted') OR EXISTS(
        SELECT 1 FROM marathon.photo_validation_jobs j WHERE
          (j.organization_id,j.event_id,j.upload_session_id)=(s.organization_id,s.event_id,s.id)
          AND j.status IN ('rejected','duplicate','dead_letter'))))
  THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  PERFORM set_config('marathon.organization_id',COALESCE(prior_context,''),true);
  RETURN NEW;
END; $fn$;

CREATE FUNCTION marathon.prepare_upload_cleanup(p_event uuid,p_limit integer) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid;
  r record; b record; n integer:=0; total bigint; pending bigint; failed bigint; kp bigint; kf bigint;
BEGIN
  IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 100 OR NOT EXISTS(
    SELECT 1 FROM marathon.events WHERE organization_id=o AND id=p_event)
  THEN RAISE EXCEPTION 'cleanup scope denied' USING ERRCODE='42501'; END IF;
  FOR r IN SELECT s.id,s.upload_batch_id FROM marathon.photo_upload_sessions s
    WHERE s.organization_id=o AND s.event_id=p_event AND s.status IN ('initiated','uploading')
      AND s.expires_at<=clock_timestamp() ORDER BY s.expires_at,s.id LIMIT p_limit LOOP
    -- Preserve API batch -> session lock order; never wait behind another expiry/completion.
    PERFORM 1 FROM marathon.photo_upload_batches WHERE organization_id=o AND event_id=p_event
      AND id=r.upload_batch_id FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN CONTINUE; END IF;
    PERFORM 1 FROM marathon.photo_upload_sessions WHERE organization_id=o AND event_id=p_event
      AND id=r.id AND status IN ('initiated','uploading') AND expires_at<=clock_timestamp()
      FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN CONTINUE; END IF;
    UPDATE marathon.photo_upload_sessions SET status='expired' WHERE organization_id=o
      AND event_id=p_event AND id=r.id; n:=n+1;
  END LOOP;
  FOR b IN SELECT batch_row.* FROM marathon.upload_batch_cleanup_state c
    JOIN marathon.photo_upload_batches batch_row ON
      (batch_row.organization_id,batch_row.event_id,batch_row.id)=
      (c.organization_id,c.event_id,c.upload_batch_id)
    WHERE c.organization_id=o AND c.event_id=p_event AND c.reconcile_after<=clock_timestamp()
      AND batch_row.status IN ('uploading','processing')
    ORDER BY c.reconcile_after,c.upload_batch_id LIMIT p_limit
    FOR UPDATE OF batch_row SKIP LOCKED LOOP
    -- An unsealed batch is abandoned only after 24h and all its sessions settle.
    IF b.status='uploading' AND (b.created_at>clock_timestamp()-interval '24 hours' OR EXISTS(
      SELECT 1 FROM marathon.photo_upload_sessions WHERE organization_id=o AND event_id=p_event
        AND upload_batch_id=b.id AND status IN ('initiated','uploading'))) THEN
      UPDATE marathon.upload_batch_cleanup_state
        SET reconcile_after=clock_timestamp()+interval '5 minutes'
        WHERE upload_batch_id=b.id AND organization_id=o AND event_id=p_event; CONTINUE;
    END IF;
    SELECT count(*),count(*) FILTER(WHERE s.status IN ('initiated','uploading') OR
      s.status='completed' AND (j.id IS NULL OR j.status IN ('queued','running'))),
      count(*) FILTER(WHERE s.status IN ('expired','aborted') OR j.status IN ('rejected','dead_letter'))
      INTO total,pending,failed FROM marathon.photo_upload_sessions s
      LEFT JOIN marathon.photo_validation_jobs j ON (j.organization_id,j.event_id,j.upload_session_id)=
        (s.organization_id,s.event_id,s.id)
      WHERE s.organization_id=o AND s.event_id=p_event AND s.upload_batch_id=b.id;
    SELECT count(*) FILTER(WHERE k.status IN ('queued','running')),
      count(*) FILTER(WHERE k.status='dead_letter') INTO kp,kf FROM marathon.photo_processing_jobs k
      JOIN marathon.photos p ON (p.organization_id,p.event_id,p.id)=(k.organization_id,k.event_id,k.photo_id)
      WHERE p.organization_id=o AND p.event_id=p_event AND p.upload_batch_id=b.id;
    UPDATE marathon.photo_upload_batches SET status='processing'
      WHERE organization_id=o AND event_id=p_event AND id=b.id;
    IF pending=0 AND kp=0 THEN
      UPDATE marathon.photo_upload_batches SET status=CASE WHEN total=0 OR failed>0 OR kf>0
        THEN 'failed' ELSE 'completed' END WHERE organization_id=o AND event_id=p_event AND id=b.id;
    ELSE
      UPDATE marathon.upload_batch_cleanup_state SET reconcile_after=clock_timestamp()+interval '5 minutes'
        WHERE organization_id=o AND event_id=p_event AND upload_batch_id=b.id;
    END IF;
  END LOOP;
  -- Retire exhausted interrupted leases in a bounded page, so they cannot
  -- occupy the head of the queue and delay unrelated due work.
  WITH exhausted AS (
    SELECT id FROM marathon.upload_cleanup_jobs WHERE organization_id=o AND event_id=p_event
      AND status='running' AND attempt_count=5 AND lease_expires_at<=clock_timestamp()
      ORDER BY next_attempt_at,id LIMIT p_limit FOR UPDATE SKIP LOCKED
  ) UPDATE marathon.upload_cleanup_jobs j SET status='dead_letter',lease_token=NULL,
      lease_expires_at=NULL,last_error_code='retries_exhausted',finished_at=clock_timestamp()
    FROM exhausted x WHERE j.id=x.id;
  RETURN n;
END; $fn$;

CREATE FUNCTION marathon.claim_upload_cleanup(p_event uuid,p_token uuid)
RETURNS TABLE(job_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; j uuid;
BEGIN
  IF p_token IS NULL OR NOT EXISTS(SELECT 1 FROM marathon.events WHERE organization_id=o AND id=p_event)
  THEN RAISE EXCEPTION 'cleanup scope denied' USING ERRCODE='42501'; END IF;
  SELECT id INTO j FROM marathon.upload_cleanup_jobs WHERE organization_id=o AND event_id=p_event
    AND status IN ('pending','running') AND attempt_count<5 AND next_attempt_at<=clock_timestamp()
    AND (abort_confirmed_at IS NULL OR abort_confirmed_at<=clock_timestamp()-interval '15 minutes')
    AND (lease_expires_at IS NULL OR lease_expires_at<=clock_timestamp())
    ORDER BY next_attempt_at,id LIMIT 1 FOR UPDATE SKIP LOCKED;
  IF NOT FOUND THEN RETURN; END IF;
  IF (SELECT attempt_count FROM marathon.upload_cleanup_jobs WHERE id=j)=5 THEN
    UPDATE marathon.upload_cleanup_jobs SET status='dead_letter',lease_token=NULL,lease_expires_at=NULL,
      last_error_code='retries_exhausted',finished_at=clock_timestamp() WHERE id=j;
    RETURN;
  END IF;
  UPDATE marathon.upload_cleanup_jobs SET status='running',attempt_count=attempt_count+1,
    lease_token=p_token,lease_expires_at=clock_timestamp()+interval '180 seconds',
    next_attempt_at=clock_timestamp()+interval '180 seconds' WHERE id=j;
  RETURN QUERY SELECT j;
END; $fn$;

-- Boolean-only safety lookup for the existing duplicate and operator rejected paths.
-- Callers hold the shared original advisory lock; keys are resolved from terminal receipts.
CREATE FUNCTION marathon.upload_original_referenced(p_event uuid,p_upload uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; k text;
BEGIN
  -- Reference safety requires a fresh snapshot after waiting for the shared lock.
  IF current_setting('transaction_isolation')<>'read committed' THEN
    RAISE EXCEPTION 'cleanup isolation denied' USING ERRCODE='42501';
  END IF;
  SELECT s.object_key INTO k FROM marathon.photo_upload_sessions s WHERE
    s.organization_id=o AND s.event_id=p_event AND s.id=p_upload AND
    (s.status IN ('expired','aborted') OR s.status='completed' AND EXISTS(
      SELECT 1 FROM marathon.photo_validation_jobs j WHERE
        (j.organization_id,j.event_id,j.upload_session_id)=(s.organization_id,s.event_id,s.id)
        AND j.status IN ('rejected','duplicate')));
  IF NOT FOUND THEN RAISE EXCEPTION 'cleanup scope denied' USING ERRCODE='42501'; END IF;
  RETURN EXISTS(SELECT 1 FROM marathon.photos WHERE original_object_key=k);
END; $fn$;

CREATE FUNCTION marathon.lock_upload_cleanup(p_event uuid,p_job uuid,p_token uuid)
RETURNS TABLE(object_key text,provider_handle text,is_protected boolean,needs_abort boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; s record; b uuid; u uuid;
BEGIN
  -- Reference safety requires a fresh snapshot after waiting for the shared lock.
  IF current_setting('transaction_isolation')<>'read committed' THEN
    RAISE EXCEPTION 'cleanup isolation denied' USING ERRCODE='42501';
  END IF;
  SELECT x.upload_batch_id,x.id INTO b,u FROM marathon.upload_cleanup_jobs j
    JOIN marathon.photo_upload_sessions x ON (x.organization_id,x.event_id,x.id)=
      (j.organization_id,j.event_id,j.upload_session_id)
    WHERE j.organization_id=o AND j.event_id=p_event AND j.id=p_job;
  IF NOT FOUND THEN RETURN; END IF;
  PERFORM 1 FROM marathon.photo_upload_batches WHERE organization_id=o AND event_id=p_event
    AND id=b FOR UPDATE;
  PERFORM 1 FROM marathon.photo_upload_sessions WHERE organization_id=o AND event_id=p_event
    AND id=u FOR UPDATE;
  SELECT u.object_key,u.provider_multipart_upload_id,u.status,j.reason,j.abort_confirmed_at INTO s
    FROM marathon.upload_cleanup_jobs j JOIN marathon.photo_upload_sessions u ON
      (u.organization_id,u.event_id,u.id)=(j.organization_id,j.event_id,j.upload_session_id)
    WHERE j.organization_id=o AND j.event_id=p_event AND j.id=p_job AND j.status='running'
      AND j.lease_token=p_token AND j.lease_expires_at>clock_timestamp() FOR UPDATE OF j;
  IF NOT FOUND THEN RETURN; END IF;
  IF NOT (s.status IN ('expired','aborted') AND s.reason='abandoned' OR
      s.status='completed' AND s.reason='rejected' AND EXISTS(
        SELECT 1 FROM marathon.photo_validation_jobs v JOIN marathon.upload_cleanup_jobs c ON
          (c.organization_id,c.event_id,c.upload_session_id)=(v.organization_id,v.event_id,v.upload_session_id)
          WHERE c.id=p_job AND v.status='rejected')) THEN RETURN; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('photo-original:'||s.object_key,0));
  RETURN QUERY SELECT s.object_key,s.provider_multipart_upload_id,EXISTS(
    SELECT 1 FROM marathon.photos WHERE original_object_key=s.object_key),
    s.reason='abandoned' AND s.abort_confirmed_at IS NULL;
END; $fn$;
CREATE FUNCTION marathon.finish_upload_cleanup(p_event uuid,p_job uuid,p_token uuid,p_result text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; j record;
BEGIN
  IF p_result='aborted' AND NOT EXISTS(SELECT 1 FROM marathon.upload_cleanup_jobs
    WHERE organization_id=o AND event_id=p_event AND id=p_job AND reason='abandoned'
      AND abort_confirmed_at IS NULL) THEN RETURN false; END IF;
  IF p_result IS NULL OR p_result NOT IN ('completed','protected','retry','aborted') THEN
    RAISE EXCEPTION 'cleanup result denied' USING ERRCODE='42501'; END IF;
  SELECT * INTO j FROM marathon.upload_cleanup_jobs WHERE organization_id=o AND event_id=p_event
    AND id=p_job AND status='running' AND lease_token=p_token AND lease_expires_at>clock_timestamp()
    FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  IF p_result='completed' AND j.reason='abandoned' AND
    (j.abort_confirmed_at IS NULL OR j.abort_confirmed_at>clock_timestamp()-interval '15 minutes')
  THEN RETURN false; END IF;
  UPDATE marathon.upload_cleanup_jobs SET status=CASE WHEN p_result='aborted' THEN 'pending' WHEN p_result='retry' THEN
      CASE WHEN attempt_count=5 THEN 'dead_letter' ELSE 'pending' END ELSE p_result END,
    next_attempt_at=clock_timestamp()+CASE WHEN p_result='aborted' THEN interval '15 minutes'
      ELSE make_interval(secs=>LEAST(900,15*(2^attempt_count)::integer)) END,
    abort_confirmed_at=CASE WHEN p_result='aborted' OR p_result='protected' AND reason='abandoned'
      THEN COALESCE(abort_confirmed_at,clock_timestamp()) ELSE abort_confirmed_at END,
    attempt_count=CASE WHEN p_result='aborted' THEN 0 ELSE attempt_count END,
    lease_token=NULL,lease_expires_at=NULL,
    last_error_code=CASE WHEN p_result='retry' THEN CASE WHEN attempt_count=5
      THEN 'retries_exhausted' ELSE 'provider_unavailable' END ELSE NULL END,
    finished_at=CASE WHEN p_result IN ('completed','protected') OR p_result='retry' AND attempt_count=5 THEN clock_timestamp() ELSE NULL END
    WHERE id=j.id;
  -- Failed operations retain handles; protected objects have an abort-only acknowledgement.
  IF p_result IN ('aborted','completed','protected') AND j.reason='abandoned' THEN
    UPDATE marathon.photo_upload_sessions SET provider_multipart_upload_id=NULL
      WHERE organization_id=o AND event_id=p_event AND id=j.upload_session_id;
  END IF;
  RETURN true;
END; $fn$;
CREATE FUNCTION marathon.retry_upload_cleanup(p_event uuid,p_job uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid;
BEGIN
  UPDATE marathon.upload_cleanup_jobs SET status='pending',attempt_count=0,next_attempt_at=clock_timestamp(),
    last_error_code=NULL,finished_at=NULL WHERE organization_id=o AND event_id=p_event AND id=p_job
    AND status='dead_letter'; RETURN FOUND;
END; $fn$;

-- One-time upgrade backfill. Runtime discovery thereafter is indexed and page bounded.
INSERT INTO marathon.upload_cleanup_jobs(organization_id,event_id,upload_session_id,reason)
  SELECT s.organization_id,s.event_id,s.id,CASE WHEN s.status IN ('expired','aborted')
    THEN 'abandoned' ELSE 'rejected' END FROM marathon.photo_upload_sessions s
  WHERE s.status IN ('expired','aborted') OR EXISTS(SELECT 1 FROM marathon.photo_validation_jobs j
    WHERE (j.organization_id,j.event_id,j.upload_session_id)=(s.organization_id,s.event_id,s.id)
      AND j.status='rejected') ON CONFLICT DO NOTHING;
DO $ownership$ DECLARE signature text; BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_upload_cleanup;
  FOREACH signature IN ARRAY ARRAY['guard_upload_cleanup()','prepare_upload_cleanup(uuid,integer)',
    'claim_upload_cleanup(uuid,uuid)','upload_original_referenced(uuid,uuid)',
    'lock_upload_cleanup(uuid,uuid,uuid)',
    'finish_upload_cleanup(uuid,uuid,uuid,text)','retry_upload_cleanup(uuid,uuid)'] LOOP
    EXECUTE 'ALTER FUNCTION marathon.'||signature||' OWNER TO marathon_upload_cleanup';
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.'||signature||' FROM PUBLIC';
    IF signature<>'guard_upload_cleanup()' THEN
      EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.'||signature||' TO marathon_worker_role';
    END IF;
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_upload_cleanup;
END; $ownership$;
