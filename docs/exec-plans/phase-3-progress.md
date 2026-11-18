# Phase 3: bulk photo ingestion and AI processing

**Status:** planned. Phase 2 is still in progress ([phase-2-progress.md](phase-2-progress.md)); Phase 3 implementation starts after the Phase 2 exit.
Scope and acceptance criteria are in [phase-delivery-plan.md](phase-delivery-plan.md#phase-3-bulk-photo-ingestion-and-ai-processing).

`status: planned` means not started. `status: implemented` never means reviewed, merged or approved.

| Task | Delivery | Risk | Owner-only gates | State |
|---|---|---|---|---|
| P3-000 | Phase 3 planning and backlog | routine | none | Implemented; human review pending |
| P3-001 | Phase 3 decisions (S10 deletion, upload types/limits, namespaces, bib rules, variants, queue) | substantive | retention_deletion | Planned |
| P3-002 | Phase 3 migration (ingestion, bib rules, deletion fields) | protected | none | Planned |
| P3-003 | Worker database principal and job lease functions | protected | none | Planned |
| P3-004 | Private object storage adapter | substantive | none | Planned |
| P3-005 | Upload batches and resumable multipart sessions API | substantive | none | Planned |
| P3-006 | Validation, checksum dedupe and usage ledger | substantive | none | Planned |
| P3-007 | Queue, worker runtime, retries and dead-letter handling | substantive | none | Planned |
| P3-008 | Thumbnail and watermarked preview stage | substantive | none | Planned |
| P3-009 | Bib OCR with event format rules and roster validation | substantive | none (live calls need production_aws) | Planned |
| P3-010 | Gated per-event face indexing behind a fake adapter | protected | biometric_policy | Planned |
| P3-011 | Match review and bib correction API | substantive | none | Planned |
| P3-012 | Photo publication, hiding and deletion API | substantive | retention_deletion | Planned |
| P3-013 | Pipeline progress, usage reconciliation and dead-letter operations API | substantive | none | Planned |
| P3-014 | Photographer bulk upload web view | substantive | none | Planned |
| P3-015 | Organizer photo library, match review and pipeline dashboard | substantive | none | Planned |
| P3-016 | Platform-admin failed jobs web view | substantive | none | Planned |
| P3-017 | Recognition benchmark harness and authorized run | protected | real_participant_data, production_aws | Planned |
| P3-018 | Preliminary 10k–50k throughput measurement | substantive | none | Planned |
| P3-019 | Phase 3 acceptance evidence and API contract v0.5 | substantive | none | Planned |

## Critical path
P3-001 → P3-002 → P3-003 / P3-004 → P3-005 → P3-006 → P3-007 → P3-008 / P3-009 → P3-011 / P3-013 → web views → P3-019.

## Open decisions (owner)
- **S10 photo deletion** (FR-ORG-06), under the `retention_deletion` gate.
- **Accepted upload types.** SRS FR-UPL-01 names JPEG; v0.2 `photos.mime_type` also allows PNG and WebP.
- **Event bib format rules** (FR-AI-02). v0.2 has no column for them.
- **Biometric policy** (D-02, D-03). Face indexing stays disabled until it is approved.
- **Benchmark dataset and AWS account** for P3-017 (`real_participant_data`, `production_aws`).
- **Migration numbering.** Phase 3 migrations follow the last merged Phase 2 migration (0006 today; P2-008 may take 0007+).
