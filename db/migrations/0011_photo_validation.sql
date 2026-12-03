-- P3-007 candidate: independent security review and full QA remain required.
-- Frozen v0.2 and migrations 0001-0010 are unchanged.
ALTER TABLE marathon.photo_upload_sessions ADD COLUMN source_filename text
  CHECK (source_filename IS NULL OR (length(source_filename) BETWEEN 1 AND 255
    AND source_filename !~ '[[:cntrl:]/\\]'));
ALTER TABLE marathon.photo_upload_sessions ADD CONSTRAINT upload_session_tenant_identity
  UNIQUE (organization_id,event_id,id);

CREATE TABLE marathon.photo_validation_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  upload_session_id uuid NOT NULL,
  source_filename text,
  expected_etag text,
  status text NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','running','accepted','rejected','duplicate','dead_letter')),
  rejection_code text CHECK (rejection_code IN ('invalid_image','unsupported_format',
    'image_too_large','authority_revoked','missing_original','object_changed','duplicate',
    'processing_failed','retries_exhausted','transport_exhausted')),
  photo_id uuid,
  validated_sha256 bytea CHECK (validated_sha256 IS NULL OR octet_length(validated_sha256)=32),
  observed_etag text,
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count>=0),
  max_attempts integer NOT NULL DEFAULT 5 CHECK (max_attempts BETWEEN 1 AND 5),
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  lease_owner text,
  lease_expires_at timestamptz,
  last_error_code text CHECK (last_error_code IN ('processing_failed','retries_exhausted','transport_exhausted')),
  cleanup_job_id uuid NOT NULL DEFAULT gen_random_uuid(),
  cleanup_status text NOT NULL DEFAULT 'not_required'
    CHECK (cleanup_status IN ('not_required','pending','running','completed','dead_letter')),
  cleanup_attempt_count integer NOT NULL DEFAULT 0 CHECK (cleanup_attempt_count BETWEEN 0 AND 5),
  cleanup_next_attempt_at timestamptz NOT NULL DEFAULT now(),
  cleanup_lease_owner text,
  cleanup_lease_expires_at timestamptz,
  cleanup_error_code text CHECK (cleanup_error_code IN
    ('cleanup_failed','object_changed','accepted_original_protected','retries_exhausted','transport_exhausted')),
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id,event_id,id),
  UNIQUE (organization_id,event_id,upload_session_id),
  UNIQUE (organization_id,event_id,id,cleanup_job_id),
  UNIQUE (cleanup_job_id),
  FOREIGN KEY (organization_id,event_id,upload_session_id)
    REFERENCES marathon.photo_upload_sessions(organization_id,event_id,id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id,event_id,photo_id) REFERENCES marathon.photos(organization_id,event_id,id),
  CHECK (attempt_count<=max_attempts),
  CHECK ((lease_owner IS NULL)=(lease_expires_at IS NULL)),
  CHECK ((cleanup_lease_owner IS NULL)=(cleanup_lease_expires_at IS NULL)),
  CHECK (status<>'running' OR lease_owner IS NOT NULL),
  CHECK (cleanup_status<>'running' OR cleanup_lease_owner IS NOT NULL),
  CHECK ((status IN ('accepted','duplicate'))=(photo_id IS NOT NULL)),
  CHECK (status NOT IN ('accepted','duplicate') OR validated_sha256 IS NOT NULL),
  CHECK (status NOT IN ('rejected','duplicate','dead_letter') OR rejection_code IS NOT NULL),
  CHECK (status<>'accepted' OR rejection_code IS NULL),
  CHECK (status<>'duplicate' OR (rejection_code='duplicate' AND observed_etag IS NOT NULL)),
  CHECK (cleanup_status='not_required' OR status='duplicate')
);

ALTER TABLE marathon.photo_processing_jobs ADD CONSTRAINT processing_job_tenant_identity
  UNIQUE (organization_id,event_id,id);

CREATE TABLE marathon.job_publications (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  purpose text NOT NULL CHECK (purpose IN ('validation','processing','cleanup')),
  validation_job_id uuid,
  processing_job_id uuid,
  cleanup_identity uuid,
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','publishing','published','dead_letter')),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 5),
  next_attempt_at timestamptz NOT NULL DEFAULT now(),
  lease_owner text,
  lease_expires_at timestamptz,
  last_error_code text CHECK (last_error_code IN ('queue_unavailable','retries_exhausted')),
  published_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id,event_id,id),
  FOREIGN KEY (organization_id,event_id,validation_job_id)
    REFERENCES marathon.photo_validation_jobs(organization_id,event_id,id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id,event_id,processing_job_id)
    REFERENCES marathon.photo_processing_jobs(organization_id,event_id,id) ON DELETE CASCADE,
  FOREIGN KEY (organization_id,event_id,validation_job_id,cleanup_identity)
    REFERENCES marathon.photo_validation_jobs(organization_id,event_id,id,cleanup_job_id) ON DELETE CASCADE,
  CHECK ((purpose='processing')=(processing_job_id IS NOT NULL)),
  CHECK ((purpose IN ('validation','cleanup'))=(validation_job_id IS NOT NULL)),
  CHECK ((purpose='cleanup')=(cleanup_identity IS NOT NULL)),
  CHECK (purpose<>'processing' OR id=processing_job_id),
  CHECK (purpose<>'validation' OR id=validation_job_id),
  CHECK (purpose<>'cleanup' OR id=cleanup_identity),
  CHECK ((lease_owner IS NULL)=(lease_expires_at IS NULL)),
  CHECK (status<>'publishing' OR lease_owner IS NOT NULL)
);
CREATE INDEX validation_due ON marathon.photo_validation_jobs(organization_id,event_id,next_attempt_at,id);
CREATE INDEX publication_due ON marathon.job_publications(organization_id,event_id,next_attempt_at,id);

ALTER TABLE marathon.photo_validation_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.photo_validation_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.photo_validation_jobs
  USING (organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid)
  WITH CHECK (organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid);
ALTER TABLE marathon.job_publications ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.job_publications FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.job_publications
  USING (organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid)
  WITH CHECK (organization_id=NULLIF(current_setting('marathon.organization_id',true),'')::uuid);
REVOKE ALL ON marathon.photo_validation_jobs,marathon.job_publications FROM PUBLIC,
  marathon_identity_role,marathon_public_role,marathon_app_role,marathon_worker_role;
GRANT SELECT ON marathon.photo_validation_jobs TO marathon_app_role;
GRANT INSERT (organization_id,event_id,upload_session_id,source_filename,expected_etag)
  ON marathon.photo_validation_jobs TO marathon_app_role;
GRANT SELECT ON marathon.photo_validation_jobs TO marathon_worker_role;
GRANT UPDATE (status,rejection_code,photo_id,validated_sha256,observed_etag,attempt_count,
  next_attempt_at,lease_owner,lease_expires_at,last_error_code,finished_at,updated_at,
  cleanup_status,cleanup_attempt_count,cleanup_next_attempt_at,cleanup_lease_owner,
  cleanup_lease_expires_at,cleanup_error_code) ON marathon.photo_validation_jobs TO marathon_worker_role;
GRANT SELECT ON marathon.job_publications TO marathon_app_role,marathon_worker_role;
GRANT INSERT (id,organization_id,event_id,purpose,validation_job_id,processing_job_id,cleanup_identity)
  ON marathon.job_publications TO marathon_app_role,marathon_worker_role;
GRANT UPDATE (status,attempt_count,next_attempt_at,lease_owner,lease_expires_at,last_error_code,published_at)
  ON marathon.job_publications TO marathon_app_role,marathon_worker_role;
GRANT SELECT (id,organization_id,event_id,upload_batch_id,object_key,status,source_filename)
  ON marathon.photo_upload_sessions TO marathon_worker_role;

DO $role$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_validation_authority') THEN
    CREATE ROLE marathon_validation_authority NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_validation_authority' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_validation_authority'::regrole OR
      (m.roleid='marathon_validation_authority'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe validation authority'; END IF;
END;
$role$;
GRANT USAGE ON SCHEMA marathon TO marathon_validation_authority;
GRANT SELECT (id,status),UPDATE(id) ON marathon.app_users,marathon.organizations
  TO marathon_validation_authority;
GRANT SELECT (id,organization_id,user_id,role,status),UPDATE(id)
  ON marathon.organization_memberships TO marathon_validation_authority;
GRANT SELECT (id,organization_id,event_id,membership_id,event_role,status),UPDATE(id)
  ON marathon.event_staff_assignments TO marathon_validation_authority;
GRANT SELECT (id,organization_id),UPDATE(id) ON marathon.events TO marathon_validation_authority;
GRANT SELECT ON marathon.photo_upload_batches,marathon.photo_upload_sessions,
  marathon.photo_validation_jobs,marathon.photos,marathon.photo_usage_events,marathon.photo_processing_jobs
  TO marathon_validation_authority;
GRANT UPDATE(original_count) ON marathon.photo_upload_batches TO marathon_validation_authority;
GRANT UPDATE(id) ON marathon.photo_upload_sessions TO marathon_validation_authority;

-- Read immutable attribution first, then use the same lock order as staff mutation:
-- identity -> organization -> membership -> assignment -> event -> batch -> session.
-- No actor/subject or object key is supplied by the message or accepted by this function.
CREATE FUNCTION marathon.lock_validation_scope(p_job uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE v_org uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid;
  v_user uuid; v_member uuid; v_event uuid; v_batch uuid; v_upload uuid;
BEGIN
  SELECT m.user_id,m.id,j.event_id,b.id,s.id INTO v_user,v_member,v_event,v_batch,v_upload
    FROM marathon.photo_validation_jobs j
    JOIN marathon.photo_upload_sessions s ON (s.organization_id,s.event_id,s.id)=
      (j.organization_id,j.event_id,j.upload_session_id)
    JOIN marathon.photo_upload_batches b ON (b.organization_id,b.event_id,b.id)=
      (s.organization_id,s.event_id,s.upload_batch_id)
    JOIN marathon.organization_memberships m ON (m.organization_id,m.id)=
      (b.organization_id,b.uploader_membership_id)
    WHERE j.organization_id=v_org AND j.id=p_job;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.app_users WHERE id=v_user AND status='active' FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.organizations WHERE id=v_org AND status='active' FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.organization_memberships WHERE id=v_member AND organization_id=v_org
    AND user_id=v_user AND status='active' AND role='photographer' FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.event_staff_assignments WHERE organization_id=v_org AND event_id=v_event
    AND membership_id=v_member AND event_role='photographer' AND status='active' FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.events WHERE organization_id=v_org AND id=v_event FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.photo_upload_batches WHERE organization_id=v_org AND event_id=v_event
    AND id=v_batch AND uploader_membership_id=v_member FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  PERFORM 1 FROM marathon.photo_upload_sessions WHERE organization_id=v_org AND event_id=v_event
    AND id=v_upload AND upload_batch_id=v_batch AND status='completed' FOR SHARE;
  RETURN FOUND;
END;
$fn$;

CREATE FUNCTION marathon.guard_validation_result() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  IF (NEW.id,NEW.organization_id,NEW.event_id,NEW.upload_session_id,NEW.source_filename,NEW.expected_etag,
      NEW.cleanup_job_id,NEW.max_attempts) IS DISTINCT FROM
     (OLD.id,OLD.organization_id,OLD.event_id,OLD.upload_session_id,OLD.source_filename,OLD.expected_etag,
      OLD.cleanup_job_id,OLD.max_attempts) THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  IF OLD.status IN ('accepted','rejected','duplicate','dead_letter') AND
    (NEW.status,NEW.photo_id,NEW.rejection_code,NEW.validated_sha256,NEW.observed_etag) IS DISTINCT FROM
    (OLD.status,OLD.photo_id,OLD.rejection_code,OLD.validated_sha256,OLD.observed_etag)
  THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  IF NEW.status IN ('accepted','duplicate') AND OLD.status IS DISTINCT FROM NEW.status THEN
    IF OLD.status<>'running' OR OLD.lease_expires_at<=clock_timestamp() OR NOT EXISTS (
      SELECT 1 FROM marathon.photos p JOIN marathon.photo_upload_sessions s ON
        (s.organization_id,s.event_id,s.id)=(NEW.organization_id,NEW.event_id,NEW.upload_session_id)
      WHERE p.organization_id=NEW.organization_id AND p.event_id=NEW.event_id AND p.id=NEW.photo_id
        AND p.original_sha256=NEW.validated_sha256
        AND ((NEW.status='accepted' AND p.original_object_key=s.object_key
          AND p.upload_batch_id=s.upload_batch_id AND EXISTS
            (SELECT 1 FROM marathon.photo_usage_events u WHERE u.organization_id=p.organization_id
             AND u.event_id=p.event_id AND u.photo_id=p.id AND u.usage_kind='accepted_original')
          AND (SELECT count(*) FROM marathon.photo_processing_jobs k WHERE k.organization_id=p.organization_id
             AND k.event_id=p.event_id AND k.photo_id=p.id AND k.processing_version=1
             AND k.job_kind IN ('preview','bib_ocr'))=2)
          OR (NEW.status='duplicate' AND p.original_object_key<>s.object_key)))
    THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
    IF NEW.status='accepted' THEN
      UPDATE marathon.photo_upload_batches b SET original_count=original_count+1
        FROM marathon.photo_upload_sessions s WHERE s.organization_id=NEW.organization_id
          AND s.event_id=NEW.event_id AND s.id=NEW.upload_session_id
          AND (b.organization_id,b.event_id,b.id)=(s.organization_id,s.event_id,s.upload_batch_id);
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;
CREATE TRIGGER validation_result_guard BEFORE UPDATE ON marathon.photo_validation_jobs
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_validation_result();

-- Serialize cleanup with *every* photo insertion/key change, including legacy writers.
CREATE FUNCTION marathon.guard_original_reference() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('photo-original:'||NEW.original_object_key,0));
  IF EXISTS (SELECT 1 FROM marathon.photo_validation_jobs j JOIN marathon.photo_upload_sessions s
    ON (s.organization_id,s.event_id,s.id)=(j.organization_id,j.event_id,j.upload_session_id)
    WHERE j.organization_id=NEW.organization_id AND j.event_id=NEW.event_id
      AND s.object_key=NEW.original_object_key AND j.status IN ('rejected','duplicate','dead_letter'))
  THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  RETURN NEW;
END;
$fn$;
CREATE TRIGGER original_reference_guard BEFORE INSERT OR UPDATE OF original_object_key ON marathon.photos
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_original_reference();

CREATE FUNCTION marathon.guard_validation_receipt() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  IF TG_TABLE_NAME='photo_upload_sessions' THEN
    IF OLD.status='completed' AND
      (NEW.id,NEW.organization_id,NEW.event_id,NEW.upload_batch_id,NEW.object_key,NEW.source_filename,NEW.status)
      IS DISTINCT FROM
      (OLD.id,OLD.organization_id,OLD.event_id,OLD.upload_batch_id,OLD.object_key,OLD.source_filename,OLD.status)
    THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  ELSIF NOT EXISTS (SELECT 1 FROM marathon.photo_upload_sessions s WHERE
      (s.organization_id,s.event_id,s.id)=(NEW.organization_id,NEW.event_id,NEW.upload_session_id)
      AND s.status='completed' AND s.source_filename IS NOT DISTINCT FROM NEW.source_filename)
  THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  RETURN NEW;
END;
$fn$;
CREATE TRIGGER validation_receipt_guard BEFORE UPDATE ON marathon.photo_upload_sessions
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_validation_receipt();
CREATE TRIGGER validation_insert_guard BEFORE INSERT ON marathon.photo_validation_jobs
  FOR EACH ROW EXECUTE FUNCTION marathon.guard_validation_receipt();

GRANT CREATE ON SCHEMA marathon TO marathon_validation_authority;
ALTER FUNCTION marathon.guard_validation_receipt() OWNER TO marathon_validation_authority;
ALTER FUNCTION marathon.lock_validation_scope(uuid) OWNER TO marathon_validation_authority;
ALTER FUNCTION marathon.guard_validation_result() OWNER TO marathon_validation_authority;
ALTER FUNCTION marathon.guard_original_reference() OWNER TO marathon_validation_authority;
REVOKE CREATE ON SCHEMA marathon FROM marathon_validation_authority;
REVOKE ALL ON FUNCTION marathon.lock_validation_scope(uuid),marathon.guard_validation_result(),
  marathon.guard_original_reference(),marathon.guard_validation_receipt() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.lock_validation_scope(uuid) TO marathon_worker_role;
