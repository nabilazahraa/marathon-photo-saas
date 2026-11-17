-- P2-010: SRS 6.2 makes registration status a minimum roster field. Migration 0004's
-- staging table had nowhere to hold it. Status is not personal data, so the purge
-- constraint is unchanged. Baseline v0.2 unchanged.
ALTER TABLE marathon.registration_import_rows
  ADD COLUMN registration_status TEXT
    CHECK (registration_status IN ('active','withdrawn'));
