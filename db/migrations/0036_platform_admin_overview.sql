-- P6-039: platform oversight is an explicit S12 definer capability, never a tenant bypass.
-- All entrypoints recheck the live admin grant. Runtime LOGIN groups get EXECUTE only.
-- Existing tenant policies, roles, membership checks and the frozen baseline are unchanged.
-- No participant identity, object keys, biometric identifiers, tokens or raw audit metadata.
GRANT SELECT (id,organization_id,name,slug,status,starts_at,timezone_name,location_label,gallery_mode,created_at,published_at,brand_primary_color) ON marathon.events TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.events FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (organization_id,event_id,prepaid) ON marathon.event_gallery_settings TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.event_gallery_settings FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,code,name,distance_m,sort_order,status) ON marathon.event_races TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.event_races FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,race_id,name,distance_m,sort_order,status) ON marathon.event_checkpoints TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.event_checkpoints FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,status) ON marathon.registrations TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.registrations FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,processing_status,publication_status,byte_size) ON marathon.photos TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.photos FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,status) ON marathon.photo_processing_jobs TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.photo_processing_jobs FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,status) ON marathon.photo_validation_jobs TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.photo_validation_jobs FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,merchant_account_id,currency,total_minor,status) ON marathon.orders TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.orders FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,provider,provider_merchant_reference) ON marathon.merchant_accounts TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.merchant_accounts FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (organization_id,event_id,order_id,amount_minor,status) ON marathon.refunds TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.refunds FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (organization_id,currency,amount_minor) ON marathon.organizer_payouts TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.organizer_payouts FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,product_kind,price_minor,currency,active) ON marathon.photo_products TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.photo_products FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (organization_id,event_id,status,currency) ON marathon.event_payment_settings TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.event_payment_settings FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,membership_id,event_role,status) ON marathon.event_staff_assignments TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.event_staff_assignments FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (organization_id,event_id,face_indexing_enabled,face_search_enabled,face_retention_until) ON marathon.event_ai_configs TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.event_ai_configs FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,event_id,action,resource_type,resource_id,occurred_at) ON marathon.audit_events TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.audit_events FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
GRANT SELECT (id,organization_id,action,resource_type,resource_id,occurred_at) ON marathon.platform_audit_events TO marathon_platform_admin_resolver;

GRANT UPDATE (name,starts_at,timezone_name,location_label) ON marathon.events
  TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_read ON marathon.platform_audit_events FOR SELECT
  TO marathon_platform_admin_resolver USING (true);
CREATE POLICY platform_overview_edit ON marathon.events FOR UPDATE
  TO marathon_platform_admin_resolver USING (true) WITH CHECK (true);

CREATE FUNCTION marathon.admin_overview(p_actor uuid,p_org uuid DEFAULT NULL,p_event uuid DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE result jsonb; event_org uuid;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF p_event IS NOT NULL THEN
    SELECT e.organization_id INTO event_org FROM marathon.events e WHERE e.id=p_event;
    IF NOT FOUND OR (p_org IS NOT NULL AND p_org<>event_org) THEN
      RAISE EXCEPTION 'not found' USING ERRCODE='P0002';
    END IF;
    p_org := event_org;
  END IF;
  IF p_org IS NOT NULL AND NOT EXISTS(SELECT 1 FROM marathon.organizations o WHERE o.id=p_org) THEN
    RAISE EXCEPTION 'not found' USING ERRCODE='P0002';
  END IF;
  WITH scope AS (
    SELECT e.id,e.organization_id,e.status FROM marathon.events e
      WHERE (p_org IS NULL OR e.organization_id=p_org) AND (p_event IS NULL OR e.id=p_event)
  ), collected AS (
    SELECT o.id,o.organization_id,o.event_id,o.currency,o.total_minor,o.status,m.provider
      FROM marathon.orders o JOIN scope s ON s.organization_id=o.organization_id AND s.id=o.event_id
      JOIN marathon.merchant_accounts m ON m.organization_id=o.organization_id AND m.id=o.merchant_account_id
      WHERE m.provider_merchant_reference='platform:' || o.organization_id
  ), sales AS (
    SELECT c.currency,sum(c.total_minor)::text amount FROM collected c
      WHERE c.status IN ('paid','partially_refunded','refunded') GROUP BY c.currency
  ), refunded AS (
    SELECT c.currency,
      coalesce(sum(r.amount_minor) FILTER(WHERE r.status='succeeded'),0)::text done,
      coalesce(sum(r.amount_minor) FILTER(WHERE r.status IN ('requested','pending')),0)::text pending
      FROM marathon.refunds r JOIN collected c ON c.organization_id=r.organization_id
        AND c.event_id=r.event_id AND c.id=r.order_id GROUP BY c.currency
  ), paid AS (
    SELECT p.currency,sum(p.amount_minor)::text amount FROM marathon.organizer_payouts p
      WHERE p_event IS NULL AND (p_org IS NULL OR p.organization_id=p_org) GROUP BY p.currency
  ), currencies AS (
    SELECT currency FROM sales UNION SELECT currency FROM refunded UNION SELECT currency FROM paid
  )
  SELECT jsonb_build_object(
    'organizations',(SELECT count(*) FROM marathon.organizations o WHERE p_org IS NULL OR o.id=p_org),
    'events',(SELECT count(*) FROM scope),
    'live_events',(SELECT count(*) FROM scope WHERE status='published'),
    'draft_events',(SELECT count(*) FROM scope WHERE status='draft'),
    'archived_events',(SELECT count(*) FROM scope WHERE status='archived'),
    'staff',(SELECT count(*) FROM marathon.organization_memberships m
      JOIN marathon.app_users u ON u.id=m.user_id AND u.status='active'
      WHERE (p_org IS NULL OR m.organization_id=p_org) AND m.status='active'
        AND (p_event IS NULL OR EXISTS(SELECT 1 FROM marathon.event_staff_assignments a
          WHERE a.organization_id=m.organization_id AND a.event_id=p_event
            AND a.membership_id=m.id AND a.status='active') OR m.role IN ('owner','admin'))),
    'registrations',(SELECT count(*) FROM marathon.registrations r JOIN scope s
      ON s.organization_id=r.organization_id AND s.id=r.event_id WHERE r.status='active'),
    'photos',(SELECT count(*) FROM marathon.photos p JOIN scope s
      ON s.organization_id=p.organization_id AND s.id=p.event_id),
    'published_photos',(SELECT count(*) FROM marathon.photos p JOIN scope s
      ON s.organization_id=p.organization_id AND s.id=p.event_id WHERE p.publication_status='published'),
    'processing_jobs',(SELECT count(*) FROM marathon.photo_processing_jobs j JOIN scope s
      ON s.organization_id=j.organization_id AND s.id=j.event_id WHERE j.status IN ('queued','running')),
    'failed_jobs',(SELECT count(*) FROM marathon.photo_processing_jobs j JOIN scope s
      ON s.organization_id=j.organization_id AND s.id=j.event_id WHERE j.status IN ('failed','dead_letter'))
      +(SELECT count(*) FROM marathon.photo_validation_jobs j JOIN scope s
      ON s.organization_id=j.organization_id AND s.id=j.event_id WHERE j.status='dead_letter'),
    'orders',(SELECT count(*) FROM collected),
    'test_orders',(SELECT count(*) FROM collected WHERE provider='test'),
    'money',coalesce((SELECT jsonb_agg(jsonb_build_object(
      'currency',c.currency,'sales_minor',coalesce(s.amount,'0'),
      'refunded_minor',coalesce(r.done,'0'),'pending_refund_minor',coalesce(r.pending,'0'),
      'paid_out_minor',coalesce(p.amount,'0'),
      'balance_minor',(coalesce(s.amount,'0')::numeric-coalesce(r.done,'0')::numeric
        -coalesce(p.amount,'0')::numeric)::text) ORDER BY c.currency)
      FROM currencies c LEFT JOIN sales s USING(currency)
      LEFT JOIN refunded r USING(currency) LEFT JOIN paid p USING(currency)),'[]'::jsonb)
  ) INTO result;
  RETURN result;
END; $fn$;

CREATE FUNCTION marathon.admin_browse_events(p_actor uuid,p_org uuid DEFAULT NULL,
  p_status text DEFAULT NULL,p_query text DEFAULT '',p_limit integer DEFAULT 51,p_after uuid DEFAULT NULL)
RETURNS TABLE(id uuid,organization_id uuid,organization_name text,organization_status text,
  name text,slug text,status text,starts_at timestamptz,timezone_name text,location_label text,
  gallery_mode text,created_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF p_limit IS NULL OR p_limit<1 OR p_limit>101 OR p_query IS NULL OR length(p_query)>100
    OR (p_status IS NOT NULL AND p_status NOT IN ('draft','published','archived')) THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE='22023';
  END IF;
  RETURN QUERY SELECT e.id,e.organization_id,o.name,o.status,e.name,e.slug,e.status,e.starts_at,
    e.timezone_name,e.location_label,
    CASE WHEN e.gallery_mode='free' THEN 'free' WHEN coalesce(g.prepaid,false) THEN 'prepaid' ELSE 'paid' END,
    e.created_at
    FROM marathon.events e JOIN marathon.organizations o ON o.id=e.organization_id
    LEFT JOIN marathon.event_gallery_settings g ON g.organization_id=e.organization_id AND g.event_id=e.id
    WHERE (p_org IS NULL OR e.organization_id=p_org) AND (p_status IS NULL OR e.status=p_status)
      AND (p_after IS NULL OR e.id>p_after)
      AND (p_query='' OR strpos(lower(e.name),lower(p_query))>0 OR strpos(lower(o.name),lower(p_query))>0
        OR strpos(lower(e.slug),lower(p_query))>0)
    ORDER BY e.id LIMIT p_limit;
END; $fn$;

CREATE FUNCTION marathon.admin_event_detail(p_actor uuid,p_event uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE result jsonb;
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  SELECT jsonb_build_object('id',e.id,'organization_id',e.organization_id,'organization_name',o.name,
    'organization_status',o.status,'name',e.name,'slug',e.slug,'status',e.status,'starts_at',e.starts_at,
    'timezone_name',e.timezone_name,'location_label',e.location_label,'created_at',e.created_at,
    'published_at',e.published_at,'brand_primary_color',e.brand_primary_color,
    'gallery_mode',CASE WHEN e.gallery_mode='free' THEN 'free' WHEN coalesce(g.prepaid,false)
      THEN 'prepaid' ELSE 'paid' END,
    'version',md5(jsonb_build_array(e.name,e.starts_at,e.timezone_name,e.location_label)::text),
    'payments_enabled',coalesce(pay.status='verified',false),
    'face_indexing_enabled',coalesce(ai.face_indexing_enabled,false),
    'face_search_enabled',coalesce(ai.face_search_enabled,false),
    'face_retention_until',ai.face_retention_until,
    'races',coalesce((SELECT jsonb_agg(jsonb_build_object('id',r.id,'name',r.name,
      'code',r.code,'distance_m',r.distance_m,'status',r.status,'sort_order',r.sort_order)
      ORDER BY r.sort_order,r.id) FROM marathon.event_races r
      WHERE r.organization_id=e.organization_id AND r.event_id=e.id),'[]'::jsonb),
    'checkpoints',coalesce((SELECT jsonb_agg(jsonb_build_object('id',c.id,'race_id',c.race_id,
      'name',c.name,'distance_m',c.distance_m,'status',c.status,'sort_order',c.sort_order)
      ORDER BY c.sort_order,c.id) FROM marathon.event_checkpoints c
      WHERE c.organization_id=e.organization_id AND c.event_id=e.id),'[]'::jsonb),
    'products',coalesce((SELECT jsonb_agg(jsonb_build_object('id',p.id,'kind',p.product_kind,
      'price_minor',p.price_minor::text,'currency',p.currency,'active',p.active) ORDER BY p.id)
      FROM marathon.photo_products p WHERE p.organization_id=e.organization_id AND p.event_id=e.id),'[]'::jsonb)
  ) INTO result FROM marathon.events e JOIN marathon.organizations o ON o.id=e.organization_id
    LEFT JOIN marathon.event_gallery_settings g ON g.organization_id=e.organization_id AND g.event_id=e.id
    LEFT JOIN marathon.event_payment_settings pay ON pay.organization_id=e.organization_id AND pay.event_id=e.id
    LEFT JOIN marathon.event_ai_configs ai ON ai.organization_id=e.organization_id AND ai.event_id=e.id
    WHERE e.id=p_event;
  IF result IS NULL THEN RAISE EXCEPTION 'not found' USING ERRCODE='P0002'; END IF;
  RETURN result;
END; $fn$;

CREATE FUNCTION marathon.admin_organization_staff(p_actor uuid,p_org uuid,
  p_limit integer DEFAULT 51,p_after uuid DEFAULT NULL)
RETURNS TABLE(id uuid,display_name text,role text,status text,user_status text,created_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF p_limit IS NULL OR p_limit<1 OR p_limit>101 THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE='22023';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM marathon.organizations o WHERE o.id=p_org) THEN
    RAISE EXCEPTION 'not found' USING ERRCODE='P0002'; END IF;
  RETURN QUERY SELECT m.id,u.display_name,m.role,m.status,u.status,m.created_at
    FROM marathon.organization_memberships m JOIN marathon.app_users u ON u.id=m.user_id
    WHERE m.organization_id=p_org AND (p_after IS NULL OR m.id>p_after)
    ORDER BY m.id LIMIT p_limit;
END; $fn$;

CREATE FUNCTION marathon.admin_activity(p_actor uuid,p_org uuid DEFAULT NULL,p_event uuid DEFAULT NULL,
  p_limit integer DEFAULT 51,p_before timestamptz DEFAULT NULL,p_after uuid DEFAULT NULL)
RETURNS TABLE(id uuid,organization_id uuid,event_id uuid,action text,resource_type text,
  resource_id uuid,occurred_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF p_limit IS NULL OR p_limit<1 OR p_limit>101 OR (p_before IS NULL)<>(p_after IS NULL) THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE='22023';
  END IF;
  RETURN QUERY SELECT a.id,a.organization_id,a.event_id,a.action,a.resource_type,
    CASE WHEN a.resource_type IN ('event','organization','event_race','event_checkpoint',
      'photo_upload_batch','photo_product','organizer_payout','event_fee_contract')
      THEN a.resource_id ELSE NULL::uuid END,a.occurred_at
    FROM (
      SELECT t.id,t.organization_id,t.event_id,t.action,t.resource_type,t.resource_id,t.occurred_at
        FROM marathon.audit_events t
      UNION ALL SELECT t.id,t.organization_id,
        CASE WHEN t.resource_type='event' THEN t.resource_id ELSE NULL::uuid END,
        t.action,t.resource_type,t.resource_id,t.occurred_at FROM marathon.platform_audit_events t
    ) a WHERE (p_org IS NULL OR a.organization_id=p_org) AND (p_event IS NULL OR a.event_id=p_event)
      AND (p_before IS NULL OR (a.occurred_at,a.id)<(p_before,p_after))
      -- Only fixed action/type tokens may leave the database, never free-text metadata.
      AND a.action ~ '^[a-z][a-z0-9_.]{0,79}$' AND a.resource_type ~ '^[a-z][a-z0-9_]{0,39}$'
    ORDER BY a.occurred_at DESC,a.id DESC LIMIT p_limit;
END; $fn$;

CREATE FUNCTION marathon.admin_update_event_details(p_actor uuid,p_event uuid,p_version text,
  p_name text,p_starts_at timestamptz,p_timezone text,p_location text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE e record; fields jsonb := '[]'::jsonb;
BEGIN
  -- Locks serialize revocation/deactivation with the audited write.
  PERFORM marathon.assert_platform_admin(p_actor);
  PERFORM 1 FROM marathon.app_users u JOIN marathon.platform_admins a ON a.user_id=u.id
    WHERE u.id=p_actor AND u.status='active' AND a.status='active' FOR SHARE OF u,a;
  IF NOT FOUND THEN RAISE EXCEPTION 'request denied' USING ERRCODE='42501'; END IF;
  IF p_name IS NULL OR length(trim(p_name))<1 OR length(p_name)>200 OR p_timezone IS NULL
    OR NOT EXISTS(SELECT 1 FROM pg_catalog.pg_timezone_names t WHERE t.name=p_timezone)
    OR length(p_location)>200 OR p_version IS NULL OR p_version !~ '^[a-f0-9]{32}$' THEN
    RAISE EXCEPTION 'invalid request' USING ERRCODE='22023';
  END IF;
  SELECT x.id,x.organization_id,x.name,x.starts_at,x.timezone_name,x.location_label INTO e
    FROM marathon.events x WHERE x.id=p_event FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'not found' USING ERRCODE='P0002'; END IF;
  IF p_version<>md5(jsonb_build_array(e.name,e.starts_at,e.timezone_name,e.location_label)::text) THEN
    RAISE EXCEPTION 'event changed' USING ERRCODE='22023';
  END IF;
  IF e.name IS DISTINCT FROM p_name THEN fields:=fields||'"name"'::jsonb; END IF;
  IF e.starts_at IS DISTINCT FROM p_starts_at THEN fields:=fields||'"starts_at"'::jsonb; END IF;
  IF e.timezone_name IS DISTINCT FROM p_timezone THEN fields:=fields||'"timezone_name"'::jsonb; END IF;
  IF e.location_label IS DISTINCT FROM p_location THEN fields:=fields||'"location_label"'::jsonb; END IF;
  IF fields='[]'::jsonb THEN RETURN; END IF;
  UPDATE marathon.events SET name=p_name,starts_at=p_starts_at,timezone_name=p_timezone,
    location_label=p_location WHERE id=p_event;
  INSERT INTO marathon.platform_audit_events(actor_user_id,organization_id,action,resource_type,
    resource_id,safe_metadata) VALUES(p_actor,e.organization_id,'event.admin_updated','event',p_event,
      jsonb_build_object('fields',fields));
END; $fn$;
-- Row locks need column UPDATE, with policies that allow locking but forbid changed values.
GRANT UPDATE(id) ON marathon.app_users TO marathon_platform_admin_resolver;
GRANT UPDATE(user_id) ON marathon.platform_admins TO marathon_platform_admin_resolver;
CREATE POLICY platform_overview_admin_lock ON marathon.platform_admins FOR UPDATE
  TO marathon_platform_admin_resolver USING(true) WITH CHECK(false);

GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver;
ALTER FUNCTION marathon.admin_overview(uuid,uuid,uuid) OWNER TO marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_overview(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_overview(uuid,uuid,uuid) TO marathon_identity_role;
ALTER FUNCTION marathon.admin_browse_events(uuid,uuid,text,text,integer,uuid) OWNER TO marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_browse_events(uuid,uuid,text,text,integer,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_browse_events(uuid,uuid,text,text,integer,uuid) TO marathon_identity_role;
ALTER FUNCTION marathon.admin_event_detail(uuid,uuid) OWNER TO marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_event_detail(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_event_detail(uuid,uuid) TO marathon_identity_role;
ALTER FUNCTION marathon.admin_organization_staff(uuid,uuid,integer,uuid) OWNER TO marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_organization_staff(uuid,uuid,integer,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_organization_staff(uuid,uuid,integer,uuid) TO marathon_identity_role;
ALTER FUNCTION marathon.admin_activity(uuid,uuid,uuid,integer,timestamptz,uuid) OWNER TO marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_activity(uuid,uuid,uuid,integer,timestamptz,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_activity(uuid,uuid,uuid,integer,timestamptz,uuid) TO marathon_identity_role;
ALTER FUNCTION marathon.admin_update_event_details(uuid,uuid,text,text,timestamptz,text,text) OWNER TO marathon_platform_admin_resolver;
REVOKE ALL ON FUNCTION marathon.admin_update_event_details(uuid,uuid,text,text,timestamptz,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.admin_update_event_details(uuid,uuid,text,text,timestamptz,text,text) TO marathon_identity_role;
REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver;
