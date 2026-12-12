-- 0031 P4-011: photos found by a face that staff cleared on the runner's request stay found.
-- Forward only; frozen v0.2 and migrations 0001-0029 are unchanged (parent: 0024, the head on main; 0030 is unused).
--
-- Owner decision (nabilazahraa, 8 Dec 2026, P4-004 part 3): staff clearing an enrolled face
-- on the runner's request removes only the face; the runner keeps face consent and the
-- photos already found. 0028 kept those photos only until the event's next match revision
-- (any roster change, bib correction or face consent withdrawal in the event): the rematch
-- then re-judged the face evidence with marathon.refresh_photo_match_validity (0012), which
-- accepts only evidence from an active enrollment, so the cleared face's photos disappeared.
--
-- This replaces that function with one change to the face clause. Face evidence also stays
-- valid when its enrollment has a 'staff_request' clearance (0028), the clear itself took the
-- face out of service (revoked within the minute before the clearance was recorded: the staff
-- clear revokes and records in one transaction, whereas 0028 also stamps faces revoked
-- earlier, by a withdrawal or by the runner leaving the roster, which must stay hidden), and
-- the runner has not withdrawn a face consent since granting the consent that enrollment was
-- made under. Every
-- other condition is unchanged and still applies to it: the registration is active, the
-- event's face indexing and search are on and its face data is not due for deletion, and the
-- runner's current face_search consent is granted. So a withdrawal (by the runner, or by a
-- roster email correction, whose clearance reason is 'email_change'), the runner leaving the
-- roster, or the event's face data deletion still hides those photos, as before; and a later
-- re-grant does not bring back a face the runner withdrew.
--
-- Staff and runner rejections of a single face match need no schema change: a rejected
-- decision already hides the photo (photo_purchasable, 0021) and survives new evidence
-- (contribute_photo_match keeps the existing row's decision, 0012).

-- Read access the definer needs for the new clause, under the tenant policies.
GRANT SELECT (event_id, registration_id, face_enrollment_id, reason, cleared_at)
  ON marathon.face_enrollment_clearances TO marathon_bib_matching;
GRANT SELECT (consent_event_id) ON marathon.face_enrollments TO marathon_bib_matching;
GRANT SELECT (id, recorded_at) ON marathon.participant_consent_events TO marathon_bib_matching;

CREATE OR REPLACE FUNCTION marathon.refresh_photo_match_validity(p_event uuid,p_photo uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,marathon,pg_temp AS $fn$
DECLARE o uuid:=NULLIF(current_setting('marathon.organization_id',true),'')::uuid; r bigint;
BEGIN
  r:=marathon.lock_bib_event(p_event);
  UPDATE marathon.photo_match_evidence x SET evaluated_revision=r,is_active=EXISTS(
    SELECT 1 FROM marathon.registrations g WHERE g.event_id=p_event AND g.id=x.registration_id
    AND g.status='active' AND (
      x.source_kind='manual' OR
      x.source_kind='bib' AND EXISTS(SELECT 1 FROM marathon.detected_bibs b
        JOIN marathon.event_bib_rules f ON f.organization_id=b.organization_id AND f.event_id=b.event_id
        WHERE b.organization_id=o AND b.event_id=p_event AND b.id=x.detected_bib_id AND b.photo_id=p_photo
          AND COALESCE(b.corrected_bib_number,b.raw_ocr_text)=g.bib_number
          AND length(g.bib_number) BETWEEN f.min_length AND f.max_length
          AND translate(g.bib_number,f.allowed_characters,'')=''
          AND (f.prefix IS NULL OR left(g.bib_number,length(f.prefix))=f.prefix)) OR
      x.source_kind='face' AND EXISTS(SELECT 1 FROM marathon.event_ai_configs ai
        WHERE ai.event_id=p_event AND ai.face_search_enabled AND ai.face_indexing_enabled
          AND ai.collection_deleted_at IS NULL AND ai.collection_deletion_requested_at IS NULL
          AND (ai.face_retention_until IS NULL OR ai.face_retention_until>now()))
      AND (EXISTS(SELECT 1 FROM marathon.face_enrollments fe
        WHERE fe.event_id=p_event AND fe.registration_id=g.id AND fe.id=x.face_enrollment_id
          AND fe.status='active' AND fe.revoked_at IS NULL)
        -- 0031: a face staff cleared on the runner's request keeps the photos it found,
        -- unless the runner withdrew a face consent after enrolling it.
        OR EXISTS(SELECT 1 FROM marathon.face_enrollment_clearances k
          JOIN marathon.face_enrollments fe ON fe.event_id=k.event_id
            AND fe.registration_id=k.registration_id AND fe.id=k.face_enrollment_id
          JOIN marathon.participant_consent_events gc ON gc.event_id=fe.event_id
            AND gc.registration_id=fe.registration_id AND gc.id=fe.consent_event_id
          WHERE k.event_id=p_event AND k.registration_id=g.id
            AND k.face_enrollment_id=x.face_enrollment_id AND k.reason='staff_request'
            AND fe.revoked_at<=k.cleared_at AND fe.revoked_at>k.cleared_at-interval '1 minute'
            AND NOT EXISTS(SELECT 1 FROM marathon.participant_consent_events w
              WHERE w.event_id=p_event AND w.registration_id=g.id
                AND w.consent_kind IN ('face_enrollment','face_search') AND w.action='withdrawn'
                AND w.recorded_at>=gc.recorded_at)))
      AND EXISTS(SELECT 1 FROM marathon.participant_consent_events c WHERE c.event_id=p_event
        AND c.registration_id=g.id AND c.consent_kind='face_search' AND c.action='granted'
        AND (c.expires_at IS NULL OR c.expires_at>now())
        AND c.consent_version=(SELECT max(consent_version) FROM marathon.participant_consent_events
          WHERE event_id=p_event AND registration_id=g.id AND consent_kind='face_search'))))
    WHERE x.organization_id=o AND x.event_id=p_event AND x.photo_id=p_photo;
  UPDATE marathon.photo_registration_matches m SET evaluated_revision=r,
    is_active=(v.valid AND (m.is_active OR m.decision<>'approved')),
    validity_reason=CASE WHEN NOT v.valid THEN 'evidence_outdated'
      WHEN NOT m.is_active AND m.decision='approved' THEN 'review_required' ELSE 'evidence_valid' END
    FROM (SELECT match_id,bool_or(is_active) AS valid FROM marathon.photo_match_evidence
      WHERE organization_id=o AND event_id=p_event AND photo_id=p_photo GROUP BY match_id) v
    WHERE m.organization_id=o AND m.event_id=p_event AND m.id=v.match_id;
  INSERT INTO marathon.photo_bib_evaluations(organization_id,event_id,photo_id,revision)
    VALUES(o,p_event,p_photo,r) ON CONFLICT(organization_id,event_id,photo_id)
    DO UPDATE SET revision=EXCLUDED.revision;
END;
$fn$;
-- CREATE OR REPLACE keeps the marathon_bib_matching owner and ACL; restate the ACL.
REVOKE ALL ON FUNCTION marathon.refresh_photo_match_validity(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.refresh_photo_match_validity(uuid,uuid) TO marathon_worker_role;
