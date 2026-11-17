# Project documents

Source-of-truth order is defined in [AGENTS.md](../AGENTS.md). Original schema, SQL test suites, requirements and handover files are preserved. Current implementation and planning documents are maintained alongside them. Phases 0 and 1 are complete per the project owner (17 November 2026); Phase 1 evidence is in `exec-plans/phase-1-progress.md` and current Phase 2 work in `exec-plans/phase-2-progress.md`.

| Path | Status |
|---|---|
| `database/marathon_photo_schema_v0_2.sql` + notes + `tests/` | Authoritative schema v0.2; do not change without owner approval |
| `requirements/Marathon_Photo_SaaS_SRS_v1_0.*` | SRS v1.0 (draft label retained in file; baseline per handover) |
| `api/marathon_photo_openapi_v0_1.yaml` | Historical draft; superseded by reconciled v0.2 |
| `api/marathon_photo_openapi_v0_2.yaml` | Preserved Phase 0 design baseline |
| `api/marathon_photo_openapi_v0_3.yaml` + `api/phase-1-runtime.md` | Phase 1 revision and implemented endpoint subset |
| `api/marathon_photo_openapi_v0_4.yaml` + `api/phase-2-runtime.md` | Phase 2 revision (in progress) and the endpoints it adds |
| `handover/` | Handover README and PDF, plus the original architecture decision and phase plan (byte-identical copies) |
| `historical/` | v0.1 schema, ERD, Django/AWS architecture. Reference only, superseded: the architecture document carries a header note to that effect, and its content is otherwise unchanged |
| `roadmap.md` | Product roadmap and delivery priority rules |
| `architecture/` | Current product architecture decision |
| `exec-plans/phase-delivery-plan.md` | Product delivery plan, P0–P6, with capabilities, requirements, dependencies, constraints and acceptance |
| `engineering/` | How we build it: quality gates and the collaborative workflow |

`architecture/current-architecture.md` and `exec-plans/phase-delivery-plan.md` were reconciled against the handover originals in P0-003. Nothing material was dropped.
