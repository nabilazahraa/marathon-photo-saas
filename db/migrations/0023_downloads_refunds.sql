-- P5-003: entitled downloads and refunds.
-- Forward only. Frozen v0.2 and migrations 0001-0022 and 0026-0027 are unchanged except one replaced
-- function body (below).
--
-- 1. refund_lines: which order lines a refund covers. A full refund covers every line; a
--    partial refund covers the refunded lines only, so only their entitlements are revoked
--    once the provider confirms. Insert-only; each line belongs to the refund's order, is
--    refunded at its snapshot price, and is never in two live refunds.
-- 2. Download period (owner decision, nabilazahraa, 7 December 2026: downloads last until
--    the gallery closes). The download guard from 0021 is replaced so a download also
--    requires the event to be published; an unpublished or archived event stops
--    downloads. Everything else in that body is unchanged. Manual grants' own valid_until
--    still applies.

CREATE TABLE marathon.refund_lines (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  refund_id uuid NOT NULL REFERENCES marathon.refunds(id),
  order_id uuid NOT NULL,
  order_item_id uuid NOT NULL,
  amount_minor bigint NOT NULL CHECK (amount_minor >= 0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (refund_id, order_item_id),
  FOREIGN KEY (organization_id, event_id, order_item_id)
    REFERENCES marathon.order_items(organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, order_id)
    REFERENCES marathon.orders(organization_id, event_id, id)
);

CREATE FUNCTION marathon.validate_refund_line()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
DECLARE r RECORD;
  item RECORD;
BEGIN
  SELECT * INTO r FROM marathon.refunds
   WHERE id = NEW.refund_id AND organization_id = NEW.organization_id
     AND event_id = NEW.event_id;
  SELECT * INTO item FROM marathon.order_items
   WHERE organization_id = NEW.organization_id AND event_id = NEW.event_id
     AND id = NEW.order_item_id;
  -- Lines are added only while the refund is still open (requested or pending).
  IF r.id IS NULL OR r.status NOT IN ('requested', 'pending') THEN
    RAISE EXCEPTION 'refund lines may be added only to an open refund'
      USING ERRCODE = '22023';
  END IF;
  IF item.id IS NULL OR r.order_id <> NEW.order_id
     OR item.order_id <> NEW.order_id OR NEW.amount_minor <> item.unit_price_minor THEN
    RAISE EXCEPTION 'refund line must be a line of the refunded order at its price'
      USING ERRCODE = '22023';
  END IF;
  IF EXISTS (
    SELECT 1 FROM marathon.refund_lines l JOIN marathon.refunds o ON o.id = l.refund_id
    WHERE l.organization_id = NEW.organization_id AND l.event_id = NEW.event_id
      AND l.order_item_id = NEW.order_item_id AND l.refund_id <> NEW.refund_id
      AND o.status IN ('requested', 'pending', 'succeeded')
  ) THEN
    RAISE EXCEPTION 'order line is already refunded' USING ERRCODE = '23505';
  END IF;
  RETURN NEW;
END;
$fn$;
CREATE TRIGGER refund_line_guard
BEFORE INSERT ON marathon.refund_lines
FOR EACH ROW EXECUTE FUNCTION marathon.validate_refund_line();

ALTER TABLE marathon.refund_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.refund_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.refund_lines
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
REVOKE ALL ON marathon.refund_lines FROM PUBLIC;
GRANT SELECT, INSERT ON marathon.refund_lines TO marathon_app_role;

CREATE OR REPLACE FUNCTION marathon.validate_download_event()
RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE entitled BOOLEAN;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM marathon.download_entitlements e
    JOIN marathon.photos p ON p.organization_id = e.organization_id
      AND p.event_id = e.event_id AND p.id = NEW.photo_id
    JOIN marathon.events ev ON ev.organization_id = e.organization_id AND ev.id = e.event_id
    WHERE e.organization_id = NEW.organization_id AND e.event_id = NEW.event_id
      AND e.registration_id = NEW.registration_id AND e.id = NEW.entitlement_id
      AND e.revoked_at IS NULL AND e.valid_from <= now()
      AND (e.valid_until IS NULL OR e.valid_until > now())
      AND (e.access_kind = 'event_all' OR (e.access_kind = 'photo' AND e.photo_id = NEW.photo_id))
      AND p.publication_status = 'published'
      AND ev.status = 'published'
      AND marathon.photo_purchasable(NEW.organization_id, NEW.event_id, NEW.registration_id,
                                     NEW.photo_id)
  ) INTO entitled;
  IF NOT entitled THEN
    RAISE EXCEPTION 'download requires current entitlement and a purchasable published match';
  END IF;
  RETURN NEW;
END;
$fn$;
