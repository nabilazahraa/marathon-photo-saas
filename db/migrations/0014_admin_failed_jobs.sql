-- P3-014 conservative candidate. Independent security review/full QA outstanding.
-- Owner exception: only existing P3-010 upload-cleanup recovery may reset attempts.
DO $role$ BEGIN
  IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname='marathon_failed_job_resolver') THEN
    CREATE ROLE marathon_failed_job_resolver NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS(SELECT FROM pg_roles WHERE rolname='marathon_failed_job_resolver' AND
    (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_failed_job_resolver'::regrole OR
      (m.roleid='marathon_failed_job_resolver'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe failed-job authority'; END IF;
END; $role$;
GRANT USAGE ON SCHEMA marathon TO marathon_failed_job_resolver;
-- FOR SHARE requires UPDATE on at least one column. This is a real id-write
-- capability on app_users (no RLS), confined by the unassumable NOLOGIN authority
-- and reviewed static definer functions; it is not a lock-only PostgreSQL grant.
GRANT SELECT(id,status),UPDATE(id) ON marathon.app_users TO marathon_failed_job_resolver;
GRANT SELECT(user_id,status),UPDATE(user_id) ON marathon.platform_admins TO marathon_failed_job_resolver;
CREATE POLICY failed_job_admin_identity ON marathon.platform_admins FOR SELECT
  TO marathon_failed_job_resolver USING(true);
-- PostgreSQL row locks also require an applicable UPDATE policy. Permit locking
-- active records, but never an actual UPDATE through this resolver.
CREATE POLICY failed_job_admin_identity_lock ON marathon.platform_admins FOR UPDATE
  TO marathon_failed_job_resolver USING(true) WITH CHECK(false);
GRANT EXECUTE ON FUNCTION marathon.assert_platform_admin(uuid) TO marathon_failed_job_resolver;
GRANT SELECT(id,organization_id,event_id,job_kind,status,processing_version,attempt_count,
  max_attempts,last_error_code,updated_at,finished_at) ON marathon.photo_processing_jobs
  TO marathon_failed_job_resolver;
GRANT SELECT(id,organization_id,event_id,upload_session_id,status,rejection_code,attempt_count,
  max_attempts,last_error_code,created_at,finished_at,cleanup_job_id,cleanup_status,
  cleanup_attempt_count,cleanup_error_code) ON marathon.photo_validation_jobs
  TO marathon_failed_job_resolver;
GRANT SELECT(id,organization_id,event_id,status,attempt_count,last_error_code,created_at,published_at)
  ON marathon.job_publications TO marathon_failed_job_resolver;
GRANT SELECT(id,organization_id,event_id,status,created_at,finished_at) ON marathon.bib_rematch_pages
  TO marathon_failed_job_resolver;
GRANT SELECT(id,organization_id,event_id,upload_session_id,reason,status,attempt_count,
  lease_token,lease_expires_at,last_error_code,created_at,finished_at),UPDATE(id)
  ON marathon.upload_cleanup_jobs TO marathon_failed_job_resolver;
GRANT SELECT(id,organization_id,event_id,status) ON marathon.photo_upload_sessions
  TO marathon_failed_job_resolver;
DO $policies$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['photo_processing_jobs','photo_validation_jobs','job_publications',
    'bib_rematch_pages','upload_cleanup_jobs','photo_upload_sessions'] LOOP
    EXECUTE format('CREATE POLICY failed_job_admin_read ON marathon.%I FOR SELECT '
      ||'TO marathon_failed_job_resolver USING(true)',t);
  END LOOP;
END; $policies$;
-- FOR UPDATE needs UPDATE privilege; the existing tenant policy still confines it
-- to the server-resolved context. No status/attempt or general worker grants.
GRANT INSERT(actor_user_id,organization_id,action,resource_type,resource_id,safe_metadata)
  ON marathon.platform_audit_events TO marathon_failed_job_resolver;
CREATE POLICY failed_job_admin_audit ON marathon.platform_audit_events FOR INSERT
  TO marathon_failed_job_resolver WITH CHECK(true);

-- Partial global keyset indexes bound each category's failed-row page.
CREATE INDEX admin_failed_processing ON marathon.photo_processing_jobs(id)
  WHERE status IN ('failed','dead_letter');
CREATE INDEX admin_failed_validation ON marathon.photo_validation_jobs(id) WHERE status='dead_letter';
CREATE INDEX admin_failed_duplicate_cleanup ON marathon.photo_validation_jobs(cleanup_job_id)
  WHERE cleanup_status='dead_letter';
CREATE INDEX admin_failed_publication ON marathon.job_publications(id) WHERE status='dead_letter';
CREATE INDEX admin_failed_bib_rematch ON marathon.bib_rematch_pages(id) WHERE status='dead_letter';
CREATE INDEX admin_failed_upload_cleanup ON marathon.upload_cleanup_jobs(id) WHERE status='dead_letter';

CREATE FUNCTION marathon.lock_failed_job_admin(p_actor uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  PERFORM 1 FROM marathon.app_users u JOIN marathon.platform_admins a ON a.user_id=u.id
    WHERE u.id=p_actor AND u.status='active' AND a.status='active' FOR SHARE OF u,a;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
END; $fn$;

-- Preserve P3-010's exact existing worker/owner-only EXECUTE ACL and startup gate.
-- This internal, authenticated bridge has no identity/worker/PUBLIC execution grant.
-- Its caller already holds the canonical job lock and has checked eligibility.
CREATE FUNCTION marathon.admin_recover_upload_cleanup(p_actor uuid,p_event uuid,p_job uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM marathon.lock_failed_job_admin(p_actor);
  RETURN marathon.retry_upload_cleanup(p_event,p_job);
END; $fn$;

CREATE FUNCTION marathon.admin_list_failed_jobs(p_actor uuid,p_limit integer DEFAULT 51,
  p_after_category text DEFAULT NULL,p_after_id uuid DEFAULT NULL)
RETURNS TABLE(job_id uuid,organization_id uuid,event_id uuid,category text,job_kind text,
  status text,processing_version integer,attempt_count integer,max_attempts integer,
  error_code text,recorded_at timestamptz,finished_at timestamptz,retryable boolean,retry_reason text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM marathon.lock_failed_job_admin(p_actor);
  IF p_limit IS NULL OR p_limit<1 OR p_limit>101
    OR (p_after_category IS NULL)<>(p_after_id IS NULL)
    OR p_after_category NOT IN ('processing','validation','duplicate_cleanup','publication',
      'bib_rematch','upload_cleanup') THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE='22023'; END IF;
  RETURN QUERY
  SELECT r.job_id,r.organization_id,r.event_id,r.category,r.job_kind,r.status,
    r.processing_version,r.attempt_count,r.max_attempts,r.error_code,r.recorded_at,r.finished_at,
    r.retryable,CASE WHEN r.retryable THEN 'eligible_cleanup' ELSE r.retry_reason END FROM (
    (SELECT j.id,j.organization_id,j.event_id,'processing'::text,j.job_kind,j.status,
      j.processing_version,j.attempt_count,j.max_attempts,
      CASE WHEN j.last_error_code IN ('processing_failed','bib_rematch_blocked','processor_unavailable',
        'biometrics_disabled','retries_exhausted','transport_exhausted') THEN j.last_error_code END,
      j.updated_at,j.finished_at,false,'unsupported_recovery'::text
     FROM marathon.photo_processing_jobs j WHERE j.status IN ('failed','dead_letter')
       AND (p_after_category IS NULL OR 'processing'>=p_after_category)
       AND j.id >= CASE WHEN p_after_category='processing' THEN p_after_id
         ELSE '00000000-0000-0000-0000-000000000000'::uuid END
       AND (p_after_category IS DISTINCT FROM 'processing' OR j.id<>p_after_id)
     ORDER BY j.id LIMIT p_limit)
    UNION ALL
    (SELECT j.id,j.organization_id,j.event_id,'validation', 'validation',j.status,NULL,
      j.attempt_count,j.max_attempts,COALESCE(j.last_error_code,j.rejection_code),
      j.created_at,j.finished_at,false,'unsupported_recovery'
     FROM marathon.photo_validation_jobs j WHERE j.status='dead_letter'
       AND (p_after_category IS NULL OR 'validation'>=p_after_category)
       AND j.id >= CASE WHEN p_after_category='validation' THEN p_after_id
         ELSE '00000000-0000-0000-0000-000000000000'::uuid END
       AND (p_after_category IS DISTINCT FROM 'validation' OR j.id<>p_after_id)
     ORDER BY j.id LIMIT p_limit)
    UNION ALL
    (SELECT j.cleanup_job_id,j.organization_id,j.event_id,'duplicate_cleanup','duplicate_cleanup',
      j.cleanup_status,NULL,j.cleanup_attempt_count,5,j.cleanup_error_code,j.created_at,NULL,
      false,'unsupported_recovery'
     FROM marathon.photo_validation_jobs j WHERE j.cleanup_status='dead_letter'
       AND (p_after_category IS NULL OR 'duplicate_cleanup'>=p_after_category)
       AND j.cleanup_job_id >= CASE WHEN p_after_category='duplicate_cleanup' THEN p_after_id
         ELSE '00000000-0000-0000-0000-000000000000'::uuid END
       AND (p_after_category IS DISTINCT FROM 'duplicate_cleanup' OR j.cleanup_job_id<>p_after_id)
     ORDER BY j.cleanup_job_id LIMIT p_limit)
    UNION ALL
    (SELECT j.id,j.organization_id,j.event_id,'publication','publication',j.status,NULL,
      j.attempt_count,5,j.last_error_code,j.created_at,NULL,false,'unsupported_recovery'
     FROM marathon.job_publications j WHERE j.status='dead_letter'
       AND (p_after_category IS NULL OR 'publication'>=p_after_category)
       AND j.id >= CASE WHEN p_after_category='publication' THEN p_after_id
         ELSE '00000000-0000-0000-0000-000000000000'::uuid END
       AND (p_after_category IS DISTINCT FROM 'publication' OR j.id<>p_after_id)
     ORDER BY j.id LIMIT p_limit)
    UNION ALL
    (SELECT j.id,j.organization_id,j.event_id,'bib_rematch','bib_rematch',j.status,NULL,NULL,NULL,NULL,
      j.created_at,j.finished_at,false,'unsupported_recovery'
     FROM marathon.bib_rematch_pages j WHERE j.status='dead_letter'
       AND (p_after_category IS NULL OR 'bib_rematch'>=p_after_category)
       AND j.id >= CASE WHEN p_after_category='bib_rematch' THEN p_after_id
         ELSE '00000000-0000-0000-0000-000000000000'::uuid END
       AND (p_after_category IS DISTINCT FROM 'bib_rematch' OR j.id<>p_after_id)
     ORDER BY j.id LIMIT p_limit)
    UNION ALL
    (SELECT j.id,j.organization_id,j.event_id,'upload_cleanup','upload_cleanup',j.status,NULL,
      j.attempt_count,5,j.last_error_code,j.created_at,j.finished_at,
      j.attempt_count=5 AND j.lease_token IS NULL AND j.lease_expires_at IS NULL AND
      (j.reason='abandoned' AND s.status IN ('expired','aborted') OR
       j.reason='rejected' AND s.status='completed' AND EXISTS(
        SELECT 1 FROM marathon.photo_validation_jobs v WHERE v.organization_id=j.organization_id
          AND v.event_id=j.event_id AND v.upload_session_id=j.upload_session_id AND v.status='rejected')),
      'cleanup_eligibility_required'
     FROM marathon.upload_cleanup_jobs j JOIN marathon.photo_upload_sessions s ON
       (s.organization_id,s.event_id,s.id)=(j.organization_id,j.event_id,j.upload_session_id)
     WHERE j.status='dead_letter'
       AND (p_after_category IS NULL OR 'upload_cleanup'>=p_after_category)
       AND j.id >= CASE WHEN p_after_category='upload_cleanup' THEN p_after_id
         ELSE '00000000-0000-0000-0000-000000000000'::uuid END
       AND (p_after_category IS DISTINCT FROM 'upload_cleanup' OR j.id<>p_after_id)
     ORDER BY j.id LIMIT p_limit)
  ) r(job_id,organization_id,event_id,category,job_kind,status,processing_version,attempt_count,
      max_attempts,error_code,recorded_at,finished_at,retryable,retry_reason)
  ORDER BY 4,1 LIMIT p_limit;
END; $fn$;

CREATE FUNCTION marathon.admin_retry_failed_job(p_actor uuid,p_category text,p_job uuid)
RETURNS TABLE(job_id uuid,organization_id uuid,event_id uuid,category text,status text,
  attempt_count integer,transitioned boolean,delivery text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE j record; s text; changed boolean; prior_context text:=current_setting('marathon.organization_id',true);
BEGIN
  PERFORM marathon.lock_failed_job_admin(p_actor);
  IF p_category IS DISTINCT FROM 'upload_cleanup' THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE='22023'; END IF;
  -- Resolve canonical scope with no client organization/event selector.
  SELECT k.organization_id INTO j FROM marathon.upload_cleanup_jobs k WHERE k.id=p_job;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='P0002'; END IF;
  PERFORM set_config('marathon.organization_id',j.organization_id::text,true);
  SELECT k.id,k.organization_id,k.event_id,k.upload_session_id,k.reason,k.status,
    k.attempt_count,k.lease_token,k.lease_expires_at INTO j
    FROM marathon.upload_cleanup_jobs k WHERE k.id=p_job FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='P0002'; END IF;
  SELECT u.status INTO s FROM marathon.photo_upload_sessions u WHERE
    (u.organization_id,u.event_id,u.id)=(j.organization_id,j.event_id,j.upload_session_id);
  IF (j.reason='abandoned' AND s IN ('expired','aborted') OR j.reason='rejected'
    AND s='completed' AND EXISTS(SELECT 1 FROM marathon.photo_validation_jobs v
      WHERE (v.organization_id,v.event_id,v.upload_session_id)=
        (j.organization_id,j.event_id,j.upload_session_id) AND v.status='rejected')) IS NOT TRUE
    OR j.lease_token IS NOT NULL OR j.lease_expires_at IS NOT NULL
    OR j.status NOT IN ('pending','dead_letter')
    OR j.status='pending' AND j.attempt_count>=5
    OR j.status='dead_letter' AND j.attempt_count<>5 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE='22023'; END IF;
  changed:=false;
  IF j.status='dead_letter' THEN
    -- Existing P3-010 function, not a parallel retry implementation.
    changed:=marathon.admin_recover_upload_cleanup(p_actor,j.event_id,j.id);
    IF NOT changed THEN RAISE EXCEPTION 'request denied' USING ERRCODE='22023'; END IF;
    INSERT INTO marathon.platform_audit_events(actor_user_id,organization_id,action,
      resource_type,resource_id,safe_metadata) VALUES(p_actor,j.organization_id,
      'job.cleanup_retry_scheduled','upload_cleanup_job',j.id,
      jsonb_build_object('event_id',j.event_id,'from','dead_letter','to','pending',
        'previous_attempt_count',j.attempt_count,'attempt_count',0));
  END IF;
  RETURN QUERY SELECT j.id,j.organization_id,j.event_id,'upload_cleanup'::text,'pending'::text,
    CASE WHEN changed THEN 0 ELSE j.attempt_count END,changed,'durable_cleanup_intent'::text;
  PERFORM set_config('marathon.organization_id',COALESCE(prior_context,''),true);
END; $fn$;

DO $ownership$ DECLARE f text; BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_failed_job_resolver;
  FOREACH f IN ARRAY ARRAY['lock_failed_job_admin(uuid)',
    'admin_list_failed_jobs(uuid,integer,text,uuid)','admin_retry_failed_job(uuid,text,uuid)'] LOOP
    EXECUTE 'ALTER FUNCTION marathon.'||f||' OWNER TO marathon_failed_job_resolver';
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.'||f||' FROM PUBLIC';
    IF f<>'lock_failed_job_admin(uuid)' THEN
      EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.'||f||' TO marathon_identity_role';
    END IF;
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_failed_job_resolver;
  GRANT CREATE ON SCHEMA marathon TO marathon_upload_cleanup;
  ALTER FUNCTION marathon.admin_recover_upload_cleanup(uuid,uuid,uuid) OWNER TO marathon_upload_cleanup;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_upload_cleanup;
  REVOKE ALL ON FUNCTION marathon.admin_recover_upload_cleanup(uuid,uuid,uuid) FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION marathon.admin_recover_upload_cleanup(uuid,uuid,uuid)
    TO marathon_failed_job_resolver;
  GRANT EXECUTE ON FUNCTION marathon.lock_failed_job_admin(uuid) TO marathon_upload_cleanup;
END; $ownership$;
