# Phase 3: bulk photo ingestion and AI processing

**Status:** planned. Phase 2 is still in progress ([phase-2-progress.md](phase-2-progress.md)); Phase 3 implementation starts after the Phase 2 exit.
Scope and acceptance criteria are in [phase-delivery-plan.md](phase-delivery-plan.md#phase-3-bulk-photo-ingestion-and-ai-processing).

`status: planned` means not started. `status: implemented` never means reviewed, merged or approved.

## Owner decisions (nabilazahraa, 18 November 2026)
- **Phase 3 exit is a working product:** a live end-to-end demo on a dev AWS stack (P3-024), not code and tests alone.
- **AWS stack built alongside the app** (P3-020): buckets with storage, queue with the worker, the DetectText role with OCR. Deployment still waits for recorded `production_aws` approval.
- **Face matching in Phase 3 uses a synthetic recognizer only**, so P3-010 needs no `biometric_policy` approval. Real face indexing stays disabled (AGENTS.md) and is outside Phase 3.
- **Participant login and personal gallery remain Phase 4** (the core MVP gate).
- **Test data:** the owner reports a dataset from consenting participants. Before use, record its consent scope (bib OCR only, or face processing too), storage location, retention and deletion under `real_participant_data` (and `retention_deletion`). It never enters the repository. Face processing of it would still need `biometric_policy`.

| Task | Delivery | Risk | Owner-only gates | State |
|---|---|---|---|---|
| P3-000 | Phase 3 planning and backlog | routine | none | Implemented; first independent review applied; second review pending |
| P3-001 | Phase 3 schema, product and AWS decisions | substantive | retention_deletion | Planned |
| P3-002 | Phase 3 migration | protected | retention_deletion | Planned |
| P3-003 | Worker principal, narrowed grants, job claim | protected | none | Planned |
| P3-004 | Private object storage adapter | substantive | none | Planned |
| P3-005 | Upload batches and resumable multipart sessions API | substantive | none | Planned |
| P3-006 | Validation, server-side checksum dedupe, usage ledger | substantive | none | Planned |
| P3-007 | Queue, worker runtime, retries, dead-letter handling | substantive | none | Planned |
| P3-008 | Thumbnail and watermarked preview stage | substantive | none | Planned |
| P3-009 | Bib OCR, format rules, roster validation, re-matching | substantive | none | Planned |
| P3-010 | Per-event face indexing with a synthetic recognizer | protected | none (owner decision) | Planned |
| P3-011 | Match review and bib correction API | substantive | none | Planned |
| P3-012 | Photo publication and hiding API | substantive | none | Planned |
| P3-013 | Progress, usage reconciliation, dead-letter operations API | protected | none | Planned |
| P3-014 | Photographer bulk upload web view | substantive | none | Planned |
| P3-015 | Organizer photo library, review and pipeline dashboard | substantive | none | Planned |
| P3-016 | Platform-admin failed jobs web view | substantive | none | Planned |
| P3-017 | Recognition benchmark harness and authorized run | protected | real_participant_data, production_aws, retention_deletion | Planned |
| P3-018 | Preliminary 10k–50k throughput measurement | substantive | none | Planned |
| P3-019 | Acceptance evidence and API contract v0.5 | substantive | none | Planned |
| P3-020 | Dev AWS stack as code (CDK), built alongside | protected | production_aws (deploy) | Planned |
| P3-021 | Photo deletion under S10 | protected | retention_deletion | Planned |
| P3-022 | Event ingesting/review status transitions | substantive | none | Planned |
| P3-023 | Upload batch lifecycle and abandoned-upload cleanup | substantive | none | Planned |
| P3-024 | Live end-to-end demo on dev AWS (Phase 3 exit) | substantive | production_aws | Planned |

## Critical path
P3-001 → P3-002 → P3-003 → P3-007 → P3-006 → P3-008 / P3-009 → P3-011 / P3-012 / P3-013 → web views → P3-024 → P3-019.
P3-004 and P3-020 run alongside from P3-001.

## Open decisions (owner)
See [P3-001](../../tasks/P3-001.yaml) for the full list. The ones that block most:
- **S10 photo deletion and D-06 photo rights** (`retention_deletion`).
- **Validation location, worker grants and the cross-tenant job claim design.**
- **AWS dev account, region, budget and deploy credentials** (`production_aws`).
- **Consenting-participant dataset scope** (`real_participant_data`).
- **Upload types, limits and who may upload; bib format rules; auto-approval.**
- **Migration numbering:** after the last merged Phase 2 migration (0006 today; P2-008 may take 0007+).
