-- 0022 payment webhooks: grant, RLS and guard assertions (read-only).
BEGIN;
DO $test$
DECLARE t text;
  r text;
BEGIN
  IF (SELECT version_num FROM public.alembic_version) < '0022' THEN
    RAISE EXCEPTION 'payment webhooks require migration 0022';
  END IF;
  FOREACH t IN ARRAY ARRAY['marathon.merchant_webhook_endpoints',
      'marathon.payment_captures_to_refund', 'marathon.payment_reconciliation_findings'] LOOP
    IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid = t::regclass)
    THEN RAISE EXCEPTION '% must force RLS', t; END IF;
    IF NOT has_table_privilege('marathon_app_role', t, 'SELECT,INSERT')
      OR has_table_privilege('marathon_app_role', t, 'DELETE,TRUNCATE')
    THEN RAISE EXCEPTION 'API authority on % wrong', t; END IF;
    FOREACH r IN ARRAY ARRAY['marathon_worker_role','marathon_public_role',
        'marathon_identity_role','marathon_platform_auditor'] LOOP
      IF has_any_column_privilege(r, t, 'SELECT,INSERT,UPDATE')
        OR has_table_privilege(r, t, 'DELETE,TRUNCATE')
      THEN RAISE EXCEPTION '% granted on %', r, t; END IF;
    END LOOP;
  END LOOP;
  -- Only revocation may change an endpoint; findings and refund flags are insert-only.
  IF has_column_privilege('marathon_app_role', 'marathon.merchant_webhook_endpoints', 'secret_hash', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.merchant_webhook_endpoints', 'merchant_account_id', 'UPDATE')
    OR NOT has_column_privilege('marathon_app_role', 'marathon.merchant_webhook_endpoints', 'revoked_at', 'UPDATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.payment_captures_to_refund', 'UPDATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.payment_reconciliation_findings', 'UPDATE')
    -- Webhook events stay insert-only for the API (frozen v0.2 grant).
    OR has_any_column_privilege('marathon_app_role', 'marathon.payment_webhook_events', 'UPDATE')
  THEN RAISE EXCEPTION 'payment webhook update authority wrong'; END IF;
  FOREACH t IN ARRAY ARRAY['one_live_webhook_endpoint_per_merchant',
      'one_open_payment_attempt_per_order', 'one_live_purchase_entitlement_per_item'] LOOP
    IF NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname = 'marathon' AND indexname = t)
    THEN RAISE EXCEPTION 'index % missing', t; END IF;
  END LOOP;
  FOREACH t IN ARRAY ARRAY['merchant_webhook_endpoint_guard',
      'payment_attempt_requires_checkout'] LOOP
    IF NOT EXISTS (SELECT FROM pg_trigger WHERE tgname = t AND NOT tgisinternal)
    THEN RAISE EXCEPTION 'trigger % missing', t; END IF;
  END LOOP;
END;
$test$;

-- Missing tenant context denies reads and writes.
SET LOCAL ROLE marathon_app_role;
SELECT set_config('marathon.organization_id', '', true);
DO $test$
BEGIN
  IF EXISTS (SELECT FROM marathon.merchant_webhook_endpoints)
    OR EXISTS (SELECT FROM marathon.payment_captures_to_refund)
    OR EXISTS (SELECT FROM marathon.payment_reconciliation_findings)
  THEN RAISE EXCEPTION 'payment rows visible without tenant context'; END IF;
  BEGIN
    INSERT INTO marathon.merchant_webhook_endpoints(organization_id, merchant_account_id,
      provider, secret_hash)
      VALUES (gen_random_uuid(), gen_random_uuid(), 'test', decode(repeat('00', 32), 'hex'));
    RAISE EXCEPTION 'endpoint insert accepted without tenant context';
  EXCEPTION WHEN insufficient_privilege OR invalid_parameter_value THEN NULL;
  END;
END;
$test$;
RESET ROLE;
ROLLBACK;
