-- 0038 P6-056: a paid photo that only the runner's face found stays downloadable after they
-- withdraw face consent. Forward only; replaces the body of marathon.photo_downloadable (0037)
-- and adds one index. No new role, grant, table or SECURITY DEFINER function. The function keeps
-- its ACL and stays SECURITY INVOKER; photo_purchasable and the download guard are unchanged.
--
-- biometric_policy decision (nabilazahraa's approval, confirmed by the user in the active
-- conversation, 29 December 2026): a runner who withdraws face permission keeps the photos they
-- paid for until the gallery closes. Downloading uses no face data: withdrawal still stops
-- searches, deletes the face template and hides unpaid face matches, exactly as before. Keeping
-- means keeping what was bought: an order placed after the withdrawal, such as the package, does
-- not bring back photos the withdrawal hid. The order's time counts, not the payment's, so a
-- payment that completes after the withdrawal still delivers what was ordered before it. A
-- withdrawal counts against the enrollment it ended, not against one the runner made after it:
-- the runner may withdraw only face search, and a new enrollment then points to the same older
-- enrollment consent. revoked_at covers a withdrawal that began before the enrollment existed.
--
-- The exception in that decision: after staff correct the registration's email the face may be
-- another person's, so face evidence from an enrollment made before the correction never counts.
-- Two records show a correction and either one is enough:
--   * the enrollment's clearance with reason email_change (0028). An enrollment staff had already
--     cleared on request keeps its first clearance, so this alone would miss a later correction;
--   * the registration.email_changed audit event, written in the same transaction as every email
--     change (screen and roster import) and append-only for the API, at or after the consent the
--     enrollment was made under. The API stamps it with the clock while it holds the runner's
--     consent lock, so a change that waited for a lock never looks older than a consent it
--     replaced. These rows must outlive the event's gallery: any future purge of audit_events
--     has to keep them.
-- An enrollment made after the correction is the corrected runner's own and counts.
--
-- Everything else in the rule is as 0037 states, except its paragraph on withdrawn consent. An
-- expired consent no longer stops a paid download either; nothing sets an expiry (0026).

CREATE INDEX registration_email_changes ON marathon.audit_events
  (organization_id, event_id, resource_id, occurred_at)
  WHERE action = 'registration.email_changed';

CREATE OR REPLACE FUNCTION marathon.photo_downloadable(
  p_organization_id uuid, p_event_id uuid, p_registration_id uuid, p_photo_id uuid,
  p_entitlement_id uuid
) RETURNS boolean
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $fn$
  SELECT EXISTS (
    SELECT 1 FROM marathon.download_entitlements d
    JOIN marathon.photos ph ON ph.organization_id = d.organization_id
     AND ph.event_id = d.event_id AND ph.id = p_photo_id
    JOIN marathon.events ev ON ev.organization_id = d.organization_id AND ev.id = d.event_id
    WHERE d.organization_id = p_organization_id AND d.event_id = p_event_id
      AND d.registration_id = p_registration_id AND d.id = p_entitlement_id
      AND d.revoked_at IS NULL AND d.valid_from <= now()
      AND (d.valid_until IS NULL OR d.valid_until > now())
      AND (d.access_kind = 'event_all' OR (d.access_kind = 'photo' AND d.photo_id = p_photo_id))
      AND ph.publication_status = 'published' AND ev.status = 'published'
      -- The paid test first: it is the cheaper one while a re-check is pending.
      AND ((d.grant_reason = 'purchase' AND EXISTS (
          SELECT 1 FROM marathon.photo_registration_matches m
          JOIN marathon.registrations g ON g.organization_id = m.organization_id
           AND g.event_id = m.event_id AND g.id = m.registration_id AND g.status = 'active'
          JOIN marathon.photo_match_evidence x ON x.organization_id = m.organization_id
           AND x.event_id = m.event_id AND x.match_id = m.id
          WHERE m.organization_id = p_organization_id AND m.event_id = p_event_id
            AND m.registration_id = p_registration_id AND m.photo_id = p_photo_id
            AND m.decision IN ('approved', 'candidate')
            AND CASE x.source_kind
              WHEN 'face' THEN EXISTS (
                SELECT 1 FROM marathon.face_enrollments fe
                JOIN marathon.participant_consent_events gc
                  ON gc.organization_id = fe.organization_id AND gc.event_id = fe.event_id
                 AND gc.registration_id = fe.registration_id AND gc.id = fe.consent_event_id
                WHERE fe.organization_id = x.organization_id AND fe.event_id = x.event_id
                  AND fe.registration_id = x.registration_id AND fe.id = x.face_enrollment_id
                  AND NOT EXISTS (
                    SELECT 1 FROM marathon.face_enrollment_clearances k
                    WHERE k.organization_id = fe.organization_id AND k.event_id = fe.event_id
                      AND k.registration_id = fe.registration_id
                      AND k.face_enrollment_id = fe.id AND k.reason = 'email_change')
                  AND NOT EXISTS (
                    SELECT 1 FROM marathon.audit_events a
                    WHERE a.organization_id = fe.organization_id AND a.event_id = fe.event_id
                      AND a.resource_id = fe.registration_id
                      AND a.action = 'registration.email_changed'
                      AND a.occurred_at >= gc.recorded_at)
                  AND NOT EXISTS (
                    SELECT 1 FROM marathon.participant_consent_events w
                    JOIN marathon.order_items i ON i.organization_id = d.organization_id
                     AND i.event_id = d.event_id AND i.registration_id = d.registration_id
                     AND i.id = d.source_order_item_id
                    JOIN marathon.orders o ON o.organization_id = i.organization_id
                     AND o.event_id = i.event_id AND o.id = i.order_id
                    WHERE w.organization_id = fe.organization_id AND w.event_id = fe.event_id
                      AND w.registration_id = fe.registration_id AND w.action = 'withdrawn'
                      AND w.consent_kind IN ('face_enrollment', 'face_search')
                      AND w.recorded_at >= LEAST(fe.created_at, COALESCE(fe.revoked_at, fe.created_at))
                      AND w.recorded_at <= o.created_at))
              WHEN 'bib' THEN (
                (m.decision = 'approved' AND (d.access_kind = 'photo' OR m.is_active))
                OR EXISTS (
                  SELECT 1 FROM marathon.detected_bib_placements b
                  WHERE b.organization_id = x.organization_id AND b.event_id = x.event_id
                    AND b.photo_id = x.photo_id AND b.detected_bib_id = x.detected_bib_id
                    AND b.on_person)
                -- Bought after an approval staff later reset. With face evidence on the match
                -- the face may have been the reason it was sold, so it must pass on its own.
                OR (d.access_kind = 'photo' AND NOT EXISTS (
                  SELECT 1 FROM marathon.photo_match_evidence f
                  WHERE f.organization_id = m.organization_id AND f.event_id = m.event_id
                    AND f.match_id = m.id AND f.source_kind = 'face'))
              ) AND (d.access_kind = 'photo' OR EXISTS (
                SELECT 1 FROM marathon.detected_bibs t
                JOIN marathon.event_bib_rules f ON f.organization_id = t.organization_id
                 AND f.event_id = t.event_id
                WHERE t.organization_id = x.organization_id AND t.event_id = x.event_id
                  AND t.photo_id = x.photo_id AND t.id = x.detected_bib_id
                  AND COALESCE(t.corrected_bib_number, t.raw_ocr_text) = g.bib_number
                  AND length(g.bib_number) BETWEEN f.min_length AND f.max_length
                  AND translate(g.bib_number, f.allowed_characters, '') = ''
                  AND (f.prefix IS NULL OR left(g.bib_number, length(f.prefix)) = f.prefix)))
              ELSE d.access_kind = 'photo' OR (m.decision = 'approved' AND m.is_active)
            END))
        OR marathon.photo_purchasable(p_organization_id, p_event_id, p_registration_id, p_photo_id))
  )
$fn$;
