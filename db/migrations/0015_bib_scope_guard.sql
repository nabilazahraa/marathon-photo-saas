-- 0015: tenant-context guard for the bib edit trigger (AI security review of P3-009, L1).
-- Forward only. Frozen v0.2 and migrations 0001-0014 are unchanged.
-- PostgreSQL runs RLS WITH CHECK after BEFORE ROW triggers. bib_edit_lock switches
-- marathon.organization_id to the row's organization before that check, so a row
-- written with another tenant's organization_id could take that tenant's advisory
-- lock and lazily create its rematch state before RLS rejects the write. For
-- logins that RLS applies to, refuse a row when the tenant context is unset (RLS
-- would deny it anyway) or names a different organization. RLS-bypassing logins
-- (superuser or BYPASSRLS migration/operator/test-fixture writes) keep the existing
-- behaviour; service LOGINs are verified at startup to be neither.
CREATE OR REPLACE FUNCTION marathon.bib_edit_lock() RETURNS trigger LANGUAGE plpgsql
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
  IF NULLIF(old_context,'')::uuid IS DISTINCT FROM o
    AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles r WHERE r.rolname=session_user
      AND (r.rolsuper OR r.rolbypassrls)) THEN
    RAISE EXCEPTION 'bib tenant context mismatch' USING ERRCODE='42501';
  END IF;
  PERFORM set_config('marathon.organization_id',o::text,true);
  PERFORM marathon.lock_bib_event(e);
  PERFORM set_config('marathon.organization_id',COALESCE(old_context,''),true);
  IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END;
$fn$;
-- CREATE OR REPLACE keeps the marathon_bib_matching owner and ACL; restate the ACL.
REVOKE ALL ON FUNCTION marathon.bib_edit_lock() FROM PUBLIC;
