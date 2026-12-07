-- P5-002: payment provider adapter and verified webhook.
-- Forward only. Frozen v0.2 and migrations 0001-0021 are unchanged.
--
-- 1. merchant_webhook_endpoints: one live webhook endpoint per merchant account. The URL
--    carries a server-signed locator (S1) for (organization, merchant account, endpoint);
--    only sha256 of its secret is stored, so an endpoint can be revoked and replaced.
-- 2. payment_captures_to_refund: a captured payment that cannot pay its order (a second
--    capture for an already paid order, a capture for an order that is no longer payable,
--    or a capture whose amount or currency differs from the order). Recorded once per
--    provider payment and left for the refund flow (P5-003).
-- 3. payment_reconciliation_findings: mismatches between provider records and stored
--    payments, written by the reconciliation job.
-- 4. Guards on frozen tables (indexes and an extra trigger, no column changes):
--    - at most one open (initiated or pending) payment attempt per order;
--    - a payment attempt needs a started checkout (P5-001 order_checkouts).
--    One purchase entitlement per order item is already enforced by the frozen v0.2 index
--    one_purchase_entitlement_per_item, which the webhook uses as its ON CONFLICT arbiter
--    (NFR-REL-02).

CREATE TABLE marathon.merchant_webhook_endpoints (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  merchant_account_id uuid NOT NULL,
  provider text NOT NULL,
  secret_hash bytea NOT NULL CHECK (octet_length(secret_hash) = 32),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  revoked_at timestamptz,
  UNIQUE (organization_id, id),
  FOREIGN KEY (organization_id, merchant_account_id, provider)
    REFERENCES marathon.merchant_accounts(organization_id, id, provider)
);
CREATE UNIQUE INDEX one_live_webhook_endpoint_per_merchant
  ON marathon.merchant_webhook_endpoints (merchant_account_id)
  WHERE revoked_at IS NULL;

-- Identity and secret are fixed; revocation is one-way.
CREATE FUNCTION marathon.guard_merchant_webhook_endpoint()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  IF ROW(NEW.id, NEW.organization_id, NEW.merchant_account_id, NEW.provider, NEW.secret_hash,
         NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.id, OLD.organization_id, OLD.merchant_account_id, OLD.provider, OLD.secret_hash,
         OLD.created_at)
     OR OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL THEN
    RAISE EXCEPTION 'webhook endpoint can only be revoked once' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
CREATE TRIGGER merchant_webhook_endpoint_guard
BEFORE UPDATE ON marathon.merchant_webhook_endpoints
FOR EACH ROW EXECUTE FUNCTION marathon.guard_merchant_webhook_endpoint();

CREATE TABLE marathon.payment_captures_to_refund (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  order_id uuid NOT NULL,
  payment_attempt_id uuid NOT NULL,
  merchant_account_id uuid NOT NULL,
  provider text NOT NULL,
  provider_payment_reference text NOT NULL CHECK (length(provider_payment_reference) BETWEEN 1 AND 255),
  amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
  currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  reason text NOT NULL
    CHECK (reason IN ('duplicate_capture', 'order_not_payable', 'amount_mismatch')),
  detected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (merchant_account_id, provider, provider_payment_reference),
  FOREIGN KEY (organization_id, event_id, order_id, payment_attempt_id)
    REFERENCES marathon.payment_attempts(organization_id, event_id, order_id, id),
  FOREIGN KEY (organization_id, event_id, payment_attempt_id, provider, merchant_account_id)
    REFERENCES marathon.payment_attempts(organization_id, event_id, id, provider, merchant_account_id)
);

CREATE TABLE marathon.payment_reconciliation_findings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  run_id uuid NOT NULL,
  merchant_account_id uuid NOT NULL,
  provider text NOT NULL,
  provider_payment_reference text NOT NULL CHECK (length(provider_payment_reference) BETWEEN 1 AND 255),
  payment_attempt_id uuid,
  kind text NOT NULL CHECK (kind IN (
    'missing_locally', 'missing_at_provider', 'amount_mismatch', 'currency_mismatch',
    'status_mismatch', 'duplicate_capture')),
  detected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (run_id, merchant_account_id, provider, provider_payment_reference, kind),
  FOREIGN KEY (payment_attempt_id) REFERENCES marathon.payment_attempts(id),
  FOREIGN KEY (organization_id, merchant_account_id, provider)
    REFERENCES marathon.merchant_accounts(organization_id, id, provider)
);

CREATE UNIQUE INDEX one_open_payment_attempt_per_order
  ON marathon.payment_attempts (order_id)
  WHERE status IN ('initiated', 'pending');

CREATE FUNCTION marathon.require_checkout_for_payment()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM marathon.order_checkouts c
    WHERE c.organization_id = NEW.organization_id AND c.event_id = NEW.event_id
      AND c.order_id = NEW.order_id
  ) THEN
    RAISE EXCEPTION 'payment requires a started checkout' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
CREATE TRIGGER payment_attempt_requires_checkout
BEFORE INSERT ON marathon.payment_attempts
FOR EACH ROW EXECUTE FUNCTION marathon.require_checkout_for_payment();

DO $tenant$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['merchant_webhook_endpoints', 'payment_captures_to_refund',
      'payment_reconciliation_findings'] LOOP
    EXECUTE format('ALTER TABLE marathon.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE marathon.%I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON marathon.%I USING '
      || '(organization_id = NULLIF(current_setting(''marathon.organization_id'', true), '''')::uuid) '
      || 'WITH CHECK (organization_id = NULLIF(current_setting(''marathon.organization_id'', true), '''')::uuid)',
      t
    );
    EXECUTE format('REVOKE ALL ON marathon.%I FROM PUBLIC', t);
    EXECUTE format('GRANT SELECT, INSERT ON marathon.%I TO marathon_app_role', t);
  END LOOP;
END;
$tenant$;
GRANT UPDATE (revoked_at) ON marathon.merchant_webhook_endpoints TO marathon_app_role;
