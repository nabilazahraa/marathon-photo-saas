-- 0032 P4-009: organization owners and admins may upload photos. Forward only; frozen v0.2
-- and migrations 0001-0031 are unchanged.
--
-- Owner decision (nabilazahraa, 12 December 2026): owners and admins upload to any event of
-- their organization without an event assignment; photographers keep needing an active
-- photographer assignment for the event. Billing and viewer members never upload.
--
-- The API checks this when a batch, session, part or completion is requested. The worker
-- rechecks it here, under the same lock order as staff mutation (identity -> organization
-- -> membership -> assignment -> event -> batch -> session), before it reads an original.
-- Only the role rule changes; signature, owner, search_path, SECURITY DEFINER and grants are
-- kept by CREATE OR REPLACE.
CREATE OR REPLACE FUNCTION marathon.lock_validation_scope(p_job uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE v_org uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid;
  v_user uuid; v_member uuid; v_event uuid; v_batch uuid; v_upload uuid; v_role text;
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
  SELECT role INTO v_role FROM marathon.organization_memberships WHERE id=v_member
    AND organization_id=v_org AND user_id=v_user AND status='active'
    AND role IN ('owner','admin','photographer') FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  IF v_role='photographer' THEN
    PERFORM 1 FROM marathon.event_staff_assignments WHERE organization_id=v_org
      AND event_id=v_event AND membership_id=v_member AND event_role='photographer'
      AND status='active' FOR SHARE;
    IF NOT FOUND THEN RETURN false; END IF;
  END IF;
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
