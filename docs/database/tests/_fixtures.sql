-- Included within a transaction by each test file. No fixture persists.
SELECT set_config('marathon.organization_id',
  '10000000-0000-4000-8000-000000000001',true);
INSERT INTO marathon.organizations(id,name,slug) VALUES
 ('10000000-0000-4000-8000-000000000001','Org A','org-a');
INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES
 ('11000000-0000-4000-8000-000000000001','cognito-user-a','a@example.com'),
 ('11000000-0000-4000-8000-000000000002','cognito-user-b','b@example.com');
INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) VALUES
 ('12000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  '11000000-0000-4000-8000-000000000001','owner','active');
INSERT INTO marathon.events(id,organization_id,name,slug,status,published_at,gallery_mode) VALUES
 ('13000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  'Marathon A','marathon-a','published',now(),'paid');
INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,email_normalized,display_name) VALUES
 ('14000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','1001','runner-a@example.com','Runner A');
INSERT INTO marathon.photo_upload_batches(id,organization_id,event_id,uploader_membership_id,status) VALUES
 ('15000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','12000000-0000-4000-8000-000000000001','completed');
INSERT INTO marathon.photos(id,organization_id,event_id,upload_batch_id,
  source_filename,original_object_key,original_sha256,byte_size,mime_type,width_px,height_px,
  processing_status,publication_status,published_at) VALUES
 ('16000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','15000000-0000-4000-8000-000000000001',
  'a.jpg','org-a/event-a/a.jpg',decode(repeat('aa',32),'hex'),12345,'image/jpeg',2048,1365,
  'completed','published',now());
INSERT INTO marathon.merchant_accounts(id,organization_id,provider,provider_merchant_reference,status) VALUES
 ('17000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  'sandbox','merchant-a','verified');
INSERT INTO marathon.event_payment_settings(organization_id,event_id,merchant_account_id,currency,status) VALUES
 ('10000000-0000-4000-8000-000000000001','13000000-0000-4000-8000-000000000001',
  '17000000-0000-4000-8000-000000000001','PKR','verified');
INSERT INTO marathon.photo_products(id,organization_id,event_id,product_kind,currency,price_minor) VALUES
 ('18000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','single_photo','PKR',30000),
 ('18000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000001',
  '13000000-0000-4000-8000-000000000001','all_event_photos','PKR',90000);

SELECT set_config('marathon.organization_id',
  '10000000-0000-4000-8000-000000000002',true);
INSERT INTO marathon.organizations(id,name,slug) VALUES
 ('10000000-0000-4000-8000-000000000002','Org B','org-b');
INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) VALUES
 ('12000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002',
  '11000000-0000-4000-8000-000000000002','owner','active');
INSERT INTO marathon.events(id,organization_id,name,slug,status,published_at) VALUES
 ('13000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002',
  'Marathon B','marathon-b','published',now());
INSERT INTO marathon.registrations(id,organization_id,event_id,bib_number,email_normalized) VALUES
 ('14000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002',
  '13000000-0000-4000-8000-000000000002','1001','runner-b@example.com');

SELECT set_config('marathon.organization_id',
  '10000000-0000-4000-8000-000000000001',true);
