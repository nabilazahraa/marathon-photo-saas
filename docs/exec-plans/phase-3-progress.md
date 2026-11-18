# Phase 3: bulk photo ingestion and AI processing

**Status:** planned. Phase 2 is still in progress ([phase-2-progress.md](phase-2-progress.md)); Phase 3 implementation starts after the Phase 2 exit.
Scope and acceptance criteria are in [phase-delivery-plan.md](phase-delivery-plan.md#phase-3-bulk-photo-ingestion-and-ai-processing).

`status: planned` means not started. `status: implemented` never means reviewed, merged or approved.

## Owner decisions (nabilazahraa, 18 November 2026)
- **Phase 3 exit is a working product:** a live end-to-end demo on a dev AWS stack (P3-022).
- **AWS stack built alongside the app** (P3-002, in slices with P3-004, P3-005 and P3-009). Deployment waits for recorded `production_aws` approval.
- **Face matching uses a synthetic recognizer only** (P3-015), so no `biometric_policy` approval is needed for it. Real face indexing stays disabled (AGENTS.md).
- **Participant login and personal gallery remain Phase 4.**
- **Test data:** the owner reports a dataset from consenting participants. Its consent scope, storage, retention and deletion are recorded under `real_participant_data` before use (P3-001 #22). It never enters the repository.

Proposed decisions #1–#22 are listed in [P3-001](../../tasks/P3-001.yaml) and are not yet recorded as approved.

## Backlog (build order)
| Task | Delivery | Risk | Owner-only gates |
|---|---|---|---|
| P3-000 | Planning and backlog | routine | none |
| P3-001 | Phase 3 decisions | substantive | retention_deletion, production_aws |
| P3-002 | Dev AWS stack as code, built alongside | protected | production_aws (deploy) |
| P3-003 | Migration: worker principal, narrowed grants, bib rules | protected | none |
| P3-004 | Private object storage adapter | substantive | none |
| P3-005 | Queue adapter and worker runtime | substantive | none |
| P3-006 | Upload batches, multipart sessions, ingestion window | substantive | none |
| P3-007 | Validation, checksum dedupe, usage ledger | substantive | none |
| P3-008 | Thumbnail and watermarked preview stage | substantive | none |
| P3-009 | Bib OCR, format rules, roster validation | substantive | none |
| P3-010 | Batch lifecycle and abandoned-upload cleanup | substantive | none |
| P3-011 | Match review and bib correction API | substantive | none |
| P3-012 | Photo publication and hiding API | substantive | none |
| P3-013 | Organizer progress and usage warnings API | substantive | none |
| P3-014 | Admin failed-job review and retry API | protected | none |
| P3-015 | Face indexing with a synthetic recognizer | protected | none (owner decision) |
| P3-016 | Photographer bulk upload web view | substantive | none |
| P3-017 | Organizer photo library, review and dashboard | substantive | none |
| P3-018 | Admin failed jobs web view | substantive | none |
| P3-019 | Bib benchmark on the consenting dataset | protected | real_participant_data, production_aws, retention_deletion |
| P3-020 | 10k–50k throughput measurement | substantive | none |
| P3-021 | Photo deletion | protected | retention_deletion |
| P3-022 | Phase 3 exit: live demo, evidence, contract v0.5 | substantive | production_aws |

## Critical path
P3-001 → P3-003 → P3-005 → P3-006 → P3-007 → P3-008 / P3-009 → P3-011 / P3-012 / P3-013 → P3-016 / P3-017 → P3-022.
P3-002 and P3-004 run alongside from P3-001.

## Open items
- Owner confirmation of P3-001 #1–#22; #15 needs legal review; #18/#19 need Shaheer's confirmation.
- Migration numbering follows the last merged Phase 2 migration (0006 today; P2-008 may take 0007+).
- Second independent product-scope review of this backlog.
