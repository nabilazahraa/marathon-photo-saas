-- 0021: P5-001 participant orders, checkout states and per-event gallery mode.
-- Forward only. Frozen v0.2 and migrations 0001-0018 are unchanged.
--
-- 1. Gallery mode (FR-PAY-01). v0.2 events.gallery_mode allows only 'paid' and 'free',
--    and the frozen entitlement guard grants free access only when it is 'free'. Prepaid
--    is a flag in event_gallery_settings on a paid event, so the frozen guard still refuses
--    free grants on prepaid events. A free event ignores the flag.
-- 2. Purchase eligibility (AGENTS.md and the fast-track record, owner decisions of 7 December
--    2026): a published photo is eligible for a runner when a current match is staff-approved
--    (bib, manual or face), or is a face match (P4-003 stores only strong face matches, which
--    skip staff review). Unreviewed bib matches are not eligible. A staff rejection of any
--    match for that photo and runner wins. This replaces the 0012 order-line check (approved
--    matches only). One function holds the rule for viewing (P4-002), buying and downloading;
--    the 0012 download guard is replaced too, so a runner can download what they could buy.
-- 3. Order snapshot (FR-PAY-04): item ids, totals and the organizer merchant reference are
--    copied into an insert-only row in the order's creation transaction. Afterwards the
--    order's lines and financial identity can no longer change. The client supplies the
--    order id (P0-007 S3); request_digest lets an exact retry return the same order.
-- 4. Checkout state: an insert-only row marks checkout started; repeating it is a no-op.
-- 5. At most one live free-event entitlement per registration, so free grants are idempotent.

-- Prepaid flag in its own table: events (and its ORM mapping) stay unchanged. The mode is
-- free when events.gallery_mode = 'free', else prepaid when this flag is set, else paid.
CREATE TABLE marathon.event_gallery_settings (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  prepaid boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (organization_id, event_id),
  FOREIGN KEY (organization_id, event_id) REFERENCES marathon.events(organization_id, id)
);

-- Security invoker: runs under the caller's tenant context and RLS, so deleted photos
-- (hidden by the 0017 policies) and other tenants' rows are never eligible.
CREATE FUNCTION marathon.photo_purchasable(
  p_organization_id uuid, p_event_id uuid, p_registration_id uuid, p_photo_id uuid
) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $fn$
  SELECT EXISTS (
    SELECT 1 FROM marathon.current_photo_registration_matches m
    JOIN marathon.photos ph ON ph.organization_id = m.organization_id
     AND ph.event_id = m.event_id AND ph.id = m.photo_id
    WHERE m.organization_id = p_organization_id AND m.event_id = p_event_id
      AND m.registration_id = p_registration_id AND m.photo_id = p_photo_id
      AND (m.decision = 'approved' OR (m.decision = 'candidate' AND EXISTS (
        -- Judge face eligibility by currently valid face evidence, not the row's first
        -- source_kind: a row keeps the source of its first contributor (0012).
        SELECT 1 FROM marathon.photo_match_evidence e
        WHERE e.organization_id = m.organization_id AND e.event_id = m.event_id
          AND e.match_id = m.id AND e.source_kind = 'face' AND e.is_active
          AND e.evaluated_revision = m.evaluated_revision)))
      AND ph.publication_status = 'published'
  ) AND NOT EXISTS (
    SELECT 1 FROM marathon.current_photo_registration_matches r
    WHERE r.organization_id = p_organization_id AND r.event_id = p_event_id
      AND r.registration_id = p_registration_id AND r.photo_id = p_photo_id
      AND r.decision = 'rejected'
  )
$fn$;
REVOKE ALL ON FUNCTION marathon.photo_purchasable(uuid, uuid, uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.photo_purchasable(uuid, uuid, uuid, uuid)
  TO marathon_app_role;

CREATE TABLE marathon.order_snapshots (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  registration_id uuid NOT NULL,
  order_id uuid NOT NULL,
  merchant_account_id uuid NOT NULL,
  provider text NOT NULL,
  provider_merchant_reference text NOT NULL,
  item_ids uuid[] NOT NULL CHECK (cardinality(item_ids) BETWEEN 1 AND 100),
  currency char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  total_minor bigint NOT NULL CHECK (total_minor >= 0),
  request_digest bytea NOT NULL CHECK (octet_length(request_digest) = 32),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (organization_id, event_id, order_id),
  UNIQUE (order_id),
  FOREIGN KEY (organization_id, event_id, registration_id, order_id)
    REFERENCES marathon.orders(organization_id, event_id, registration_id, id),
  FOREIGN KEY (organization_id, event_id, order_id, merchant_account_id)
    REFERENCES marathon.orders(organization_id, event_id, id, merchant_account_id),
  FOREIGN KEY (organization_id, merchant_account_id, provider)
    REFERENCES marathon.merchant_accounts(organization_id, id, provider)
);

CREATE TABLE marathon.order_checkouts (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  order_id uuid NOT NULL,
  started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (organization_id, event_id, order_id),
  UNIQUE (order_id),
  FOREIGN KEY (organization_id, event_id, order_id)
    REFERENCES marathon.order_snapshots(organization_id, event_id, order_id)
);

-- The snapshot must agree with the order, its lines and the merchant account at insert.
CREATE FUNCTION marathon.validate_order_snapshot()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE ord RECORD;
  merchant RECORD;
  line_ids uuid[];
  line_total numeric;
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
  IF line_ids IS NULL
     OR line_ids <> (SELECT array_agg(x ORDER BY x) FROM unnest(NEW.item_ids) x)
     OR line_total <> NEW.total_minor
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

CREATE TRIGGER order_snapshot_guard
BEFORE INSERT OR UPDATE OR DELETE ON marathon.order_snapshots
FOR EACH ROW EXECUTE FUNCTION marathon.validate_order_snapshot();

CREATE FUNCTION marathon.validate_order_checkout()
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
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.validate_order_checkout() FROM PUBLIC;

CREATE TRIGGER order_checkout_guard
BEFORE INSERT OR UPDATE OR DELETE ON marathon.order_checkouts
FOR EACH ROW EXECUTE FUNCTION marathon.validate_order_checkout();

-- Once snapshotted, an order's financial identity and reference never change. Status
-- transitions stay governed by the frozen order_transition_guard.
CREATE FUNCTION marathon.freeze_snapshotted_order()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
  IF ROW(NEW.id, NEW.organization_id, NEW.event_id, NEW.registration_id,
         NEW.merchant_account_id, NEW.order_reference, NEW.currency, NEW.total_minor,
         NEW.created_at)
     IS DISTINCT FROM
     ROW(OLD.id, OLD.organization_id, OLD.event_id, OLD.registration_id,
         OLD.merchant_account_id, OLD.order_reference, OLD.currency, OLD.total_minor,
         OLD.created_at)
     AND EXISTS (SELECT 1 FROM marathon.order_snapshots s
                  WHERE s.organization_id = OLD.organization_id
                    AND s.event_id = OLD.event_id AND s.order_id = OLD.id) THEN
    RAISE EXCEPTION 'snapshotted order is immutable' USING ERRCODE = '22023';
  END IF;
  RETURN NEW;
END;
$fn$;
REVOKE ALL ON FUNCTION marathon.freeze_snapshotted_order() FROM PUBLIC;

CREATE TRIGGER freeze_snapshotted_order
BEFORE UPDATE ON marathon.orders
FOR EACH ROW EXECUTE FUNCTION marathon.freeze_snapshotted_order();

-- Replaces the 0012 body. Unchanged except: lines of a snapshotted order are frozen, the line
-- runner must match the order, and single-photo eligibility uses marathon.photo_purchasable.
CREATE OR REPLACE FUNCTION marathon.validate_order_line()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE ord RECORD;
  product RECORD;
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
  IF EXISTS (
    SELECT 1 FROM marathon.order_snapshots s
    WHERE s.organization_id = ord.organization_id AND s.event_id = ord.event_id
      AND s.order_id = ord.id
  ) THEN RAISE EXCEPTION 'cannot mutate a snapshotted order' USING ERRCODE = '22023'; END IF;

  IF TG_OP <> 'DELETE' THEN
    IF TG_OP = 'UPDATE' AND
       ROW(NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.order_id)
       IS DISTINCT FROM
       ROW(OLD.organization_id, OLD.event_id, OLD.registration_id, OLD.order_id) THEN
      RAISE EXCEPTION 'cannot move an order line to another order or runner';
    END IF;
    IF NEW.registration_id <> ord.registration_id THEN
      RAISE EXCEPTION 'order line runner must match the order';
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
    IF NEW.product_kind_snapshot = 'single_photo' AND NOT marathon.photo_purchasable(
         NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.photo_id) THEN
      RAISE EXCEPTION 'single photo is not matched and published for runner'
        USING ERRCODE = '22023';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$fn$;

-- Replaces the 0012 body. Unchanged except that the photo must be purchasable for the
-- runner (marathon.photo_purchasable) instead of needing an approved match, so strong face
-- matches are deliverable and delivery follows the same rule as purchase.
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
      AND marathon.photo_purchasable(NEW.organization_id, NEW.event_id, NEW.registration_id,
                                     NEW.photo_id)
  ) INTO entitled;
  IF NOT entitled THEN
    RAISE EXCEPTION 'download requires current entitlement and a purchasable published match';
  END IF;
  RETURN NEW;
END;
$fn$;

CREATE UNIQUE INDEX one_live_free_event_entitlement
  ON marathon.download_entitlements (organization_id, event_id, registration_id)
  WHERE grant_reason = 'free_event' AND revoked_at IS NULL;

DO $tenant$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['order_snapshots','order_checkouts','event_gallery_settings'] LOOP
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
GRANT UPDATE (prepaid, updated_at) ON marathon.event_gallery_settings TO marathon_app_role;
