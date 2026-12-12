-- 0033 coupons: the four tables have forced tenant RLS and narrow app grants, the guards are
-- attached, and the replaced order functions carry the coupon rule. Behaviour is tested in
-- apps/api/tests/test_coupons_p5_013.py.
BEGIN;
DO $test$
DECLARE t text;
BEGIN
  -- Probe the feature, not the version: migrations merge out of number order.
  IF to_regclass('marathon.coupon_redemptions') IS NULL THEN
    RAISE EXCEPTION 'coupons require migration 0033';
  END IF;
  FOREACH t IN ARRAY ARRAY['coupons', 'coupon_codes', 'coupon_redemptions',
      'coupon_code_failures'] LOOP
    IF NOT (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
            WHERE oid = format('marathon.%I', t)::regclass)
      OR NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'marathon'
                     AND tablename = t AND policyname = 'tenant_isolation') THEN
      RAISE EXCEPTION '% must have forced tenant RLS', t;
    END IF;
    IF has_table_privilege('public', format('marathon.%I', t), 'SELECT,INSERT,UPDATE,DELETE')
      OR has_table_privilege('marathon_app_role', format('marathon.%I', t), 'DELETE,TRUNCATE')
      OR NOT has_table_privilege('marathon_app_role', format('marathon.%I', t), 'SELECT,INSERT') THEN
      RAISE EXCEPTION '% has the wrong grants', t;
    END IF;
  END LOOP;
  -- Only the on/off switch and a redemption's release are updatable; codes never are.
  IF NOT has_column_privilege('marathon_app_role', 'marathon.coupons', 'active', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.coupons', 'percent_off', 'UPDATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.coupon_codes', 'UPDATE')
    OR has_any_column_privilege('marathon_app_role', 'marathon.coupon_code_failures', 'UPDATE')
    OR NOT has_column_privilege('marathon_app_role', 'marathon.coupon_redemptions',
      'released_at', 'UPDATE')
    OR has_column_privilege('marathon_app_role', 'marathon.coupon_redemptions',
      'discount_minor', 'UPDATE') THEN
    RAISE EXCEPTION 'coupon tables have the wrong column grants';
  END IF;
  IF (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN (
      'coupon_code_guard', 'coupon_update_guard', 'coupon_redemption_guard',
      'release_coupon_on_unpaid_end', 'full_refund_for_coupon_order')) <> 5 THEN
    RAISE EXCEPTION 'coupon guards are missing';
  END IF;
  IF position('coupon_redemptions' IN (SELECT prosrc FROM pg_proc
       WHERE oid = 'marathon.validate_order_transition()'::regprocedure)) = 0
    OR position('coupon_redemptions' IN (SELECT prosrc FROM pg_proc
       WHERE oid = 'marathon.validate_payment_attempt()'::regprocedure)) = 0
    OR position('coupon_redemptions' IN (SELECT prosrc FROM pg_proc
       WHERE oid = 'marathon.validate_order_snapshot()'::regprocedure)) = 0
    OR position('coupon_redemptions' IN (SELECT prosrc FROM pg_proc
       WHERE oid = 'marathon.validate_order_checkout()'::regprocedure)) = 0 THEN
    RAISE EXCEPTION 'order guards do not carry the coupon rule';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_proc WHERE prosecdef AND proname IN (
      'coupon_redemption_holds', 'validate_coupon_redemption', 'validate_coupon_code',
      'guard_coupon_update', 'release_coupon_on_unpaid_end', 'full_refund_for_coupon_order'))
    OR has_function_privilege('public',
      'marathon.coupon_redemption_holds(uuid,uuid,uuid)', 'EXECUTE') THEN
    RAISE EXCEPTION 'coupon functions must be invoker functions without PUBLIC execute';
  END IF;
END; $test$;
ROLLBACK;
