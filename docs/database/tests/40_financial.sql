\echo 'Financial: order snapshots, capture, refunds, entitlements, downloads'
BEGIN;
\ir _fixtures.sql

INSERT INTO marathon.orders
 (id,organization_id,event_id,registration_id,merchant_account_id,order_reference,currency,total_minor)
VALUES
 ('30000000-0000-4000-8000-000000000001',
  '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '14000000-0000-4000-8000-000000000001','17000000-0000-4000-8000-000000000001',
  'ORDER-TEST-1','PKR',90000),
 ('30000000-0000-4000-8000-000000000002',
  '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '14000000-0000-4000-8000-000000000001','17000000-0000-4000-8000-000000000001',
  'ORDER-TEST-2','PKR',90000);

INSERT INTO marathon.order_items
 (id,organization_id,event_id,registration_id,order_id,product_id,
  product_kind_snapshot,unit_price_minor,currency)
VALUES ('31000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001',
 '18000000-0000-4000-8000-000000000002','all_event_photos',90000,'PKR');

DO $test$
DECLARE err TEXT;
BEGIN
 BEGIN
  INSERT INTO marathon.payment_attempts
    (organization_id,event_id,order_id,merchant_account_id,provider,amount_minor,currency)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '30000000-0000-4000-8000-000000000001',
          '17000000-0000-4000-8000-000000000001','sandbox',80000,'PKR');
  RAISE EXCEPTION 'FAIL mismatched payment amount accepted';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'payment amount/currency/merchant%' THEN RAISE; END IF;
 END;
 BEGIN
  INSERT INTO marathon.payment_attempts
    (organization_id,event_id,order_id,merchant_account_id,provider,amount_minor,currency)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '30000000-0000-4000-8000-000000000002',
          '17000000-0000-4000-8000-000000000001','sandbox',90000,'PKR');
  RAISE EXCEPTION 'FAIL payment without matching order items accepted';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'order total does not equal%' THEN RAISE; END IF;
 END;
 RAISE NOTICE 'PASS payment/order checks';
END;
$test$;

INSERT INTO marathon.payment_attempts
 (id,organization_id,event_id,order_id,merchant_account_id,provider,amount_minor,currency,status)
VALUES ('32000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '30000000-0000-4000-8000-000000000001','17000000-0000-4000-8000-000000000001',
 'sandbox',90000,'PKR','initiated');
UPDATE marathon.payment_attempts SET status='succeeded',captured_minor=90000
 WHERE id='32000000-0000-4000-8000-000000000001';
UPDATE marathon.orders SET status='paid',paid_at=now()
 WHERE id='30000000-0000-4000-8000-000000000001';

INSERT INTO marathon.download_entitlements
 (id,organization_id,event_id,registration_id,source_order_item_id,access_kind,grant_reason)
VALUES ('33000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001','31000000-0000-4000-8000-000000000001',
 'event_all','purchase');

DO $test$
DECLARE err TEXT;
BEGIN
 BEGIN
  INSERT INTO marathon.refunds
   (organization_id,event_id,order_id,payment_attempt_id,amount_minor)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '30000000-0000-4000-8000-000000000002',
          '32000000-0000-4000-8000-000000000001',100);
  RAISE EXCEPTION 'FAIL refund linked to payment of another order';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'refund requires a captured payment%' THEN RAISE; END IF;
 END;
 BEGIN
  INSERT INTO marathon.download_entitlements
   (organization_id,event_id,registration_id,source_order_item_id,access_kind,photo_id,grant_reason)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '14000000-0000-4000-8000-000000000001',
          '31000000-0000-4000-8000-000000000001','photo',
          '16000000-0000-4000-8000-000000000001','purchase');
  RAISE EXCEPTION 'FAIL purchase entitlement mismatched paid product';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'purchase entitlement must match%' THEN RAISE; END IF;
 END;
 BEGIN
  INSERT INTO marathon.download_entitlements
   (organization_id,event_id,registration_id,source_order_item_id,access_kind,grant_reason)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '14000000-0000-4000-8000-000000000001',
          '31000000-0000-4000-8000-000000000001','event_all','purchase');
  RAISE EXCEPTION 'FAIL duplicate purchased entitlement';
 EXCEPTION WHEN unique_violation THEN NULL;
 END;
 RAISE NOTICE 'PASS refund order FK and entitlement invariants';
END;
$test$;

INSERT INTO marathon.refunds
 (id,organization_id,event_id,order_id,payment_attempt_id,amount_minor,status)
VALUES ('34000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '30000000-0000-4000-8000-000000000001','32000000-0000-4000-8000-000000000001',
 50000,'succeeded');

DO $test$
DECLARE err TEXT;
BEGIN
 BEGIN
  INSERT INTO marathon.refunds
   (organization_id,event_id,order_id,payment_attempt_id,amount_minor,status)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '30000000-0000-4000-8000-000000000001',
          '32000000-0000-4000-8000-000000000001',50000,'requested');
  RAISE EXCEPTION 'FAIL refund exceeded captured payment';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'refunds exceed captured payment%' THEN RAISE; END IF;
 END;
 RAISE NOTICE 'PASS aggregate refund limit';
END;
$test$;

INSERT INTO marathon.photo_registration_matches
 (id,organization_id,event_id,photo_id,registration_id,source_kind,decision,
  reviewed_by_membership_id,reviewed_at)
VALUES ('35000000-0000-4000-8000-000000000001',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '16000000-0000-4000-8000-000000000001','14000000-0000-4000-8000-000000000001',
 'manual','approved','12000000-0000-4000-8000-000000000001',now());
INSERT INTO marathon.download_events
 (organization_id,event_id,registration_id,photo_id,entitlement_id,signed_url_expires_at)
VALUES ('10000000-0000-4000-8000-000000000001',
 '13000000-0000-4000-8000-000000000001',
 '14000000-0000-4000-8000-000000000001',
 '16000000-0000-4000-8000-000000000001',
 '33000000-0000-4000-8000-000000000001',now()+interval '5 minutes');
UPDATE marathon.orders SET status='partially_refunded'
 WHERE id='30000000-0000-4000-8000-000000000001';
INSERT INTO marathon.refunds
 (id,organization_id,event_id,order_id,payment_attempt_id,amount_minor,status)
VALUES ('34000000-0000-4000-8000-000000000002',
 '10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
 '30000000-0000-4000-8000-000000000001','32000000-0000-4000-8000-000000000001',
 40000,'succeeded');
UPDATE marathon.orders SET status='refunded'
 WHERE id='30000000-0000-4000-8000-000000000001';

DO $test$
DECLARE err TEXT;
BEGIN
 IF NOT EXISTS (SELECT 1 FROM marathon.download_entitlements
   WHERE id='33000000-0000-4000-8000-000000000001' AND revoked_at IS NOT NULL) THEN
   RAISE EXCEPTION 'full refund did not revoke purchases';
 END IF;
 BEGIN
  INSERT INTO marathon.download_events
   (organization_id,event_id,registration_id,photo_id,entitlement_id,signed_url_expires_at)
  VALUES ('10000000-0000-4000-8000-000000000001',
          '13000000-0000-4000-8000-000000000001',
          '14000000-0000-4000-8000-000000000001',
          '16000000-0000-4000-8000-000000000001',
          '33000000-0000-4000-8000-000000000001',now()+interval '5 minutes');
  RAISE EXCEPTION 'FAIL revoked entitlement issued a download';
 EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS err=MESSAGE_TEXT;
   IF err NOT LIKE 'download requires current entitlement%' THEN RAISE; END IF;
 END;
 RAISE NOTICE 'PASS download authorization and automatic full-refund revocation';
END;
$test$;
ROLLBACK;
