-- P2-019/P2-020 review fixes. Independent security/schema approval remains pending.
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_mutation_guard') THEN
    CREATE ROLE marathon_mutation_guard NOLOGIN NOSUPERUSER NOBYPASSRLS
      NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='marathon_mutation_guard'
    AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication))
    OR EXISTS (SELECT FROM pg_auth_members m WHERE
      m.member='marathon_mutation_guard'::regrole OR
      (m.roleid='marathon_mutation_guard'::regrole AND NOT (
        current_user='marathon_initializer' AND session_user=current_user
        AND m.member=current_user::regrole
        AND EXISTS (SELECT FROM pg_roles r WHERE r.oid=m.member
          AND r.rolcanlogin AND r.rolcreaterole
          AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR r.rolreplication))
        AND ((m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
          OR (NOT m.admin_option AND m.inherit_option AND m.set_option
            AND m.grantor=m.member))
      )))
  THEN RAISE EXCEPTION 'unsafe mutation guard role'; END IF;
END;
$roles$;
GRANT USAGE ON SCHEMA marathon TO marathon_mutation_guard;
-- PostgreSQL row locking requires UPDATE on at least one column. Only the isolated
-- NOLOGIN function owner receives it; neither API LOGIN inherits this role.
GRANT SELECT (id, auth_subject, status), UPDATE (status) ON marathon.app_users
  TO marathon_mutation_guard;

-- Private, short-lived cross-principal handoff. No API role can inspect or alter it.
CREATE TABLE marathon.mutation_identity_tickets (
  id uuid PRIMARY KEY DEFAULT pg_catalog.gen_random_uuid(),
  user_id uuid NOT NULL,
  auth_subject text NOT NULL,
  organization_id uuid NOT NULL,
  backend_pid integer NOT NULL,
  transaction_id xid8 NOT NULL,
  app_login name NOT NULL,
  expires_at timestamptz NOT NULL DEFAULT (pg_catalog.clock_timestamp() + interval '30 seconds')
);
ALTER TABLE marathon.mutation_identity_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.mutation_identity_tickets FORCE ROW LEVEL SECURITY;
CREATE POLICY mutation_guard_private ON marathon.mutation_identity_tickets
  TO marathon_mutation_guard USING (true) WITH CHECK (true);
REVOKE ALL ON marathon.mutation_identity_tickets FROM PUBLIC,
  marathon_app_role, marathon_identity_role, marathon_worker_role, marathon_public_role;
GRANT SELECT, INSERT, DELETE ON marathon.mutation_identity_tickets TO marathon_mutation_guard;
GRANT UPDATE (id) ON marathon.mutation_identity_tickets TO marathon_mutation_guard;

CREATE FUNCTION marathon.issue_mutation_identity_ticket(
  p_subject text, p_org uuid, p_pid integer, p_xid xid8, p_login name)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $function$
DECLARE v_user uuid; v_ticket uuid;
BEGIN
  IF NOT pg_catalog.pg_has_role(session_user, 'marathon_identity_role', 'MEMBER')
    OR NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname=session_user AND rolcanlogin
      AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
    OR EXISTS (SELECT FROM pg_catalog.pg_roles r
      WHERE pg_catalog.pg_has_role(session_user,r.oid,'MEMBER')
        AND r.rolname NOT IN (session_user,'marathon_identity_role'))
    OR p_org IS NULL OR p_pid IS NULL OR p_xid IS NULL OR p_login IS NULL
    OR NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname=p_login AND rolcanlogin
      AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
    OR NOT pg_catalog.pg_has_role(p_login, 'marathon_app_role', 'MEMBER')
  THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  -- p_subject comes only from the verified-subject identity adapter, never an HTTP body.
  SELECT u.id INTO v_user FROM marathon.app_users u
    WHERE u.auth_subject=p_subject AND u.status='active';
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='28000'; END IF;
  -- Bounded opportunistic cleanup of abandoned/rolled-back tickets. Never wait for
  -- tickets being consumed by an in-flight tenant transaction.
  DELETE FROM marathon.mutation_identity_tickets WHERE id IN (
    SELECT t.id FROM marathon.mutation_identity_tickets t
    WHERE t.expires_at < pg_catalog.clock_timestamp() LIMIT 100 FOR UPDATE SKIP LOCKED);
  INSERT INTO marathon.mutation_identity_tickets
    (user_id,auth_subject,organization_id,backend_pid,transaction_id,app_login)
  VALUES (v_user,p_subject,p_org,p_pid,p_xid,p_login) RETURNING id INTO v_ticket;
  RETURN v_ticket;
END;
$function$;

CREATE FUNCTION marathon.lock_mutation_identity(p_ticket uuid)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, marathon, pg_temp AS $function$
DECLARE v_id uuid; v_subject text; v_user uuid;
BEGIN
  IF NOT pg_catalog.pg_has_role(session_user, 'marathon_app_role', 'MEMBER')
    OR NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname=session_user AND rolcanlogin
      AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication))
    OR EXISTS (SELECT FROM pg_catalog.pg_roles r
      WHERE pg_catalog.pg_has_role(session_user,r.oid,'MEMBER')
        AND r.rolname NOT IN (session_user,'marathon_app_role')) THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE='42501';
  END IF;
  DELETE FROM marathon.mutation_identity_tickets t
    WHERE t.id=p_ticket AND t.backend_pid=pg_catalog.pg_backend_pid()
      AND t.transaction_id=pg_catalog.pg_current_xact_id() AND t.app_login=session_user
      AND t.organization_id::text=pg_catalog.current_setting('marathon.organization_id', true)
      AND t.expires_at > pg_catalog.clock_timestamp()
    RETURNING t.user_id, t.auth_subject INTO v_id, v_subject;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='28000'; END IF;
  -- This SHARE lock belongs to the CALLER'S transaction, not the issuer backend.
  SELECT u.id INTO v_user FROM marathon.app_users u
    WHERE u.id=v_id AND u.auth_subject=v_subject AND u.status='active'
    FOR SHARE;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='28000'; END IF;
  RETURN v_user;
END;
$function$;
GRANT CREATE ON SCHEMA marathon TO marathon_mutation_guard;
ALTER FUNCTION marathon.issue_mutation_identity_ticket(text,uuid,integer,xid8,name)
  OWNER TO marathon_mutation_guard;
ALTER FUNCTION marathon.lock_mutation_identity(uuid) OWNER TO marathon_mutation_guard;
REVOKE CREATE ON SCHEMA marathon FROM marathon_mutation_guard;
REVOKE ALL ON FUNCTION marathon.issue_mutation_identity_ticket(text,uuid,integer,xid8,name)
  FROM PUBLIC;
REVOKE ALL ON FUNCTION marathon.lock_mutation_identity(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.issue_mutation_identity_ticket(text,uuid,integer,xid8,name)
  TO marathon_identity_role;
GRANT EXECUTE ON FUNCTION marathon.lock_mutation_identity(uuid) TO marathon_app_role;
