-- 0040: approval of first events and images, and hiding. Rolled back at the end.
BEGIN;
CREATE FUNCTION pg_temp.ok(p boolean, m text) RETURNS void LANGUAGE plpgsql AS
$$ BEGIN IF p IS NOT TRUE THEN RAISE EXCEPTION 'FAILED: %', m; END IF; END $$;
CREATE FUNCTION pg_temp.refused(q text, code text) RETURNS void LANGUAGE plpgsql AS
$$ BEGIN
  EXECUTE q;
  RAISE EXCEPTION 'FAILED: accepted %', q;
EXCEPTION WHEN OTHERS THEN
  IF SQLSTATE <> code THEN RAISE; END IF;
END $$;

SELECT pg_temp.ok((SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
  WHERE oid='marathon.event_reviews'::regclass), 'row security forced');
SELECT pg_temp.ok(NOT has_any_column_privilege(r,'marathon.event_reviews',p), r||' has no '||p)
FROM (VALUES ('marathon_app_role','INSERT'),('marathon_app_role','UPDATE'),
  ('marathon_worker_role','SELECT'),('marathon_public_role','SELECT'),
  ('marathon_identity_role','SELECT')) x(r,p);
SELECT pg_temp.ok(NOT has_column_privilege('marathon_public_directory_resolver',
  'marathon.event_reviews',c,'SELECT'), c||' is not for public reads')
FROM unnest(ARRAY['listing_note','logo_note','cover_note','listing_reason']) c;
SELECT pg_temp.ok(p.prosecdef AND p.proacl IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM aclexplode(p.proacl) a WHERE a.grantee=0)
    AND has_function_privilege('marathon_identity_role',p.oid,'EXECUTE')=(p.proname LIKE 'admin%')
    AND has_function_privilege('marathon_public_role',p.oid,'EXECUTE')=(p.proname LIKE 'public%')
    AND has_function_privilege('marathon_app_role',p.oid,'EXECUTE')
      =(p.proname LIKE 'participant%')
    AND NOT has_function_privilege('marathon_worker_role',p.oid,'EXECUTE'), p.proname)
FROM pg_proc p WHERE p.pronamespace='marathon'::regnamespace AND p.proname IN (
  'record_event_review','admin_event_review_queue','admin_review_event','admin_set_event_hidden',
  'admin_event_review_image','admin_event_owner_emails','admin_event_review_states',
  'public_directory_page','public_visible_event','public_approved_branding',
  'public_approved_branding_object','participant_visible_event_organization');

INSERT INTO marathon.organizations(id,name,slug) VALUES
  ('a0400000-0000-4000-8000-000000000001','Reviewed','reviewed-0040'),
  ('a0400000-0000-4000-8000-000000000002','Other','other-0040');
INSERT INTO marathon.app_users(id,auth_subject,email_normalized) VALUES
  ('a0400000-0000-4000-8000-000000000011','admin-0040','admin-0040@example.invalid'),
  ('a0400000-0000-4000-8000-000000000012','owner-0040','owner-0040@example.invalid');
INSERT INTO marathon.platform_admins(user_id) VALUES ('a0400000-0000-4000-8000-000000000011');
INSERT INTO marathon.organization_memberships(id,organization_id,user_id,role,status) VALUES
  ('a0400000-0000-4000-8000-000000000021','a0400000-0000-4000-8000-000000000001',
   'a0400000-0000-4000-8000-000000000012','owner','active');

-- Legacy: no row. It stays listed, and its first change writes the row from its old state.
INSERT INTO marathon.events(id,organization_id,name,slug,status,starts_at,published_at,
  logo_object_key) VALUES ('a0400000-0000-4000-8000-000000000039',
  'a0400000-0000-4000-8000-000000000002','Legacy','legacy-0040','published',now(),now(),'old');
DELETE FROM marathon.event_reviews WHERE event_id='a0400000-0000-4000-8000-000000000039';
SET LOCAL ROLE marathon_public_role;
SELECT pg_temp.ok((SELECT count(*)=1 FROM marathon.public_directory_page('Legacy',NULL,NULL,NULL,
  NULL,50)), 'legacy listed');
SELECT pg_temp.ok((SELECT object_key='old' FROM marathon.public_approved_branding_object(
  'a0400000-0000-4000-8000-000000000039','logo')), 'legacy logo public');
RESET ROLE;
UPDATE marathon.events SET logo_object_key='new'
  WHERE id='a0400000-0000-4000-8000-000000000039';
SET LOCAL ROLE marathon_public_role;
SELECT pg_temp.ok((SELECT object_key='old' FROM marathon.public_approved_branding_object(
  'a0400000-0000-4000-8000-000000000039','logo')), 'old logo until the new one is approved');
SELECT pg_temp.ok((SELECT count(*)=1 FROM marathon.public_directory_page('Legacy',NULL,NULL,NULL,
  NULL,50)), 'legacy still listed');
RESET ROLE;
-- An organization with a listed event needs no second check of an event.
INSERT INTO marathon.events(id,organization_id,name,slug) VALUES
  ('a0400000-0000-4000-8000-000000000038','a0400000-0000-4000-8000-000000000002','Second','s-0040');
UPDATE marathon.events SET status='published', published_at=now()
  WHERE id='a0400000-0000-4000-8000-000000000038';
SELECT pg_temp.ok((SELECT listing_status='approved' FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000038'), 'second event listed at once');

-- An organizer's own writes, as the API's role.
SELECT set_config('marathon.organization_id','a0400000-0000-4000-8000-000000000001',true);
SET LOCAL ROLE marathon_app_role;
INSERT INTO marathon.events(id,organization_id,name,slug,starts_at) VALUES
  ('a0400000-0000-4000-8000-000000000031','a0400000-0000-4000-8000-000000000001','First','f-0040',
   '2027-02-01T04:00:00Z'),
  ('a0400000-0000-4000-8000-000000000032','a0400000-0000-4000-8000-000000000001','Twin','t-0040',
   '2027-02-02T04:00:00Z');
UPDATE marathon.events SET status='published', published_at=now(), cover_object_key='c1'
  WHERE id='a0400000-0000-4000-8000-000000000031';
UPDATE marathon.events SET status='published', published_at=now()
  WHERE id='a0400000-0000-4000-8000-000000000032';
SELECT pg_temp.ok((SELECT count(*)=2 AND bool_and(listing_status='pending')
  FROM marathon.event_reviews), 'both first events wait; other organizations are not visible');
SELECT pg_temp.refused(q,'42501') FROM (VALUES
  ('UPDATE marathon.event_reviews SET listing_status=''approved'''),
  ('DELETE FROM marathon.event_reviews'),
  ('INSERT INTO marathon.event_reviews(event_id,organization_id) VALUES (gen_random_uuid(),gen_random_uuid())'),
  ('SELECT marathon.record_event_review()'),
  ('SELECT * FROM marathon.admin_event_review_queue(''a0400000-0000-4000-8000-000000000011'')'),
  ('SELECT * FROM marathon.public_directory_page(NULL,NULL,NULL,NULL,NULL,50)')) x(q);
RESET ROLE;
SELECT set_config('marathon.organization_id','',true);

SET LOCAL ROLE marathon_public_role;
SELECT pg_temp.ok((SELECT count(*)=0 FROM marathon.public_directory_page('First',NULL,NULL,NULL,
  NULL,50)), 'waiting event not listed');
SELECT pg_temp.ok((SELECT count(*)=1 FROM marathon.public_visible_event(
  'a0400000-0000-4000-8000-000000000031')), 'waiting event opens by its link');
SELECT pg_temp.ok((SELECT cover_version IS NULL FROM marathon.public_approved_branding(
  ARRAY['a0400000-0000-4000-8000-000000000031'::uuid])), 'waiting cover not public');
SELECT pg_temp.refused('SELECT * FROM marathon.event_reviews','42501');
RESET ROLE;

SET LOCAL ROLE marathon_identity_role;
SELECT pg_temp.refused(q,'42501') FROM (VALUES
  ('SELECT * FROM marathon.event_reviews'),
  ('SELECT * FROM marathon.admin_event_review_queue(''a0400000-0000-4000-8000-000000000012'')'),
  ('SELECT * FROM marathon.admin_review_event(''a0400000-0000-4000-8000-000000000012'',
    ''a0400000-0000-4000-8000-000000000031'',''cover'',left(md5(''c1''),16),true,NULL,NULL)'),
  ('SELECT marathon.admin_set_event_hidden(''a0400000-0000-4000-8000-000000000012'',
    ''a0400000-0000-4000-8000-000000000031'',true)'),
  ('SELECT * FROM marathon.admin_event_review_image(''a0400000-0000-4000-8000-000000000012'',
    ''a0400000-0000-4000-8000-000000000031'',''cover'',false)'),
  ('SELECT * FROM marathon.admin_event_owner_emails(''a0400000-0000-4000-8000-000000000012'',
    ''a0400000-0000-4000-8000-000000000031'')'),
  ('SELECT * FROM marathon.admin_event_review_states(''a0400000-0000-4000-8000-000000000012'',
    ARRAY[''a0400000-0000-4000-8000-000000000031''::uuid])')) x(q);
SELECT pg_temp.ok((SELECT count(*)=1 AND bool_and(cover_version=left(md5('c1'),16)
    AND current_cover_version IS NULL AND logo_version IS NULL AND listing_version IS NOT NULL
    AND earlier_events=1 AND owner_email='owner-0040@example.invalid')
  FROM marathon.admin_event_review_queue('a0400000-0000-4000-8000-000000000011')
  WHERE event_id='a0400000-0000-4000-8000-000000000031'), 'queue row');
-- A decision about something else than what the admin saw, or a malformed one.
SELECT pg_temp.refused(format('SELECT * FROM marathon.admin_review_event(
  ''a0400000-0000-4000-8000-000000000011'',''a0400000-0000-4000-8000-000000000031'',%s)',a),code)
FROM (VALUES
  ('''cover'',''0000000000000000'',true,NULL,NULL','22023'),
  ('''event'',''0000000000000000'',true,NULL,NULL','22023'),
  ('''logo'',''0000000000000000'',true,NULL,NULL','22023'),
  ('''cover'',left(md5(''c1''),16),false,NULL,NULL','22023'),
  ('''cover'',left(md5(''c1''),16),true,''quality'',NULL','22023'),
  ('''cover'',left(md5(''c1''),16),false,''test_event'',NULL','23514')) x(a,code);
SELECT marathon.admin_review_event('a0400000-0000-4000-8000-000000000011',
  'a0400000-0000-4000-8000-000000000031','cover',left(md5('c1'),16),false,'quality','Too dark');
SELECT marathon.admin_review_event('a0400000-0000-4000-8000-000000000011',event_id,'event',
  listing_version,true,NULL,NULL)
  FROM marathon.admin_event_review_queue('a0400000-0000-4000-8000-000000000011')
  WHERE event_id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT count(*)=0 FROM marathon.admin_event_review_queue(
  'a0400000-0000-4000-8000-000000000011') WHERE event_id='a0400000-0000-4000-8000-000000000031'),
  'nothing waits after both decisions');
RESET ROLE;

SET LOCAL ROLE marathon_public_role;
SELECT pg_temp.ok((SELECT count(*)=1 FROM marathon.public_directory_page('First',NULL,NULL,NULL,
  NULL,50)), 'approved event listed');
SELECT pg_temp.ok((SELECT count(*)=0 FROM marathon.public_approved_branding_object(
  'a0400000-0000-4000-8000-000000000031','cover')), 'refused cover not public');
RESET ROLE;

-- A new cover waits, is approved, and its replacement returns the key to delete.
UPDATE marathon.events SET cover_object_key='c2' WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT rejected_cover_key IS NULL AND cover_note IS NULL
  FROM marathon.event_reviews WHERE event_id='a0400000-0000-4000-8000-000000000031'),
  'a new cover clears the refusal');
SELECT marathon.admin_review_event('a0400000-0000-4000-8000-000000000011',
  'a0400000-0000-4000-8000-000000000031','cover',left(md5('c2'),16),true,NULL,NULL);
UPDATE marathon.events SET cover_object_key='c3' WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT replaced_key='c2' FROM marathon.admin_review_event(
  'a0400000-0000-4000-8000-000000000011','a0400000-0000-4000-8000-000000000031','cover',
  left(md5('c3'),16),true,NULL,NULL)), 'the replaced cover is returned');
UPDATE marathon.events SET cover_object_key=NULL WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT approved_cover_key IS NULL FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000031'), 'a removed cover is gone for everyone');

-- The logo has its own branch: removing it takes the public one away too.
UPDATE marathon.events SET logo_object_key='l1' WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT marathon.admin_review_event('a0400000-0000-4000-8000-000000000011',
  'a0400000-0000-4000-8000-000000000031','logo',left(md5('l1'),16),true,NULL,NULL);
SELECT pg_temp.ok((SELECT approved_logo_key='l1' FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000031'), 'logo approved');
UPDATE marathon.events SET logo_object_key=NULL WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT approved_logo_key IS NULL FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000031'), 'a removed logo is gone for everyone');
-- Publishing an approved event again asks for no second approval.
UPDATE marathon.events SET status='draft', published_at=NULL WHERE id='a0400000-0000-4000-8000-000000000031';
UPDATE marathon.events SET status='published', published_at=now() WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT listing_status='approved' FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000031'), 'still approved after publishing again');

-- Hidden: absent everywhere, not reviewable, and publishing again does not bring it back.
SELECT marathon.admin_set_event_hidden('a0400000-0000-4000-8000-000000000011',
  'a0400000-0000-4000-8000-000000000031',true);
UPDATE marathon.events SET status='draft', published_at=NULL WHERE id='a0400000-0000-4000-8000-000000000031';
UPDATE marathon.events SET status='published', published_at=now() WHERE id='a0400000-0000-4000-8000-000000000031';
SELECT pg_temp.ok((SELECT count(*)=0 FROM marathon.public_visible_event(
  'a0400000-0000-4000-8000-000000000031')), 'hidden page');
SELECT pg_temp.ok((SELECT count(*)=0 FROM marathon.public_directory_page('First',NULL,NULL,NULL,
  NULL,50)), 'hidden from the directory');
SELECT pg_temp.ok(marathon.participant_visible_event_organization(
  'a0400000-0000-4000-8000-000000000031') IS NULL, 'no sign-in to a hidden event');
SELECT marathon.admin_set_event_hidden('a0400000-0000-4000-8000-000000000011',
  'a0400000-0000-4000-8000-000000000031',true);
-- Its organization's only approved event is hidden, so the next one waits.
INSERT INTO marathon.events(id,organization_id,name,slug,cover_object_key) VALUES
  ('a0400000-0000-4000-8000-000000000033','a0400000-0000-4000-8000-000000000001','Third','th-0040','c9');
UPDATE marathon.event_reviews SET cover_submitted_at=now()-interval '30 days'
  WHERE event_id='a0400000-0000-4000-8000-000000000033';
UPDATE marathon.events SET status='published', published_at=now() WHERE id='a0400000-0000-4000-8000-000000000033';
SELECT pg_temp.ok((SELECT listing_status='pending' FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000033'), 'a hidden event vouches for no other');
SELECT pg_temp.ok((SELECT submitted_at >= now() FROM marathon.admin_event_review_queue(
  'a0400000-0000-4000-8000-000000000011') WHERE event_id='a0400000-0000-4000-8000-000000000033'),
  'an image of a draft waits from publication');
SELECT marathon.admin_set_event_hidden('a0400000-0000-4000-8000-000000000011',
  'a0400000-0000-4000-8000-000000000031',false);
SELECT pg_temp.ok(marathon.participant_visible_event_organization(
  'a0400000-0000-4000-8000-000000000031') IS NOT NULL, 'shown again');
SELECT pg_temp.ok((SELECT count(*)=1 FROM marathon.platform_audit_events WHERE action='event.hidden'
  AND resource_id='a0400000-0000-4000-8000-000000000031'), 'hiding is audited once');

-- A refused event waits again when its details change.
SELECT marathon.admin_review_event('a0400000-0000-4000-8000-000000000011',event_id,'event',
  listing_version,false,'test_event',NULL)
  FROM marathon.admin_event_review_queue('a0400000-0000-4000-8000-000000000011')
  WHERE event_id='a0400000-0000-4000-8000-000000000032';
SELECT pg_temp.ok((SELECT listing_status='rejected' FROM marathon.event_reviews
  WHERE event_id='a0400000-0000-4000-8000-000000000032'), 'refused');
UPDATE marathon.events SET name='Twin Run' WHERE id='a0400000-0000-4000-8000-000000000032';
SELECT pg_temp.ok((SELECT listing_status='pending' AND listing_reason IS NULL
  FROM marathon.event_reviews WHERE event_id='a0400000-0000-4000-8000-000000000032'),
  'a corrected event waits again');
ROLLBACK;
