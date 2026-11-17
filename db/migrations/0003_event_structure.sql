-- P2-003: S9 event branding, races and checkpoints. Baseline v0.2 unchanged.
-- Decisions: docs/database/schema-decisions.md (Phase 2, P2-001).

-- Branding. Object keys are private: the public role's column grant is not extended.
ALTER TABLE marathon.events
  ADD COLUMN brand_primary_color TEXT CHECK (brand_primary_color ~ '^#[0-9A-F]{6}$'),
  ADD COLUMN logo_object_key TEXT CHECK (length(trim(logo_object_key)) > 0),
  ADD COLUMN cover_object_key TEXT CHECK (length(trim(cover_object_key)) > 0);

CREATE TABLE marathon.event_races (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  code TEXT NOT NULL CHECK (code ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND length(code) <= 40),
  name TEXT NOT NULL CHECK (length(trim(name)) > 0 AND length(name) <= 120),
  distance_m INTEGER CHECK (distance_m > 0),
  sort_order INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  UNIQUE (organization_id, event_id, code),
  FOREIGN KEY (organization_id, event_id) REFERENCES marathon.events(organization_id, id)
);

CREATE TABLE marathon.event_checkpoints (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL,
  event_id UUID NOT NULL,
  race_id UUID NOT NULL,
  name TEXT NOT NULL CHECK (length(trim(name)) > 0 AND length(name) <= 120),
  distance_m INTEGER CHECK (distance_m >= 0),
  sort_order INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (organization_id, event_id, id),
  FOREIGN KEY (organization_id, event_id, race_id)
    REFERENCES marathon.event_races(organization_id, event_id, id)
);
CREATE INDEX checkpoints_by_race
  ON marathon.event_checkpoints(organization_id, event_id, race_id, sort_order);

-- Statements are explicit (no format() placeholders): Alembic passes this file through the
-- driver, which treats percent signs as parameter markers.
ALTER TABLE marathon.event_races ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.event_races FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.event_races
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
REVOKE ALL ON marathon.event_races FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON marathon.event_races TO marathon_app_role;

ALTER TABLE marathon.event_checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE marathon.event_checkpoints FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON marathon.event_checkpoints
  USING (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('marathon.organization_id', true), '')::uuid);
REVOKE ALL ON marathon.event_checkpoints FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON marathon.event_checkpoints TO marathon_app_role;
