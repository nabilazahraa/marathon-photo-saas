-- 0033: P5-013 organizer coupons.
-- Forward only. Frozen v0.2 and every earlier migration are unchanged except four replaced
-- function bodies (below), each identical to its previous body apart from the coupon rule
-- and, for the two v0.2 bodies, a pinned search_path (every reference is schema-qualified).
--
-- Owner decisions (nabilazahraa, 12 December 2026, active conversation): an organizer gives
-- runners percentage coupons (10% to 100% in steps of 10). A coupon is a shared code or a
-- batch of single-use codes, applies to single photos, the all-photos package or both, and
-- may have an expiry and a use cap. Each runner uses a coupon once. A 100% coupon unlocks
-- the photos at once, as a paid order of zero with no payment.
--
-- 1. coupons, coupon_codes: the organizer's coupons and their codes (stored upper case,
--    letters and digits only; unique per event). A shared coupon has one code.
-- 2. coupon_redemptions: one per order, written in the order's creation transaction before
--    its snapshot. It records the percent, which lines it covers (applies_to) and the
--    discount. The order keeps its lines at the list price; orders.total_minor is the line
--    total minus the discount, and that is what the runner pays and the organizer earns.
--    A redemption holds a use until its order fails or is cancelled (released_at). An order
--    that never started checkout stops holding its use after 30 minutes and can no longer
--    start checkout. A refund does not release a use.
-- 3. coupon_code_failures: wrong-code attempts, so the API can limit guessing per runner.
--    The tried code is never stored.
-- 4. Replaced bodies:
--    - validate_order_snapshot (0021): the total may be the line total minus the order's
--      coupon discount, and the discount must match the lines the coupon covers;
--    - validate_order_checkout (0021): a coupon order older than 30 minutes cannot start
--      checkout;
--    - validate_payment_attempt (v0.2): the payable amount is the line total minus the
--      coupon discount;
--    - validate_order_transition (v0.2): an order may become paid without a payment only
--      when its total is zero, a coupon covers it and no payment was ever opened.
--    Purchase entitlements still need a paid order (frozen guard), so a 100% coupon order
--    is the only new way to a paid order, and a partial coupon still needs the verified
--    provider payment of the reduced amount.
-- 5. A coupon order is refunded in full only (its lines are priced before the discount).

CREATE TABLE marathon.coupons (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
  percent_off integer NOT NULL CHECK (percent_off BETWEEN 10 AND 100 AND percent_off % 10 = 0),
  applies_to text NOT NULL CHECK (applies_to IN ('single_photo', 'all_event_photos', 'any')),
  single_use boolean NOT NULL,
  max_uses integer CHECK (max_uses BETWEEN 1 AND 100000),
  expires_at timestamptz,
  active boolean NOT NULL DEFAULT true,
  created_by_membership_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id) REFERENCES marathon.events(organization_id, id),
  FOREIGN KEY (organization_id, created_by_membership_id)
    REFERENCES marathon.organization_memberships(organization_id, id),
  -- Single-use codes are capped by their number.
  CHECK (NOT single_use OR max_uses IS NULL)
);
CREATE INDEX coupons_by_event ON marathon.coupons (organization_id, event_id, created_at DESC);

CREATE TABLE marathon.coupon_codes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  coupon_id uuid NOT NULL,
  code text NOT NULL CHECK (code ~ '^[A-Z0-9]{4,32}$'),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (organization_id, event_id, code),
  UNIQUE (organization_id, event_id, coupon_id, id),
  FOREIGN KEY (organization_id, event_id, coupon_id)
    REFERENCES marathon.coupons(organization_id, event_id, id)
);
CREATE INDEX coupon_codes_by_coupon ON marathon.coupon_codes (coupon_id);

CREATE TABLE marathon.coupon_redemptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  coupon_id uuid NOT NULL,
  coupon_code_id uuid NOT NULL,
  registration_id uuid NOT NULL,
  order_id uuid NOT NULL,
  percent_off integer NOT NULL CHECK (percent_off BETWEEN 10 AND 100 AND percent_off % 10 = 0),
  applies_to text NOT NULL CHECK (applies_to IN ('single_photo', 'all_event_photos', 'any')),
  eligible_minor bigint NOT NULL CHECK (eligible_minor > 0),
  discount_minor bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  released_at timestamptz,
  UNIQUE (order_id),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, coupon_id, coupon_code_id)
    REFERENCES marathon.coupon_codes(organization_id, event_id, coupon_id, id),
  FOREIGN KEY (organization_id, event_id, registration_id, order_id)
    REFERENCES marathon.orders(organization_id, event_id, registration_id, id),
  -- The runner pays the rest, so the discount rounds down.
  CHECK (discount_minor = eligible_minor * percent_off / 100)
);
CREATE INDEX coupon_redemptions_live_by_coupon
  ON marathon.coupon_redemptions (coupon_id, registration_id) WHERE released_at IS NULL;
CREATE INDEX coupon_redemptions_live_by_code
  ON marathon.coupon_redemptions (coupon_code_id) WHERE released_at IS NULL;

CREATE TABLE marathon.coupon_code_failures (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  registration_id uuid NOT NULL,
  failed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (organization_id, event_id, registration_id)
    REFERENCES marathon.registrations(organization_id, event_id, id)
);
CREATE INDEX coupon_code_failures_recent
  ON marathon.coupon_code_failures (registration_id, failed_at DESC);

-- Whether a live redemption still holds its use: its order is not a pending order that
-- never started checkout and is older than 30 minutes. Security invoker, under the
-- caller's tenant context.
CREATE FUNCTION marathon.coupon_redemption_holds(
  p_organization_id uuid, p_event_id uuid, p_order_id uuid
) RETURNS boolean
LANGUAGE sql VOLATILE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $fn$
  SELECT EXISTS (
    SELECT 1 FROM marathon.orders o
    WHERE o.organization_id = p_organization_id AND o.event_id = p_event_id
      AND o.id = p_order_id
      AND (o.status <> 'pending'
           OR o.created_at >= clock_timestamp() - interval '30 minutes'
           OR EXISTS (SELECT 1 FROM marathon.order_checkouts c
                      WHERE c.organization_id = o.organization_id
                        AND c.event_id = o.event_id AND c.order_id = o.id))
  )
$fn$;
REVOKE ALL ON FUNCTION marathon.coupon_redemption_holds(uuid, uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.coupon_redemption_holds(uuid, uuid, uuid)
  TO marathon_app_role;

-- A shared coupon has one code; a single-use batch has at most 1000. Codes are insert-only.
CREATE FUNCTION marathon.validate_coupon_code()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE c RECORD;
  existing bigint;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'coupon codes are insert-only' USING ERRCODE = '22023';
  END IF;
  SELECT * INTO c FROM marathon.coupons
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.coupon_id
   FOR UPDATE;
  SELECT count(*) INTO existing FROM marathon.coupon_codes
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND coupon_id = NEW.coupon_id;
  IF (NOT c.single_use AND existing >= 1) OR existing >= 1000 THEN
    RAISE EXCEPTION 'coupon has all its codes' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.validate_coupon_code() FROM PUBLIC;
CREATE TRIGGER coupon_code_guard
BEFORE INSERT OR UPDATE OR DELETE ON marathon.coupon_codes
FOR EACH ROW EXECUTE FUNCTION marathon.validate_coupon_code();

-- Only the on/off switch changes after creation (column grants), and only forward in time.
CREATE FUNCTION marathon.guard_coupon_update()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'coupons are turned off, not deleted' USING ERRCODE = '22023';
  END IF;
  IF ROW(NEW.id, NEW.organization_id, NEW.event_id, NEW.name, NEW.percent_off, NEW.applies_to,
         NEW.single_use, NEW.max_uses, NEW.expires_at, NEW.created_by_membership_id,
         NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.id, OLD.organization_id, OLD.event_id, OLD.name, OLD.percent_off, OLD.applies_to,
         OLD.single_use, OLD.max_uses, OLD.expires_at, OLD.created_by_membership_id,
         OLD.created_at) THEN
    RAISE EXCEPTION 'only a coupon''s on/off switch can change' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.guard_coupon_update() FROM PUBLIC;
CREATE TRIGGER coupon_update_guard
BEFORE UPDATE OR DELETE ON marathon.coupons
FOR EACH ROW EXECUTE FUNCTION marathon.guard_coupon_update();

-- A redemption is written for a pending order before its snapshot, under the coupon's row
-- lock so caps, single-use codes and once-per-runner hold under concurrency. Afterwards
-- only released_at changes, once, after the order failed or was cancelled.
CREATE FUNCTION marathon.validate_coupon_redemption()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE c RECORD;
  ord RECORD;
  held bigint;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'coupon redemptions are released, not deleted' USING ERRCODE = '22023';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF ROW(NEW.id, NEW.organization_id, NEW.event_id, NEW.coupon_id, NEW.coupon_code_id,
           NEW.registration_id, NEW.order_id, NEW.percent_off, NEW.applies_to,
           NEW.eligible_minor, NEW.discount_minor, NEW.created_at)
       IS DISTINCT FROM
       ROW(OLD.id, OLD.organization_id, OLD.event_id, OLD.coupon_id, OLD.coupon_code_id,
           OLD.registration_id, OLD.order_id, OLD.percent_off, OLD.applies_to,
           OLD.eligible_minor, OLD.discount_minor, OLD.created_at)
       OR OLD.released_at IS NOT NULL OR NEW.released_at IS NULL
       OR NOT EXISTS (
         SELECT 1 FROM marathon.orders o
          WHERE o.organization_id = NEW.organization_id AND o.event_id = NEW.event_id
            AND o.id = NEW.order_id AND o.status IN ('failed', 'cancelled')) THEN
      RAISE EXCEPTION 'a coupon use is released once, after its order ended unpaid'
        USING ERRCODE = '22023';
    END IF;
    RETURN NEW;
  END IF;

  SELECT * INTO c FROM marathon.coupons
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.coupon_id
   FOR UPDATE;
  IF NOT FOUND OR NOT c.active OR (c.expires_at IS NOT NULL AND c.expires_at <= clock_timestamp())
     OR NEW.percent_off <> c.percent_off OR NEW.applies_to <> c.applies_to
     OR NEW.released_at IS NOT NULL THEN
    RAISE EXCEPTION 'coupon is not usable' USING ERRCODE = '22023';
  END IF;
  SELECT * INTO ord FROM marathon.orders
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.order_id
   FOR UPDATE;
  IF NOT FOUND OR ord.status <> 'pending' OR ord.registration_id <> NEW.registration_id
     OR EXISTS (SELECT 1 FROM marathon.order_snapshots s
                 WHERE s.organization_id = ord.organization_id AND s.event_id = ord.event_id
                   AND s.order_id = ord.id)
     OR EXISTS (SELECT 1 FROM marathon.payment_attempts p
                 WHERE p.organization_id = ord.organization_id AND p.event_id = ord.event_id
                   AND p.order_id = ord.id) THEN
    RAISE EXCEPTION 'a coupon applies to a new order only' USING ERRCODE = '22023';
  END IF;
  IF EXISTS (
    SELECT 1 FROM marathon.coupon_redemptions r
    WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
      AND r.coupon_id = NEW.coupon_id AND r.registration_id = NEW.registration_id
      AND r.released_at IS NULL
      AND marathon.coupon_redemption_holds(r.organization_id, r.event_id, r.order_id)
  ) THEN
    RAISE EXCEPTION 'runner already used this coupon' USING ERRCODE = '23505';
  END IF;
  IF c.single_use AND EXISTS (
    SELECT 1 FROM marathon.coupon_redemptions r
    WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
      AND r.coupon_code_id = NEW.coupon_code_id AND r.released_at IS NULL
      AND marathon.coupon_redemption_holds(r.organization_id, r.event_id, r.order_id)
  ) THEN
    RAISE EXCEPTION 'single-use code already used' USING ERRCODE = '23505';
  END IF;
  IF c.max_uses IS NOT NULL THEN
    SELECT count(*) INTO held FROM marathon.coupon_redemptions r
     WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
       AND r.coupon_id = NEW.coupon_id AND r.released_at IS NULL
       AND marathon.coupon_redemption_holds(r.organization_id, r.event_id, r.order_id);
    IF held >= c.max_uses THEN
      RAISE EXCEPTION 'coupon has no uses left' USING ERRCODE = '23505';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.validate_coupon_redemption() FROM PUBLIC;
CREATE TRIGGER coupon_redemption_guard
BEFORE INSERT OR UPDATE OR DELETE ON marathon.coupon_redemptions
FOR EACH ROW EXECUTE FUNCTION marathon.validate_coupon_redemption();

-- An order that ends unpaid gives its coupon use back.
CREATE FUNCTION marathon.release_coupon_on_unpaid_end()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  UPDATE marathon.coupon_redemptions SET released_at = clock_timestamp()
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND order_id = NEW.id AND released_at IS NULL;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.release_coupon_on_unpaid_end() FROM PUBLIC;
CREATE TRIGGER release_coupon_on_unpaid_end
AFTER UPDATE OF status ON marathon.orders
FOR EACH ROW WHEN (NEW.status IN ('failed', 'cancelled') AND OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION marathon.release_coupon_on_unpaid_end();

-- A coupon order is refunded in full only: its lines carry list prices, not what was paid.
CREATE FUNCTION marathon.full_refund_for_coupon_order()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  IF EXISTS (
    SELECT 1 FROM marathon.coupon_redemptions r
    JOIN marathon.orders o ON o.organization_id = r.organization_id
     AND o.event_id = r.event_id AND o.id = r.order_id
    WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
      AND r.order_id = NEW.order_id AND NEW.amount_minor <> o.total_minor
  ) THEN
    RAISE EXCEPTION 'a coupon order is refunded in full only' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.full_refund_for_coupon_order() FROM PUBLIC;
CREATE TRIGGER full_refund_for_coupon_order
BEFORE INSERT ON marathon.refunds
FOR EACH ROW EXECUTE FUNCTION marathon.full_refund_for_coupon_order();

-- Replaces the 0021 body. Unchanged except the coupon discount (P5-013).
CREATE OR REPLACE FUNCTION marathon.validate_order_snapshot()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE ord RECORD;
  merchant RECORD;
  red RECORD;
  line_ids uuid[];
  line_total numeric;
  eligible numeric;
  discount numeric := 0;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'order snapshot is immutable' USING ERRCODE = '22023';
  END IF;
  SELECT * INTO ord FROM marathon.orders
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.order_id
   FOR UPDATE;
  IF NOT FOUND OR ord.status <> 'pending' OR ord.registration_id <> NEW.registration_id
     OR ord.merchant_account_id <> NEW.merchant_account_id
     OR ord.currency <> NEW.currency OR ord.total_minor <> NEW.total_minor THEN
    RAISE EXCEPTION 'order snapshot disagrees with order' USING ERRCODE = '22023';
  END IF;
  SELECT * INTO merchant FROM marathon.merchant_accounts
   WHERE organization_id = NEW.organization_id AND id = NEW.merchant_account_id;
  IF NOT FOUND OR merchant.provider <> NEW.provider
     OR merchant.provider_merchant_reference <> NEW.provider_merchant_reference THEN
    RAISE EXCEPTION 'order snapshot disagrees with merchant account' USING ERRCODE = '22023';
  END IF;
  SELECT array_agg(i.id ORDER BY i.id), sum(i.unit_price_minor)
    INTO line_ids, line_total
    FROM marathon.order_items i
   WHERE i.organization_id = NEW.organization_id AND i.event_id = NEW.event_id
     AND i.order_id = NEW.order_id AND i.currency = NEW.currency;
  SELECT * INTO red FROM marathon.coupon_redemptions r
   WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
     AND r.order_id = NEW.order_id AND r.released_at IS NULL;
  IF FOUND THEN
    SELECT coalesce(sum(i.unit_price_minor), 0) INTO eligible
      FROM marathon.order_items i
     WHERE i.organization_id = NEW.organization_id AND i.event_id = NEW.event_id
       AND i.order_id = NEW.order_id
       AND (red.applies_to = 'any' OR i.product_kind_snapshot = red.applies_to);
    IF eligible <> red.eligible_minor OR red.registration_id <> NEW.registration_id THEN
      RAISE EXCEPTION 'order snapshot disagrees with its coupon' USING ERRCODE = '22023';
    END IF;
    discount := red.discount_minor;
  END IF;
  IF line_ids IS NULL
     OR line_ids <> (SELECT array_agg(x ORDER BY x) FROM unnest(NEW.item_ids) x)
     OR line_total - discount <> NEW.total_minor
     OR EXISTS (
       SELECT 1 FROM marathon.order_items i
        WHERE i.organization_id = NEW.organization_id AND i.event_id = NEW.event_id
          AND i.order_id = NEW.order_id AND i.currency <> NEW.currency) THEN
    RAISE EXCEPTION 'order snapshot disagrees with order lines' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.validate_order_snapshot() FROM PUBLIC;

-- Replaces the 0021 body. Unchanged except that a coupon order must start checkout within
-- 30 minutes of being placed, while it still holds its coupon use (P5-013).
CREATE OR REPLACE FUNCTION marathon.validate_order_checkout()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'checkout state is insert-only' USING ERRCODE = '22023';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM marathon.orders
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND id = NEW.order_id AND status = 'pending'
  ) THEN
    RAISE EXCEPTION 'checkout requires a pending order' USING ERRCODE = '22023';
  END IF;
  -- Take the coupon's lock, as a redemption does, so no other order can take this order's
  -- use while its checkout starts.
  PERFORM 1 FROM marathon.coupons c
    JOIN marathon.coupon_redemptions r ON r.organization_id = c.organization_id
     AND r.event_id = c.event_id AND r.coupon_id = c.id
   WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
     AND r.order_id = NEW.order_id AND r.released_at IS NULL
   FOR UPDATE OF c;
  IF EXISTS (
    SELECT 1 FROM marathon.coupon_redemptions r
    JOIN marathon.orders o ON o.organization_id = r.organization_id
     AND o.event_id = r.event_id AND o.id = r.order_id
    WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
      AND r.order_id = NEW.order_id AND r.released_at IS NULL
      AND o.created_at < clock_timestamp() - interval '30 minutes'
  ) THEN
    RAISE EXCEPTION 'coupon order expired before checkout' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.validate_order_checkout() FROM PUBLIC;

-- Replaces the frozen v0.2 body. Unchanged except that the line-item total is reduced by
-- the order's coupon discount (P5-013).
CREATE OR REPLACE FUNCTION marathon.validate_payment_attempt()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE ord RECORD;
  item_sum NUMERIC;
  item_count BIGINT;
  merchant_ok BOOLEAN;
  reserved_refunds NUMERIC;
  discount NUMERIC;
BEGIN
  IF TG_OP = 'UPDATE' AND
     ROW(NEW.organization_id,NEW.event_id,NEW.order_id,NEW.merchant_account_id,
         NEW.provider,NEW.amount_minor,NEW.currency)
     IS DISTINCT FROM
     ROW(OLD.organization_id,OLD.event_id,OLD.order_id,OLD.merchant_account_id,
         OLD.provider,OLD.amount_minor,OLD.currency) THEN
    RAISE EXCEPTION 'payment attempt identity and amount are immutable';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.status IN ('succeeded','failed','cancelled') AND
       (NEW.status IS DISTINCT FROM OLD.status OR
        NEW.captured_minor IS DISTINCT FROM OLD.captured_minor) THEN
      RAISE EXCEPTION 'terminal payment result is immutable';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'initiated' AND NEW.status IN ('pending','succeeded','failed','cancelled')) OR
      (OLD.status = 'pending' AND NEW.status IN ('succeeded','failed','cancelled'))
    ) THEN RAISE EXCEPTION 'invalid payment status transition'; END IF;
  END IF;

  SELECT * INTO ord FROM marathon.orders
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.order_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'payment order not found'; END IF;
  IF NEW.amount_minor <> ord.total_minor OR NEW.currency <> ord.currency
     OR NEW.merchant_account_id <> ord.merchant_account_id THEN
    RAISE EXCEPTION 'payment amount/currency/merchant does not match order';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF ord.status <> 'pending' THEN RAISE EXCEPTION 'order is not payable'; END IF;
    SELECT COUNT(*), COALESCE(SUM(unit_price_minor),0)
      INTO item_count, item_sum FROM marathon.order_items
     WHERE organization_id = ord.organization_id AND event_id = ord.event_id
       AND order_id = ord.id;
    SELECT COALESCE(SUM(discount_minor),0) INTO discount FROM marathon.coupon_redemptions
     WHERE organization_id = ord.organization_id AND event_id = ord.event_id
       AND order_id = ord.id AND released_at IS NULL;
    IF item_count = 0 OR item_sum - discount <> ord.total_minor THEN
      RAISE EXCEPTION 'order total does not equal immutable line-item snapshot total';
    END IF;
    SELECT EXISTS (
      SELECT 1 FROM marathon.merchant_accounts m
      JOIN marathon.event_payment_settings s
        ON s.organization_id = m.organization_id AND s.merchant_account_id = m.id
      WHERE m.organization_id = NEW.organization_id AND m.id = NEW.merchant_account_id
        AND m.provider = NEW.provider AND m.status = 'verified'
        AND s.event_id = NEW.event_id AND s.status = 'verified'
        AND s.currency = NEW.currency
    ) INTO merchant_ok;
    IF NOT merchant_ok THEN RAISE EXCEPTION 'merchant and event payment settings not verified'; END IF;
  END IF;

  IF TG_OP = 'UPDATE' THEN
    SELECT COALESCE(SUM(amount_minor),0) INTO reserved_refunds
      FROM marathon.refunds
     WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
       AND payment_attempt_id = NEW.id AND status IN ('requested','pending','succeeded');
    IF reserved_refunds > NEW.captured_minor THEN
      RAISE EXCEPTION 'captured amount is below existing refunds';
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

-- Replaces the frozen v0.2 body. Unchanged except that an order whose total is zero
-- because a coupon covers it becomes paid without a payment (P5-013).
CREATE OR REPLACE FUNCTION marathon.validate_order_transition()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE paid_attempt BOOLEAN;
  completed_refund_total NUMERIC;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF ROW(NEW.organization_id,NEW.event_id,NEW.registration_id,
           NEW.merchant_account_id,NEW.currency,NEW.total_minor)
       IS DISTINCT FROM
       ROW(OLD.organization_id,OLD.event_id,OLD.registration_id,
           OLD.merchant_account_id,OLD.currency,OLD.total_minor)
       AND EXISTS (SELECT 1 FROM marathon.payment_attempts
                    WHERE organization_id = OLD.organization_id
                      AND event_id = OLD.event_id AND order_id = OLD.id) THEN
      RAISE EXCEPTION 'cannot alter order financial identity after checkout';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
      (OLD.status = 'pending' AND NEW.status IN ('paid','failed','cancelled')) OR
      (OLD.status = 'paid' AND NEW.status IN ('partially_refunded','refunded')) OR
      (OLD.status = 'partially_refunded' AND NEW.status = 'refunded')
    ) THEN RAISE EXCEPTION 'invalid order status transition'; END IF;

    IF NEW.status = 'paid' AND OLD.status <> 'paid' THEN
      SELECT EXISTS (
        SELECT 1 FROM marathon.payment_attempts
         WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
           AND order_id = NEW.id AND status = 'succeeded'
           AND captured_minor = NEW.total_minor
      ) INTO paid_attempt;
      IF NOT paid_attempt THEN
        SELECT NEW.total_minor = 0
           AND EXISTS (SELECT 1 FROM marathon.coupon_redemptions r
                        WHERE r.organization_id = NEW.organization_id
                          AND r.event_id = NEW.event_id AND r.order_id = NEW.id
                          AND r.released_at IS NULL)
           AND EXISTS (SELECT 1 FROM marathon.order_snapshots s
                        WHERE s.organization_id = NEW.organization_id
                          AND s.event_id = NEW.event_id AND s.order_id = NEW.id)
           AND NOT EXISTS (SELECT 1 FROM marathon.payment_attempts p
                            WHERE p.organization_id = NEW.organization_id
                              AND p.event_id = NEW.event_id AND p.order_id = NEW.id)
          INTO paid_attempt;
      END IF;
      IF NOT paid_attempt THEN RAISE EXCEPTION 'paid order requires successful full capture'; END IF;
    END IF;
    IF NEW.status IN ('partially_refunded','refunded') AND NEW.status <> OLD.status THEN
      SELECT COALESCE(SUM(r.amount_minor),0) INTO completed_refund_total
      FROM marathon.refunds r JOIN marathon.payment_attempts p
        ON p.organization_id = r.organization_id AND p.event_id = r.event_id
       AND p.id = r.payment_attempt_id
      WHERE r.organization_id = NEW.organization_id AND r.event_id = NEW.event_id
        AND r.order_id = NEW.id AND r.status = 'succeeded' AND p.status = 'succeeded';
      IF (NEW.status = 'refunded' AND completed_refund_total <> NEW.total_minor)
         OR (NEW.status = 'partially_refunded'
             AND (completed_refund_total <= 0 OR completed_refund_total >= NEW.total_minor)) THEN
        RAISE EXCEPTION 'order refund status disagrees with completed refund totals';
      END IF;
    END IF;
  END IF;
  RETURN NEW;
END;
$fn$;

DO $tenant$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['coupons', 'coupon_codes', 'coupon_redemptions',
      'coupon_code_failures'] LOOP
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
GRANT UPDATE (active, updated_at) ON marathon.coupons TO marathon_app_role;
GRANT UPDATE (released_at) ON marathon.coupon_redemptions TO marathon_app_role;
