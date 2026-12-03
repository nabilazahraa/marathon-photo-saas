-- P3-009 scope expansion authorized by Shaheer Tariq, 21 November 2026.
-- Implementation candidate; independent security/schema review and QA outstanding.
DO $preflight$
BEGIN
  IF EXISTS (SELECT 1 FROM marathon.photo_registration_matches
      GROUP BY organization_id,event_id,photo_id,registration_id HAVING count(*)>1) THEN
    RAISE EXCEPTION 'logical match conflicts require manual resolution' USING ERRCODE='23505';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_bib_matching') THEN
    CREATE ROLE marathon_bib_matching NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_bib_matching' AND
      (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_bib_matching'::regrole OR
      (m.roleid='marathon_bib_matching'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe bib matching authority'; END IF;
END;
$preflight$;
ALTER TABLE marathon.photo_registration_matches
  ADD CONSTRAINT logical_photo_registration_match UNIQUE(organization_id,event_id,photo_id,registration_id),
  ADD CONSTRAINT logical_match_evidence_identity UNIQUE(organization_id,event_id,photo_id,registration_id,id),
  ADD COLUMN is_active boolean NOT NULL DEFAULT true,
  ADD COLUMN evaluated_revision bigint NOT NULL DEFAULT 0 CHECK(evaluated_revision>=0),
  ADD COLUMN validity_reason text NOT NULL DEFAULT 'evidence_pending'
    CHECK(validity_reason IN ('evidence_pending','evidence_valid','evidence_outdated','review_required'));
ALTER TABLE marathon.photo_registration_matches ALTER COLUMN is_active SET DEFAULT false;
CREATE TABLE marathon.photo_bib_snapshots (
  organization_id uuid NOT NULL,event_id uuid NOT NULL,photo_id uuid NOT NULL,
  original_sha256 bytea NOT NULL CHECK(octet_length(original_sha256)=32),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(organization_id,event_id,photo_id),
  FOREIGN KEY(organization_id,event_id,photo_id) REFERENCES marathon.photos(organization_id,event_id,id)
    ON DELETE CASCADE
);
INSERT INTO marathon.photo_bib_snapshots(organization_id,event_id,photo_id,original_sha256)
  SELECT p.organization_id,p.event_id,p.id,p.original_sha256 FROM marathon.photos p WHERE EXISTS(
    SELECT 1 FROM marathon.photo_processing_jobs j WHERE (j.organization_id,j.event_id,j.photo_id)=
      (p.organization_id,p.event_id,p.id) AND j.job_kind='bib_ocr' AND j.status='completed');
CREATE TABLE marathon.photo_bib_evaluations (
  organization_id uuid NOT NULL,event_id uuid NOT NULL,photo_id uuid NOT NULL,
  revision bigint NOT NULL CHECK(revision>=0),
  PRIMARY KEY(organization_id,event_id,photo_id),
  FOREIGN KEY(organization_id,event_id,photo_id) REFERENCES marathon.photos(organization_id,event_id,id)
    ON DELETE CASCADE
);
CREATE TABLE marathon.bib_rematch_state (
  organization_id uuid NOT NULL,event_id uuid NOT NULL,
  revision bigint NOT NULL DEFAULT 0 CHECK(revision>=0),
  scan_revision bigint NOT NULL DEFAULT 0 CHECK(scan_revision>=0),
  PRIMARY KEY(organization_id,event_id),
  FOREIGN KEY(organization_id,event_id) REFERENCES marathon.events(organization_id,id) ON DELETE CASCADE
);
INSERT INTO marathon.bib_rematch_state(organization_id,event_id) SELECT organization_id,id FROM marathon.events;
CREATE TABLE marathon.bib_rematch_pages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),organization_id uuid NOT NULL,event_id uuid NOT NULL,
  after_photo uuid,scan_revision bigint NOT NULL DEFAULT 0 CHECK(scan_revision>=0),
  status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','completed','dead_letter')),
  created_at timestamptz NOT NULL DEFAULT now(),finished_at timestamptz,
  UNIQUE(organization_id,event_id,id),
  FOREIGN KEY(organization_id,event_id) REFERENCES marathon.bib_rematch_state ON DELETE CASCADE
);
CREATE UNIQUE INDEX one_pending_bib_rematch_page ON marathon.bib_rematch_pages(organization_id,event_id)
  WHERE status='queued';
CREATE TABLE marathon.bib_rematch_jobs (
  organization_id uuid NOT NULL,event_id uuid NOT NULL,photo_id uuid NOT NULL,
  revision bigint NOT NULL CHECK(revision>=0),job_id uuid NOT NULL,
  PRIMARY KEY(organization_id,event_id,photo_id,revision),
  FOREIGN KEY(organization_id,event_id,photo_id) REFERENCES marathon.photos(organization_id,event_id,id)
    ON DELETE CASCADE,
  FOREIGN KEY(organization_id,event_id,job_id)
    REFERENCES marathon.photo_processing_jobs(organization_id,event_id,id) ON DELETE CASCADE
);
CREATE TABLE marathon.photo_match_evidence (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),organization_id uuid NOT NULL,event_id uuid NOT NULL,
  match_id uuid NOT NULL,photo_id uuid NOT NULL,registration_id uuid NOT NULL,
  source_kind text NOT NULL CHECK(source_kind IN ('bib','face','manual')),
  detected_bib_id uuid,detected_face_id uuid,face_enrollment_id uuid,
  confidence numeric(5,2) CHECK(confidence BETWEEN 0 AND 100),
  is_active boolean NOT NULL DEFAULT false,evaluated_revision bigint NOT NULL DEFAULT 0 CHECK(evaluated_revision>=0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT(organization_id,event_id,match_id,source_kind,
    detected_bib_id,detected_face_id,face_enrollment_id),
  FOREIGN KEY(organization_id,event_id,photo_id,registration_id,match_id)
    REFERENCES marathon.photo_registration_matches(organization_id,event_id,photo_id,registration_id,id)
    ON DELETE CASCADE,
  FOREIGN KEY(organization_id,event_id,photo_id,detected_bib_id)
    REFERENCES marathon.detected_bibs(organization_id,event_id,photo_id,id),
  FOREIGN KEY(organization_id,event_id,photo_id,detected_face_id)
    REFERENCES marathon.detected_faces(organization_id,event_id,photo_id,id),
  FOREIGN KEY(organization_id,event_id,registration_id,face_enrollment_id)
    REFERENCES marathon.face_enrollments(organization_id,event_id,registration_id,id),
  CHECK((source_kind='bib' AND detected_bib_id IS NOT NULL AND detected_face_id IS NULL
      AND face_enrollment_id IS NULL) OR
    (source_kind='face' AND detected_bib_id IS NULL AND detected_face_id IS NOT NULL
      AND face_enrollment_id IS NOT NULL) OR
    (source_kind='manual' AND detected_bib_id IS NULL AND detected_face_id IS NULL
      AND face_enrollment_id IS NULL))
);
INSERT INTO marathon.photo_match_evidence(organization_id,event_id,match_id,photo_id,registration_id,
    source_kind,detected_bib_id,detected_face_id,face_enrollment_id,confidence)
  SELECT organization_id,event_id,id,photo_id,registration_id,source_kind,detected_bib_id,
    detected_face_id,face_enrollment_id,confidence FROM marathon.photo_registration_matches;
CREATE TABLE marathon.photo_match_validity_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),organization_id uuid NOT NULL,event_id uuid NOT NULL,
  match_id uuid NOT NULL,from_active boolean,to_active boolean NOT NULL,
  evaluated_revision bigint NOT NULL,reason text NOT NULL
    CHECK(reason IN ('evidence_pending','evidence_valid','evidence_outdated','review_required')),
  occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY(organization_id,event_id,match_id)
    REFERENCES marathon.photo_registration_matches(organization_id,event_id,id) ON DELETE CASCADE
);
CREATE INDEX bib_matching_by_photo ON marathon.photo_match_evidence(organization_id,event_id,photo_id);
ALTER TABLE marathon.job_publications ADD COLUMN rematch_page_id uuid,
  ADD FOREIGN KEY(organization_id,event_id,rematch_page_id)
    REFERENCES marathon.bib_rematch_pages(organization_id,event_id,id) ON DELETE CASCADE;
ALTER TABLE marathon.job_publications DROP CONSTRAINT job_publications_purpose_check;
ALTER TABLE marathon.job_publications ADD CHECK(purpose IN ('validation','processing','cleanup','bib_rematch')),
  ADD CHECK((purpose='bib_rematch')=(rematch_page_id IS NOT NULL)),
  ADD CHECK(purpose<>'bib_rematch' OR id=rematch_page_id);
DO $rls$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['bib_rematch_state','bib_rematch_pages','bib_rematch_jobs',
      'photo_match_evidence','photo_match_validity_events','photo_bib_snapshots','photo_bib_evaluations'] LOOP
    EXECUTE format('ALTER TABLE marathon.%I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE marathon.%I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('CREATE POLICY tenant_isolation ON marathon.%I USING '
      ||'(organization_id=NULLIF(current_setting(''marathon.organization_id'',true),'''')::uuid) '
      ||'WITH CHECK (organization_id=NULLIF(current_setting(''marathon.organization_id'',true),'''')::uuid)',t);
    EXECUTE format('REVOKE ALL ON marathon.%I FROM PUBLIC,marathon_app_role,marathon_worker_role,'
      ||'marathon_identity_role,marathon_public_role',t);
    EXECUTE format('GRANT SELECT ON marathon.%I TO marathon_app_role,marathon_worker_role,'
      ||'marathon_bib_matching',t);
    EXECUTE format('GRANT INSERT,UPDATE ON marathon.%I TO marathon_bib_matching',t);
  END LOOP;
END;
$rls$;
REVOKE UPDATE ON marathon.photo_match_validity_events,marathon.photo_bib_snapshots FROM marathon_bib_matching;
GRANT INSERT ON marathon.photo_bib_snapshots TO marathon_worker_role;
GRANT USAGE ON SCHEMA marathon TO marathon_bib_matching;
GRANT SELECT(id,organization_id) ON marathon.events TO marathon_bib_matching;
GRANT SELECT(id,event_id,bib_number,status) ON marathon.registrations TO marathon_bib_matching;
GRANT SELECT ON marathon.event_bib_rules,marathon.detected_bibs,marathon.photo_registration_matches,
  marathon.photo_processing_jobs TO marathon_bib_matching;
GRANT SELECT(id,organization_id,event_id) ON marathon.photos TO marathon_bib_matching;
GRANT SELECT(id,event_id,registration_id,status,revoked_at) ON marathon.face_enrollments TO marathon_bib_matching;
GRANT SELECT(event_id,registration_id,consent_kind,action,consent_version,expires_at)
  ON marathon.participant_consent_events TO marathon_bib_matching;
GRANT SELECT(event_id,face_search_enabled,face_indexing_enabled,collection_deleted_at,
  collection_deletion_requested_at,face_retention_until) ON marathon.event_ai_configs
  TO marathon_bib_matching;
GRANT INSERT ON marathon.photo_registration_matches,marathon.photo_processing_jobs,
  marathon.job_publications TO marathon_bib_matching;
GRANT UPDATE(is_active,evaluated_revision,validity_reason)
  ON marathon.photo_registration_matches TO marathon_bib_matching;
GRANT SELECT ON marathon.job_publications TO marathon_bib_matching;
-- The existing invoker review-history trigger runs during candidate INSERT.
GRANT INSERT ON marathon.photo_match_reviews TO marathon_bib_matching;
-- Preserve legacy column rights; new internal validity columns get no service writes.
REVOKE INSERT,UPDATE ON marathon.photo_registration_matches FROM marathon_app_role,marathon_worker_role;
GRANT INSERT(id,organization_id,event_id,photo_id,registration_id,source_kind,decision,confidence,
  detected_face_id,detected_bib_id,face_enrollment_id,reviewed_by_membership_id,reviewed_at,
  review_reason,created_at),UPDATE(id,organization_id,event_id,photo_id,registration_id,source_kind,
  decision,confidence,detected_face_id,detected_bib_id,face_enrollment_id,reviewed_by_membership_id,
  reviewed_at,review_reason,created_at) ON marathon.photo_registration_matches
  TO marathon_app_role,marathon_worker_role;
CREATE FUNCTION marathon.lock_bib_event(p_event uuid) RETURNS bigint LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; r bigint;
BEGIN
  IF NOT EXISTS(SELECT 1 FROM marathon.events WHERE organization_id=o AND id=p_event) THEN
    RAISE EXCEPTION 'bib scope denied' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('bib-event:'||o::text||':'||p_event::text,0));
  INSERT INTO marathon.bib_rematch_state(organization_id,event_id) VALUES(o,p_event)
    ON CONFLICT DO NOTHING;
  SELECT revision INTO STRICT r FROM marathon.bib_rematch_state WHERE organization_id=o AND event_id=p_event;
  RETURN r;
END;
$fn$;
CREATE FUNCTION marathon.request_bib_rematch(p_event uuid) RETURNS void LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; page uuid;
BEGIN
  PERFORM marathon.lock_bib_event(p_event);
  UPDATE marathon.bib_rematch_state SET revision=revision+1 WHERE organization_id=o AND event_id=p_event;
  IF NOT EXISTS(SELECT 1 FROM marathon.bib_rematch_pages
      WHERE organization_id=o AND event_id=p_event AND status='queued') THEN
    INSERT INTO marathon.bib_rematch_pages(organization_id,event_id) VALUES(o,p_event) RETURNING id INTO page;
    INSERT INTO marathon.job_publications(id,organization_id,event_id,purpose,rematch_page_id)
      VALUES(page,o,p_event,'bib_rematch',page);
  END IF;
END;
$fn$;
CREATE FUNCTION marathon.bib_edit_lock() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE old_context text:=current_setting('marathon.organization_id',true); o uuid; e uuid;
BEGIN
  IF TG_TABLE_NAME='registrations' AND TG_OP='UPDATE' THEN
    IF ROW(OLD.organization_id,OLD.event_id,OLD.id) IS DISTINCT FROM
        ROW(NEW.organization_id,NEW.event_id,NEW.id) THEN
      RAISE EXCEPTION 'registration scope is immutable' USING ERRCODE='42501';
    END IF;
  END IF;
  IF TG_OP='DELETE' THEN o:=OLD.organization_id;e:=OLD.event_id;
  ELSE o:=NEW.organization_id;e:=NEW.event_id; END IF;
  PERFORM set_config('marathon.organization_id',o::text,true);
  PERFORM marathon.lock_bib_event(e);
  PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true);
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$fn$;
CREATE TRIGGER a_bib_registration_lock BEFORE INSERT OR UPDATE OR DELETE ON marathon.registrations
  FOR EACH ROW EXECUTE FUNCTION marathon.bib_edit_lock();
CREATE TRIGGER a_bib_rules_lock BEFORE UPDATE ON marathon.event_bib_rules
  FOR EACH ROW EXECUTE FUNCTION marathon.bib_edit_lock();
CREATE TRIGGER a_bib_correction_lock BEFORE UPDATE OF corrected_bib_number ON marathon.detected_bibs
  FOR EACH ROW EXECUTE FUNCTION marathon.bib_edit_lock();
CREATE TRIGGER a_bib_match_lock BEFORE INSERT ON marathon.photo_registration_matches
  FOR EACH ROW EXECUTE FUNCTION marathon.bib_edit_lock();
CREATE FUNCTION marathon.bib_roster_changed() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE row_scope record; old_context text:=current_setting('marathon.organization_id',true);
BEGIN
  IF TG_OP='UPDATE' THEN
    FOR row_scope IN SELECT DISTINCT n.organization_id,n.event_id FROM new_rows n JOIN old_rows b ON n.id=b.id
      WHERE ROW(n.bib_number,n.status) IS DISTINCT FROM ROW(b.bib_number,b.status) LOOP
      PERFORM set_config('marathon.organization_id',row_scope.organization_id::text,true);
      PERFORM marathon.request_bib_rematch(row_scope.event_id);
    END LOOP;
  ELSIF TG_OP='INSERT' THEN
    FOR row_scope IN SELECT DISTINCT organization_id,event_id FROM new_rows LOOP
      PERFORM set_config('marathon.organization_id',row_scope.organization_id::text,true);
      PERFORM marathon.request_bib_rematch(row_scope.event_id);
    END LOOP;
  ELSE
    FOR row_scope IN SELECT DISTINCT organization_id,event_id FROM old_rows LOOP
      PERFORM set_config('marathon.organization_id',row_scope.organization_id::text,true);
      PERFORM marathon.request_bib_rematch(row_scope.event_id);
    END LOOP;
  END IF;
  PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true); RETURN NULL;
END;
$fn$;
CREATE TRIGGER bib_roster_insert AFTER INSERT ON marathon.registrations
  REFERENCING NEW TABLE AS new_rows FOR EACH STATEMENT EXECUTE FUNCTION marathon.bib_roster_changed();
CREATE TRIGGER bib_roster_update AFTER UPDATE ON marathon.registrations
  REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows FOR EACH STATEMENT EXECUTE FUNCTION marathon.bib_roster_changed();
CREATE TRIGGER bib_roster_delete AFTER DELETE ON marathon.registrations
  REFERENCING OLD TABLE AS old_rows FOR EACH STATEMENT EXECUTE FUNCTION marathon.bib_roster_changed();
CREATE FUNCTION marathon.bib_settings_changed() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE old_context text:=current_setting('marathon.organization_id',true);
BEGIN
  PERFORM set_config('marathon.organization_id',NEW.organization_id::text,true);
  PERFORM marathon.request_bib_rematch(NEW.event_id);
  PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true);RETURN NEW;
END;
$fn$;
CREATE TRIGGER bib_rules_changed AFTER UPDATE ON marathon.event_bib_rules FOR EACH ROW
  WHEN (ROW(OLD.allowed_characters,OLD.min_length,OLD.max_length,OLD.prefix) IS DISTINCT FROM
    ROW(NEW.allowed_characters,NEW.min_length,NEW.max_length,NEW.prefix))
  EXECUTE FUNCTION marathon.bib_settings_changed();
CREATE TRIGGER bib_correction_changed AFTER UPDATE OF corrected_bib_number ON marathon.detected_bibs
  FOR EACH ROW WHEN (OLD.corrected_bib_number IS DISTINCT FROM NEW.corrected_bib_number)
  EXECUTE FUNCTION marathon.bib_settings_changed();
CREATE TRIGGER bib_consent_changed AFTER INSERT ON marathon.participant_consent_events
  FOR EACH ROW WHEN (NEW.action='withdrawn' AND NEW.consent_kind IN ('face_enrollment','face_search'))
  EXECUTE FUNCTION marathon.bib_settings_changed();
CREATE FUNCTION marathon.refresh_photo_match_validity(p_event uuid,p_photo uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; r bigint;
BEGIN
  r:=marathon.lock_bib_event(p_event);
  UPDATE marathon.photo_match_evidence x SET evaluated_revision=r,is_active=EXISTS(
    SELECT 1 FROM marathon.registrations g WHERE g.event_id=p_event AND g.id=x.registration_id
    AND g.status='active' AND (
      x.source_kind='manual' OR
      x.source_kind='bib' AND EXISTS(SELECT 1 FROM marathon.detected_bibs b
        JOIN marathon.event_bib_rules f ON f.organization_id=b.organization_id AND f.event_id=b.event_id
        WHERE b.organization_id=o AND b.event_id=p_event AND b.id=x.detected_bib_id AND b.photo_id=p_photo
          AND COALESCE(b.corrected_bib_number,b.raw_ocr_text)=g.bib_number
          AND length(g.bib_number) BETWEEN f.min_length AND f.max_length
          AND translate(g.bib_number,f.allowed_characters,'')=''
          AND (f.prefix IS NULL OR left(g.bib_number,length(f.prefix))=f.prefix)) OR
      x.source_kind='face' AND EXISTS(SELECT 1 FROM marathon.event_ai_configs ai
        WHERE ai.event_id=p_event AND ai.face_search_enabled AND ai.face_indexing_enabled
          AND ai.collection_deleted_at IS NULL AND ai.collection_deletion_requested_at IS NULL
          AND (ai.face_retention_until IS NULL OR ai.face_retention_until>now()))
      AND EXISTS(SELECT 1 FROM marathon.face_enrollments fe
        WHERE fe.event_id=p_event AND fe.registration_id=g.id AND fe.id=x.face_enrollment_id
          AND fe.status='active' AND fe.revoked_at IS NULL)
      AND EXISTS(SELECT 1 FROM marathon.participant_consent_events c WHERE c.event_id=p_event
        AND c.registration_id=g.id AND c.consent_kind='face_search' AND c.action='granted'
        AND (c.expires_at IS NULL OR c.expires_at>now())
        AND c.consent_version=(SELECT max(consent_version) FROM marathon.participant_consent_events
          WHERE event_id=p_event AND registration_id=g.id AND consent_kind='face_search'))))
    WHERE x.organization_id=o AND x.event_id=p_event AND x.photo_id=p_photo;
  UPDATE marathon.photo_registration_matches m SET evaluated_revision=r,
    is_active=(v.valid AND (m.is_active OR m.decision<>'approved')),
    validity_reason=CASE WHEN NOT v.valid THEN 'evidence_outdated'
      WHEN NOT m.is_active AND m.decision='approved' THEN 'review_required' ELSE 'evidence_valid' END
    FROM (SELECT match_id,bool_or(is_active) AS valid FROM marathon.photo_match_evidence
      WHERE organization_id=o AND event_id=p_event AND photo_id=p_photo GROUP BY match_id) v
    WHERE m.organization_id=o AND m.event_id=p_event AND m.id=v.match_id;
  INSERT INTO marathon.photo_bib_evaluations(organization_id,event_id,photo_id,revision)
    VALUES(o,p_event,p_photo,r) ON CONFLICT(organization_id,event_id,photo_id)
    DO UPDATE SET revision=EXCLUDED.revision;
END;
$fn$;
CREATE FUNCTION marathon.capture_match_evidence() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE old_context text:=current_setting('marathon.organization_id',true);
BEGIN
  PERFORM set_config('marathon.organization_id',NEW.organization_id::text,true);
  PERFORM marathon.lock_bib_event(NEW.event_id);
  INSERT INTO marathon.photo_match_evidence(organization_id,event_id,match_id,photo_id,registration_id,
      source_kind,detected_bib_id,detected_face_id,face_enrollment_id,confidence)
    VALUES(NEW.organization_id,NEW.event_id,NEW.id,NEW.photo_id,NEW.registration_id,NEW.source_kind,
      NEW.detected_bib_id,NEW.detected_face_id,NEW.face_enrollment_id,NEW.confidence) ON CONFLICT DO NOTHING;
  PERFORM marathon.refresh_photo_match_validity(NEW.event_id,NEW.photo_id);
  PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true);RETURN NEW;
END;
$fn$;
CREATE TRIGGER capture_source_evidence AFTER INSERT OR UPDATE OF source_kind,detected_bib_id,
  detected_face_id,face_enrollment_id ON marathon.photo_registration_matches
  FOR EACH ROW EXECUTE FUNCTION marathon.capture_match_evidence();
CREATE FUNCTION marathon.audit_match_validity() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE old_context text:=current_setting('marathon.organization_id',true);
BEGIN
  IF TG_OP='INSERT' OR ROW(OLD.is_active,OLD.evaluated_revision,OLD.validity_reason)
      IS DISTINCT FROM ROW(NEW.is_active,NEW.evaluated_revision,NEW.validity_reason) THEN
    PERFORM set_config('marathon.organization_id',NEW.organization_id::text,true);
    INSERT INTO marathon.photo_match_validity_events(organization_id,event_id,match_id,
      from_active,to_active,evaluated_revision,reason) VALUES(NEW.organization_id,NEW.event_id,NEW.id,
      CASE WHEN TG_OP='INSERT' THEN NULL ELSE OLD.is_active END,NEW.is_active,NEW.evaluated_revision,NEW.validity_reason);
    PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true);
  END IF;RETURN NEW;
END;
$fn$;
CREATE TRIGGER audit_match_validity AFTER INSERT OR UPDATE OF is_active,evaluated_revision,validity_reason
  ON marathon.photo_registration_matches FOR EACH ROW EXECUTE FUNCTION marathon.audit_match_validity();
CREATE FUNCTION marathon.match_identity_immutable() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF ROW(OLD.organization_id,OLD.event_id,OLD.photo_id,OLD.registration_id,OLD.id)
      IS DISTINCT FROM ROW(NEW.organization_id,NEW.event_id,NEW.photo_id,NEW.registration_id,NEW.id) THEN
    RAISE EXCEPTION 'logical match identity is immutable';
  END IF; RETURN NEW;
END;
$fn$;
CREATE TRIGGER match_identity_immutable BEFORE UPDATE ON marathon.photo_registration_matches
  FOR EACH ROW EXECUTE FUNCTION marathon.match_identity_immutable();
CREATE FUNCTION marathon.match_evidence_immutable() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF ROW(OLD.id,OLD.organization_id,OLD.event_id,OLD.match_id,OLD.photo_id,OLD.registration_id,
      OLD.source_kind,OLD.detected_bib_id,OLD.detected_face_id,OLD.face_enrollment_id,OLD.confidence,OLD.created_at)
    IS DISTINCT FROM ROW(NEW.id,NEW.organization_id,NEW.event_id,NEW.match_id,NEW.photo_id,NEW.registration_id,
      NEW.source_kind,NEW.detected_bib_id,NEW.detected_face_id,NEW.face_enrollment_id,NEW.confidence,NEW.created_at) THEN
    RAISE EXCEPTION 'match source evidence is immutable';
  END IF;RETURN NEW;
END;
$fn$;
CREATE TRIGGER match_evidence_immutable BEFORE UPDATE ON marathon.photo_match_evidence
  FOR EACH ROW EXECUTE FUNCTION marathon.match_evidence_immutable();
CREATE FUNCTION marathon.contribute_photo_match(p_event uuid,p_photo uuid,p_registration uuid,
    p_kind text,p_bib uuid DEFAULT NULL,p_face uuid DEFAULT NULL,p_enrollment uuid DEFAULT NULL,
    p_confidence numeric DEFAULT NULL) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; result uuid;
BEGIN
  PERFORM marathon.lock_bib_event(p_event);
  IF p_kind NOT IN ('bib','face') OR p_kind IS NULL THEN
    RAISE EXCEPTION 'invalid recognition source' USING ERRCODE='22023';
  END IF;
  INSERT INTO marathon.photo_registration_matches(organization_id,event_id,photo_id,registration_id,
      source_kind,decision,detected_bib_id,detected_face_id,face_enrollment_id,confidence)
    VALUES(o,p_event,p_photo,p_registration,p_kind,'candidate',p_bib,p_face,p_enrollment,p_confidence)
    ON CONFLICT(organization_id,event_id,photo_id,registration_id) DO NOTHING RETURNING id INTO result;
  IF result IS NULL THEN
    SELECT id INTO STRICT result FROM marathon.photo_registration_matches
      WHERE organization_id=o AND event_id=p_event AND photo_id=p_photo AND registration_id=p_registration;
    INSERT INTO marathon.photo_match_evidence(organization_id,event_id,match_id,photo_id,registration_id,
        source_kind,detected_bib_id,detected_face_id,face_enrollment_id,confidence)
      VALUES(o,p_event,result,p_photo,p_registration,p_kind,p_bib,p_face,p_enrollment,p_confidence)
      ON CONFLICT DO NOTHING;
    PERFORM marathon.refresh_photo_match_validity(p_event,p_photo);
  END IF;RETURN result;
END;
$fn$;
CREATE FUNCTION marathon.schedule_bib_rematch_page(p_event uuid,p_page uuid,p_limit integer DEFAULT 100)
RETURNS TABLE(publication_id uuid) LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; r bigint;
  page marathon.bib_rematch_pages; photo uuid; ids uuid[]; job uuid; next_page uuid; version integer;
BEGIN
  IF p_limit IS NULL OR p_limit<1 OR p_limit>100 THEN RAISE EXCEPTION 'invalid rematch page limit'; END IF;
  r:=marathon.lock_bib_event(p_event);
  SELECT * INTO page FROM marathon.bib_rematch_pages WHERE organization_id=o AND event_id=p_event
    AND id=p_page FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'bib page denied' USING ERRCODE='42501'; END IF;
  IF page.status<>'queued' THEN RETURN; END IF;
  IF page.scan_revision<>r THEN page.after_photo:=NULL; END IF;
  SELECT array_agg(q.id ORDER BY q.id) INTO ids FROM (SELECT p.id FROM marathon.photos p
    WHERE p.organization_id=o AND p.event_id=p_event
      AND (page.after_photo IS NULL OR p.id>page.after_photo)
      AND NOT EXISTS(SELECT 1 FROM marathon.photo_bib_evaluations evaluation
        WHERE evaluation.organization_id=o AND evaluation.event_id=p_event
          AND evaluation.photo_id=p.id AND evaluation.revision=r)
      AND (EXISTS(SELECT 1 FROM marathon.photo_processing_jobs j WHERE j.organization_id=o
          AND j.event_id=p_event AND j.photo_id=p.id AND j.job_kind='bib_ocr' AND j.status='completed')
        OR EXISTS(SELECT 1 FROM marathon.photo_registration_matches m WHERE m.organization_id=o
          AND m.event_id=p_event AND m.photo_id=p.id)) ORDER BY p.id LIMIT p_limit) q;
  FOREACH photo IN ARRAY COALESCE(ids,ARRAY[]::uuid[]) LOOP
    SELECT job_id INTO job FROM marathon.bib_rematch_jobs WHERE organization_id=o AND event_id=p_event
      AND photo_id=photo AND revision=r;
    IF job IS NULL THEN
      -- Reserve version 1 for original OCR, even on legacy manual-only photos.
      SELECT GREATEST(COALESCE(max(processing_version),0)+1,2) INTO version
        FROM marathon.photo_processing_jobs
        WHERE organization_id=o AND event_id=p_event AND photo_id=photo AND job_kind='bib_ocr';
      INSERT INTO marathon.photo_processing_jobs(organization_id,event_id,photo_id,job_kind,processing_version)
        VALUES(o,p_event,photo,'bib_ocr',version) ON CONFLICT DO NOTHING RETURNING id INTO job;
      IF job IS NULL THEN SELECT id INTO STRICT job FROM marathon.photo_processing_jobs WHERE
        organization_id=o AND event_id=p_event AND photo_id=photo AND job_kind='bib_ocr'
        AND processing_version=version; END IF;
      INSERT INTO marathon.bib_rematch_jobs VALUES(o,p_event,photo,r,job);
      INSERT INTO marathon.job_publications(id,organization_id,event_id,purpose,processing_job_id)
        VALUES(job,o,p_event,'processing',job) ON CONFLICT DO NOTHING;
    END IF;
    publication_id:=job;RETURN NEXT;
  END LOOP;
  UPDATE marathon.bib_rematch_pages SET status='completed',finished_at=clock_timestamp()
    WHERE id=p_page AND organization_id=o AND event_id=p_event;
  UPDATE marathon.bib_rematch_state SET scan_revision=r WHERE organization_id=o AND event_id=p_event;
  IF cardinality(ids)=p_limit THEN
    INSERT INTO marathon.bib_rematch_pages(organization_id,event_id,after_photo,scan_revision)
      VALUES(o,p_event,ids[cardinality(ids)],r) RETURNING id INTO next_page;
    INSERT INTO marathon.job_publications(id,organization_id,event_id,purpose,rematch_page_id)
      VALUES(next_page,o,p_event,'bib_rematch',next_page);
    publication_id:=next_page;RETURN NEXT;
  END IF;
END;
$fn$;
CREATE VIEW marathon.current_photo_registration_matches WITH(security_invoker=true) AS
  SELECT m.* FROM marathon.photo_registration_matches m JOIN marathon.bib_rematch_state s
    ON (s.organization_id,s.event_id)=(m.organization_id,m.event_id)
    WHERE m.is_active AND m.evaluated_revision=s.revision;
GRANT SELECT ON marathon.current_photo_registration_matches TO marathon_app_role,marathon_worker_role;
GRANT CREATE ON SCHEMA marathon TO marathon_bib_matching;
DO $owners$
DECLARE f regprocedure;
BEGIN
  FOR f IN SELECT oid::regprocedure FROM pg_proc WHERE pronamespace='marathon'::regnamespace AND proname
    IN ('lock_bib_event','request_bib_rematch','bib_edit_lock','bib_roster_changed','bib_settings_changed',
        'refresh_photo_match_validity','capture_match_evidence','audit_match_validity','contribute_photo_match',
        'schedule_bib_rematch_page') LOOP
    EXECUTE format('ALTER FUNCTION %s OWNER TO marathon_bib_matching',f);
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC',f);
  END LOOP;
END;
$owners$;
REVOKE CREATE ON SCHEMA marathon FROM marathon_bib_matching;
REVOKE ALL ON FUNCTION marathon.match_identity_immutable(),marathon.match_evidence_immutable() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.lock_bib_event(uuid),marathon.refresh_photo_match_validity(uuid,uuid),
  marathon.contribute_photo_match(uuid,uuid,uuid,text,uuid,uuid,uuid,numeric),
  marathon.schedule_bib_rematch_page(uuid,uuid,integer) TO marathon_worker_role;
GRANT UPDATE(status,finished_at) ON marathon.bib_rematch_pages TO marathon_worker_role;

CREATE OR REPLACE FUNCTION marathon.validate_order_line()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE ord RECORD;
  product RECORD;
  eligible BOOLEAN;
  checked_order_id UUID;
  checked_organization_id UUID;
  checked_event_id UUID;
BEGIN
  -- Serialize item writes against checkout initiation for this order.
  IF TG_OP = 'DELETE' THEN
    checked_order_id := OLD.order_id;
    checked_organization_id := OLD.organization_id;
    checked_event_id := OLD.event_id;
  ELSE
    checked_order_id := NEW.order_id;
    checked_organization_id := NEW.organization_id;
    checked_event_id := NEW.event_id;
  END IF;
  SELECT * INTO ord FROM marathon.orders
   WHERE id = checked_order_id
     AND organization_id = checked_organization_id
     AND event_id = checked_event_id
   FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'order not found'; END IF;
  IF ord.status <> 'pending' OR EXISTS (
    SELECT 1 FROM marathon.payment_attempts p
    WHERE p.organization_id = ord.organization_id AND p.event_id = ord.event_id
      AND p.order_id = ord.id
  ) THEN RAISE EXCEPTION 'cannot mutate cart after checkout initiation'; END IF;

  IF TG_OP <> 'DELETE' THEN
    IF TG_OP = 'UPDATE' AND
       ROW(NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.order_id)
       IS DISTINCT FROM
       ROW(OLD.organization_id, OLD.event_id, OLD.registration_id, OLD.order_id) THEN
      RAISE EXCEPTION 'cannot move an order line to another order or runner';
    END IF;
    SELECT * INTO product FROM marathon.photo_products
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND id = NEW.product_id;
    IF NOT FOUND OR NOT product.active
       OR product.product_kind <> NEW.product_kind_snapshot
       OR product.currency <> NEW.currency OR product.currency <> ord.currency
       OR product.price_minor <> NEW.unit_price_minor THEN
      RAISE EXCEPTION 'order item must snapshot current active product and currency';
    END IF;
    IF NEW.product_kind_snapshot = 'single_photo' THEN
      SELECT EXISTS (
        SELECT 1 FROM marathon.current_photo_registration_matches m
        JOIN marathon.photos ph ON ph.organization_id = m.organization_id
         AND ph.event_id = m.event_id AND ph.id = m.photo_id
        WHERE m.organization_id = NEW.organization_id AND m.event_id = NEW.event_id
          AND m.registration_id = NEW.registration_id AND m.photo_id = NEW.photo_id
          AND m.decision = 'approved' AND ph.publication_status = 'published'
      ) INTO eligible;
      IF NOT eligible THEN RAISE EXCEPTION 'single photo is not approved and published for runner'; END IF;
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$fn$;

CREATE OR REPLACE FUNCTION marathon.validate_download_event()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE entitled BOOLEAN;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM marathon.download_entitlements e
    JOIN marathon.photos p ON p.organization_id = e.organization_id
      AND p.event_id = e.event_id AND p.id = NEW.photo_id
    WHERE e.organization_id = NEW.organization_id AND e.event_id = NEW.event_id
      AND e.registration_id = NEW.registration_id AND e.id = NEW.entitlement_id
      AND e.revoked_at IS NULL AND e.valid_from <= now()
      AND (e.valid_until IS NULL OR e.valid_until > now())
      AND (e.access_kind = 'event_all' OR (e.access_kind = 'photo' AND e.photo_id = NEW.photo_id))
      AND p.publication_status = 'published'
      AND EXISTS (
        SELECT 1 FROM marathon.current_photo_registration_matches m
        WHERE m.organization_id = NEW.organization_id AND m.event_id = NEW.event_id
          AND m.registration_id = NEW.registration_id AND m.photo_id = NEW.photo_id
          AND m.decision = 'approved'
      )
  ) INTO entitled;
  IF NOT entitled THEN
    RAISE EXCEPTION 'download requires current entitlement and approved published match';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE OR REPLACE FUNCTION marathon.apply_face_consent_withdrawal()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF NEW.action = 'withdrawn' AND NEW.consent_kind IN ('face_enrollment','face_search') THEN
    UPDATE marathon.face_enrollments
       SET status = CASE WHEN provider_face_reference IS NULL THEN 'revoked'
                         ELSE 'deletion_pending' END,
           revoked_at = COALESCE(revoked_at, NEW.recorded_at),
           provider_deletion_requested_at = CASE
             WHEN provider_face_reference IS NOT NULL
             THEN COALESCE(provider_deletion_requested_at, now())
             ELSE provider_deletion_requested_at END
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id
       AND status IN ('pending','active');
    UPDATE marathon.face_search_requests
       SET status = 'rejected', processed_at = GREATEST(now(),requested_at)
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.registration_id
       AND status IN ('authorized','processing');
    -- Durable revisions invalidate associations; retain human review decisions.
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE OR REPLACE FUNCTION marathon.revoke_inactive_registration_face_access()
RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
  IF OLD.status = 'active' AND NEW.status <> 'active' THEN
    PERFORM marathon.lock_runner_consent(NEW.organization_id,NEW.event_id,NEW.id);
    UPDATE marathon.face_enrollments
       SET status = CASE WHEN provider_face_reference IS NULL THEN 'revoked'
                         ELSE 'deletion_pending' END,
           revoked_at = COALESCE(revoked_at,now()),
           provider_deletion_requested_at = CASE
             WHEN provider_face_reference IS NOT NULL
             THEN COALESCE(provider_deletion_requested_at,now())
             ELSE provider_deletion_requested_at END
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.id AND status IN ('pending','active');
    UPDATE marathon.face_search_requests
       SET status='rejected',processed_at=GREATEST(now(),requested_at)
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND registration_id = NEW.id AND status IN ('authorized','processing');
    -- Durable revisions invalidate associations; retain human review decisions.
  END IF;
  RETURN NEW;
END;
$fn$;

-- Corrections invalidate validity through the revision trigger, never review decisions.
CREATE OR REPLACE FUNCTION marathon.validate_bib_correction() RETURNS trigger
LANGUAGE plpgsql AS $fn$ BEGIN RETURN NEW; END; $fn$;

DO $backfill$
DECLARE row_scope record; old_context text:=current_setting('marathon.organization_id',true);
BEGIN
  FOR row_scope IN SELECT DISTINCT organization_id,event_id,photo_id
      FROM marathon.photo_registration_matches LOOP
    PERFORM set_config('marathon.organization_id',row_scope.organization_id::text,true);
    PERFORM marathon.refresh_photo_match_validity(row_scope.event_id,row_scope.photo_id);
  END LOOP;
  PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true);
END; $backfill$;
