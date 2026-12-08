-- P5-005: platform collection and organizer payouts.
-- Forward only. Frozen v0.2 and every earlier migration are unchanged.
--
-- Owner decision (nabilazahraa, 8 December 2026, active conversation): runners' payments
-- land in the platform's account (the payment gateway, Easypaisa, is added after the demo
-- is approved; until then only the test-mode adapter runs). Every sale belongs to the
-- organizer; platform photo fees stay a separate invoice (P5-004). Platform admins pay
-- organizers out by bank transfer and record each payout here; organizers see their
-- balance (sales minus succeeded refunds minus payouts).
--
-- Schema v0.2 orders still need an organization-owned merchant_accounts row: each
-- organization gets one platform collection account (provider_merchant_reference
-- 'platform:<organization id>'), created by the API when an organizer turns on selling.
--
-- 1. organizer_payouts: append-only payout records, readable by the organization
--    (tenant RLS), written only through the platform-admin definer function.
-- 2. organizer_balance(): one balance definition shared by organizer and admin reads;
--    only orders paid into the platform collection account count.
-- 3. admin_record_organizer_payout / admin_get_organizer_balance /
--    admin_list_organizer_payouts: platform-admin functions owned by the existing
--    marathon_platform_admin_resolver authority and executed by the identity role.

CREATE TABLE marathon.organizer_payouts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES marathon.organizations(id),
  currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  amount_minor bigint NOT NULL CHECK (amount_minor > 0),
  paid_on date NOT NULL,
  -- The bank transfer reference, as written on the transfer. Never account numbers.
  transfer_reference text NOT NULL CHECK (length(transfer_reference) BETWEEN 1 AND 120),
  recorded_by_user_id uuid NOT NULL REFERENCES marathon.app_users(id),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (organization_id, id)
);
CREATE INDEX organizer_payouts_by_org ON marathon.organizer_payouts (organization_id, paid_on DESC);

ALTER TABLE marathon.organizer_payouts ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.organizer_payouts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.organizer_payouts
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
REVOKE ALL ON marathon.organizer_payouts FROM PUBLIC;
GRANT SELECT ON marathon.organizer_payouts TO marathon_app_role;

-- Only money collected in the platform's account counts: orders paid into the
-- organization's platform collection account ('platform:<organization id>'). Sales are
-- paid, partially refunded or refunded orders at their total; refunds are succeeded
-- refunds of those orders; payouts are recorded transfers. pending_refund_minor is money
-- promised back to runners (requested or pending refunds) that a payout must not spend.
-- Runs as the caller, so tenant RLS applies: the caller must have set
-- marathon.organization_id to p_org.
CREATE FUNCTION marathon.organizer_balance(p_org uuid)
RETURNS TABLE(currency char(3), sales_minor bigint, refunded_minor bigint,
  paid_out_minor bigint, balance_minor bigint, pending_refund_minor bigint)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $fn$
  WITH collected AS (
    SELECT o.organization_id, o.event_id, o.id, o.currency, o.total_minor, o.status
    FROM marathon.orders o
    JOIN marathon.merchant_accounts m ON m.organization_id = o.organization_id
      AND m.id = o.merchant_account_id
    WHERE o.organization_id = p_org AND m.provider_merchant_reference = 'platform:' || p_org
  ), sales AS (
    SELECT c.currency, sum(c.total_minor)::bigint AS amount FROM collected c
    WHERE c.status IN ('paid', 'partially_refunded', 'refunded')
    GROUP BY c.currency
  ), refunded AS (
    SELECT c.currency,
      sum(r.amount_minor) FILTER (WHERE r.status = 'succeeded')::bigint AS done,
      sum(r.amount_minor) FILTER (WHERE r.status IN ('requested', 'pending'))::bigint AS open
    FROM marathon.refunds r
    JOIN collected c ON c.organization_id = r.organization_id AND c.event_id = r.event_id
      AND c.id = r.order_id
    WHERE r.organization_id = p_org
    GROUP BY c.currency
  ), paid AS (
    SELECT p.currency, sum(p.amount_minor)::bigint AS amount FROM marathon.organizer_payouts p
    WHERE p.organization_id = p_org GROUP BY p.currency
  ), currencies AS (
    SELECT currency FROM sales UNION SELECT currency FROM refunded UNION SELECT currency FROM paid
  )
  SELECT c.currency, coalesce(s.amount, 0), coalesce(r.done, 0), coalesce(p.amount, 0),
         coalesce(s.amount, 0) - coalesce(r.done, 0) - coalesce(p.amount, 0),
         coalesce(r.open, 0)
  FROM currencies c
  LEFT JOIN sales s ON s.currency = c.currency
  LEFT JOIN refunded r ON r.currency = c.currency
  LEFT JOIN paid p ON p.currency = c.currency
  ORDER BY c.currency
$fn$;
REVOKE ALL ON FUNCTION marathon.organizer_balance(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.organizer_balance(uuid)
  TO marathon_app_role, marathon_platform_admin_resolver;

-- The resolver reads balances and writes payouts only inside its definer functions, under
-- the tenant policies (each function sets the organization context it reads).
GRANT SELECT (organization_id, event_id, id, merchant_account_id, currency, total_minor, status)
  ON marathon.orders TO marathon_platform_admin_resolver;
GRANT SELECT (organization_id, id, provider_merchant_reference)
  ON marathon.merchant_accounts TO marathon_platform_admin_resolver;
GRANT SELECT (organization_id, event_id, order_id, amount_minor, status)
  ON marathon.refunds TO marathon_platform_admin_resolver;
GRANT SELECT, INSERT ON marathon.organizer_payouts TO marathon_platform_admin_resolver;

CREATE FUNCTION marathon.admin_get_organizer_balance(p_actor uuid, p_org uuid)
RETURNS TABLE(currency char(3), sales_minor bigint, refunded_minor bigint,
  paid_out_minor bigint, balance_minor bigint, pending_refund_minor bigint)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE prior_context text := current_setting('marathon.organization_id', true);
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF NOT EXISTS (SELECT 1 FROM marathon.organizations o WHERE o.id = p_org) THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = 'P0002';
  END IF;
  PERFORM set_config('marathon.organization_id', p_org::text, true);
  RETURN QUERY SELECT * FROM marathon.organizer_balance(p_org);
  PERFORM set_config('marathon.organization_id', COALESCE(prior_context, ''), true);
END; $fn$;

CREATE FUNCTION marathon.admin_list_organizer_payouts(p_actor uuid, p_org uuid)
RETURNS TABLE(id uuid, currency char(3), amount_minor bigint, paid_on date,
  transfer_reference text, created_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE prior_context text := current_setting('marathon.organization_id', true);
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF NOT EXISTS (SELECT 1 FROM marathon.organizations o WHERE o.id = p_org) THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = 'P0002';
  END IF;
  PERFORM set_config('marathon.organization_id', p_org::text, true);
  RETURN QUERY SELECT p.id, p.currency, p.amount_minor, p.paid_on, p.transfer_reference,
      p.created_at
    FROM marathon.organizer_payouts p WHERE p.organization_id = p_org
    ORDER BY p.paid_on DESC, p.created_at DESC LIMIT 200;
  PERFORM set_config('marathon.organization_id', COALESCE(prior_context, ''), true);
END; $fn$;

-- A payout never exceeds what is available in that currency: the balance minus refunds
-- already promised back to runners (requested or pending). Serialized per organization so
-- two admins cannot both pay out the same balance.
CREATE FUNCTION marathon.admin_record_organizer_payout(p_actor uuid, p_org uuid,
  p_currency text, p_amount bigint, p_paid_on date, p_reference text)
RETURNS TABLE(id uuid, currency char(3), amount_minor bigint, paid_on date,
  transfer_reference text, created_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, marathon, pg_temp AS $fn$
DECLARE prior_context text := current_setting('marathon.organization_id', true);
  available bigint; new_id uuid := gen_random_uuid();
BEGIN
  PERFORM marathon.assert_platform_admin(p_actor);
  IF NOT EXISTS (SELECT 1 FROM marathon.organizations o WHERE o.id = p_org) THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = 'P0002';
  END IF;
  IF p_currency IS NULL OR p_currency !~ '^[A-Z]{3}$' OR p_amount IS NULL OR p_amount <= 0
     OR p_paid_on IS NULL OR p_paid_on > current_date + 1
     OR p_reference IS NULL OR length(btrim(p_reference)) NOT BETWEEN 1 AND 120 THEN
    RAISE EXCEPTION 'request denied' USING ERRCODE = '23514';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('p5-payout:' || p_org::text, 0));
  PERFORM set_config('marathon.organization_id', p_org::text, true);
  SELECT b.balance_minor - b.pending_refund_minor INTO available
    FROM marathon.organizer_balance(p_org) b WHERE b.currency = p_currency;
  IF coalesce(available, 0) < p_amount THEN
    -- 409 for the API: the balance changed or the amount is too large.
    RAISE EXCEPTION 'payout exceeds balance' USING ERRCODE = '22023';
  END IF;
  INSERT INTO marathon.organizer_payouts (id, organization_id, currency, amount_minor, paid_on,
      transfer_reference, recorded_by_user_id)
    VALUES (new_id, p_org, p_currency, p_amount, p_paid_on, btrim(p_reference), p_actor);
  INSERT INTO marathon.platform_audit_events (actor_user_id, organization_id, action,
      resource_type, resource_id, safe_metadata)
    VALUES (p_actor, p_org, 'organizer.payout_recorded', 'organizer_payout', new_id,
      jsonb_build_object('currency', p_currency, 'amount_minor', p_amount,
        'paid_on', p_paid_on));
  RETURN QUERY SELECT p.id, p.currency, p.amount_minor, p.paid_on, p.transfer_reference,
      p.created_at FROM marathon.organizer_payouts p WHERE p.id = new_id;
  PERFORM set_config('marathon.organization_id', COALESCE(prior_context, ''), true);
END; $fn$;

DO $ownership$ DECLARE f text; BEGIN
  GRANT CREATE ON SCHEMA marathon TO marathon_platform_admin_resolver;
  FOREACH f IN ARRAY ARRAY['admin_get_organizer_balance(uuid,uuid)',
      'admin_list_organizer_payouts(uuid,uuid)',
      'admin_record_organizer_payout(uuid,uuid,text,bigint,date,text)'] LOOP
    EXECUTE 'ALTER FUNCTION marathon.' || f || ' OWNER TO marathon_platform_admin_resolver';
    EXECUTE 'REVOKE ALL ON FUNCTION marathon.' || f || ' FROM PUBLIC';
    EXECUTE 'GRANT EXECUTE ON FUNCTION marathon.' || f || ' TO marathon_identity_role';
  END LOOP;
  REVOKE CREATE ON SCHEMA marathon FROM marathon_platform_admin_resolver;
END; $ownership$;
