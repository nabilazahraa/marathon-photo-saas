-- 0037 P6-054: a photo that is paid for stays downloadable until the gallery closes.
-- Forward only; frozen v0.2 and migrations 0001-0036 are unchanged except the replaced
-- marathon.validate_download_event body (parent: 0036). No new role, grant on a table,
-- table or SECURITY DEFINER function.
--
-- Rule approved in the active conversation (Shaheer Tariq, 29 December 2026), revising for paid
-- photos the 7 December 2026 decision that viewing, buying and downloading share one check
-- (P5-003): once a photo is paid for, on its own or through the all-photos package, the
-- runner can download it until the gallery closes, unless the purchase is refunded, the photo
-- is deleted or taken down, or the match is rejected ("not them"). What is not paid for works
-- as before: photo_purchasable is unchanged and still decides viewing and buying.
--
-- Why it is needed: photo_purchasable accepts a match only at the event's current match
-- revision, so any roster change refused every paid download until the re-check finished, and a
-- photo found by a selfie stayed refused after it when the event's selfie search was paused or
-- its face data was due for deletion.
--
-- photo_downloadable: the entitlement is live and covers the photo, the photo and event are
-- published, and either the photo is purchasable now, or the entitlement is a purchase and the
-- runner's match, at whatever revision, still has a basis:
--   * never when the match is rejected or the registration is not active;
--   * face evidence only while the runner has not withdrawn face consent. A withdrawal, by the
--     runner or by a staff email correction, stops downloads of photos that only their face found
--     exactly as before: changing that is a biometric_policy decision for the project owner.
--     The same consent conditions as refresh_photo_match_validity (0031);
--   * bought on its own: any other evidence. A later bib correction does not take it back;
--   * the package: the runner's consented face, or a bib read that is still the runner's number
--     under the event's bib rules and that was read on a person or approved by staff. A staff
--     approval counts only while the match is active: once a re-check has ended it, a photo known
--     only from that approval needs a new review. A number not read on a person is never
--     released while it waits for staff.
-- Accepted limits: a runner taken off the roster and put back, without withdrawing consent, gets
-- a paid photo that only their face found again, although the gallery keeps it hidden; and the
-- package covers a face match made while the photo was still unpublished and search is now paused.
-- Free-event and manual grants are not purchases and keep the purchasable rule.

CREATE FUNCTION marathon.photo_downloadable(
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
                    SELECT 1 FROM marathon.participant_consent_events w
                    WHERE w.organization_id = fe.organization_id AND w.event_id = fe.event_id
                      AND w.registration_id = fe.registration_id AND w.action = 'withdrawn'
                      AND w.consent_kind IN ('face_enrollment', 'face_search')
                      AND w.recorded_at >= gc.recorded_at)
              ) AND COALESCE((
                SELECT c.action = 'granted' AND (c.expires_at IS NULL OR c.expires_at > now())
                FROM marathon.participant_consent_events c
                WHERE c.organization_id = x.organization_id AND c.event_id = x.event_id
                  AND c.registration_id = x.registration_id AND c.consent_kind = 'face_search'
                ORDER BY c.consent_version DESC LIMIT 1), false)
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
REVOKE ALL ON FUNCTION marathon.photo_downloadable(uuid, uuid, uuid, uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION marathon.photo_downloadable(uuid, uuid, uuid, uuid, uuid)
  TO marathon_app_role;

-- The 0023 guard with its last condition replaced. Its other conditions are kept as they were.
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
      AND marathon.photo_downloadable(NEW.organization_id, NEW.event_id, NEW.registration_id,
                                      NEW.photo_id, e.id)
  ) INTO entitled;
  IF NOT entitled THEN
    RAISE EXCEPTION 'download requires current entitlement and a purchasable or paid published match';
  END IF;
  RETURN NEW;
END;
$fn$;
