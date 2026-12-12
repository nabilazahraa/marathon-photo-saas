-- 0034 P4-012: bib matches read on a person are shown to the runner without staff review.
-- Forward only; frozen v0.2 and migrations 0001-0033 are unchanged except the replaced
-- marathon.photo_purchasable body (parent: 0033, the head on main after P5-013 coupons).
--
-- Owner decision (nabilazahraa, 12 December 2026, active conversation): remove staff approval
-- of bib matches, except that a number must be read on a runner, so numbers on banners, signs,
-- distance markers and other background text never show on their own. No OCR confidence
-- floor. This revises decision #10 / D-03 for bib matches as the 7 December 2026 decision did
-- for strong face matches.
--
-- 1. detected_bib_placements: for each OCR detection, whether its text lies on a person the
--    recognition provider found in the same image (the worker computes it when it records the
--    detection; see apps/api/src/marathon_api/worker/bib_ocr.py). Insert-only, one row per
--    detection, written with the detection snapshot, so a rematch reuses it. A detection with
--    no row (recorded before this migration, or when person detection was unavailable) counts
--    as not on a person.
-- 2. photo_purchasable: a candidate match is also purchasable when it has active bib evidence,
--    at the match's current revision, from a detection on a person. Everything else is
--    unchanged: approved matches, candidates with active face evidence, a published photo,
--    and no rejected current match. Bib candidates off a person still wait for staff, and a
--    staff or runner rejection still hides any match.

CREATE TABLE marathon.detected_bib_placements (
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  photo_id uuid NOT NULL,
  detected_bib_id uuid NOT NULL,
  on_person boolean NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, event_id, detected_bib_id),
  FOREIGN KEY (organization_id, event_id, photo_id, detected_bib_id)
    REFERENCES marathon.detected_bibs(organization_id, event_id, photo_id, id) ON DELETE CASCADE
);

ALTER TABLE marathon.detected_bib_placements ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.detected_bib_placements FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.detected_bib_placements
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
-- As for detected_bibs (0017): API and public roles never see a deleted photo's rows; the
-- worker must see them to skip work.
CREATE POLICY deleted_photo_hidden ON marathon.detected_bib_placements AS RESTRICTIVE
  TO marathon_app_role, marathon_public_role
  USING (NOT EXISTS (SELECT 1 FROM marathon.photo_deletions d
    WHERE d.organization_id = detected_bib_placements.organization_id
      AND d.photo_id = detected_bib_placements.photo_id))
  WITH CHECK (NOT EXISTS (SELECT 1 FROM marathon.photo_deletions d
    WHERE d.organization_id = detected_bib_placements.organization_id
      AND d.photo_id = detected_bib_placements.photo_id));

-- The worker records placements with the detections it inserts and reads them to prefer a
-- read on a person over a banner read of the same number; nobody updates or deletes them.
-- The API reads them through photo_purchasable (SECURITY INVOKER). No definer reads them.
REVOKE ALL ON marathon.detected_bib_placements FROM PUBLIC, marathon_app_role,
  marathon_worker_role, marathon_identity_role, marathon_public_role, marathon_bib_matching;
GRANT SELECT ON marathon.detected_bib_placements TO marathon_app_role, marathon_worker_role;
GRANT INSERT ON marathon.detected_bib_placements TO marathon_worker_role;

CREATE OR REPLACE FUNCTION marathon.photo_purchasable(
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
        -- Judge by currently valid evidence, not the row's first source_kind: a row keeps
        -- the source of its first contributor (0012). Face evidence, or bib evidence from a
        -- detection read on a person (0034).
        SELECT 1 FROM marathon.photo_match_evidence e
        WHERE e.organization_id = m.organization_id AND e.event_id = m.event_id
          AND e.match_id = m.id AND e.is_active
          AND e.evaluated_revision = m.evaluated_revision
          AND (e.source_kind = 'face' OR (e.source_kind = 'bib' AND EXISTS (
            SELECT 1 FROM marathon.detected_bib_placements b
            WHERE b.organization_id = e.organization_id AND b.event_id = e.event_id
              AND b.photo_id = e.photo_id AND b.detected_bib_id = e.detected_bib_id
              AND b.on_person))))))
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
