-- P2-004: S7 roster import staging rows and row-level error report. Baseline v0.2 unchanged.
-- Decisions: docs/database/schema-decisions.md (Phase 2, P2-001).
-- Error codes name a field and a reason only (for example 'bib_number.duplicate_in_file');
-- raw cell values are never stored in them. Personal fields are purged by UPDATE after
-- commit, failure or discard (no tenant role has DELETE).

CREATE TABLE marathon.registration_import_rows (
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  import_batch_id UUID NOT NULL,
  row_number INTEGER NOT NULL CHECK (row_number >= 1),
  bib_number TEXT CHECK (bib_number = trim(bib_number) AND bib_number <> ''),
  email_normalized TEXT CHECK (email_normalized = lower(trim(email_normalized))),
  display_name TEXT,
  race_category TEXT,
  error_codes TEXT[] NOT NULL DEFAULT '{}'
    CHECK (array_to_string(error_codes, ',') ~ '^([a-z_]+\.[a-z_]+(,|$))*$'),
  purged_at TIMESTAMPTZ,
  PRIMARY KEY (organization_id, event_id, import_batch_id, row_number),
  FOREIGN KEY (organization_id, event_id, import_batch_id)
    REFERENCES marathon.registration_import_batches(organization_id, event_id, id),
  CHECK (purged_at IS NULL OR (bib_number IS NULL AND email_normalized IS NULL
                               AND display_name IS NULL AND race_category IS NULL))
);
CREATE INDEX import_rows_with_errors
  ON marathon.registration_import_rows(organization_id, event_id, import_batch_id, row_number)
  WHERE cardinality(error_codes) > 0;

ALTER TABLE marathon.registration_import_rows ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.registration_import_rows FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.registration_import_rows
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
REVOKE ALL ON marathon.registration_import_rows FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON marathon.registration_import_rows TO marathon_app_role;
