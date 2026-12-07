# Phase 3 Stage 3 completion record — 7 December 2026

The project owner (nabilazahraa) confirmed that Stage 3 (hosted processing on the dev AWS
stack) is complete. This record collects what was done and where the evidence is. It does
not declare Phase 3 exit; see [P3-022](../../tasks/P3-022.yaml) for the open exit items.

Private evidence lives under `.storage/stage3-handover-20261206/` and is not committed. No
object keys, participant data, credentials or log contents are reproduced here.

## Hosted operations

| Step | Approval | Result |
|---|---|---|
| Migration 0017 and runtime deployment | P3-STAGE3-DEPLOY-2026-12-06 and earlier Stage 3 approvals | Applied; see [P3-STAGE3-PRIVATE-OPERATORS](../../tasks/P3-STAGE3-PRIVATE-OPERATORS.yaml) |
| Worker pilot | P3-STAGE3-PILOT-2026-12-06 | 16 worker invocations, 0 errors, 5 DetectText reads, queue and DLQ 0 |
| Deletion test | P3-STAGE3-CLEANUP-2026-12-06 | Delete 204, purge removed the original and both variants, usage reversed once |
| Throughput trial (100 photos) | P3-STAGE3-THROUGHPUT-2026-12-06 | PASS: 100/100 accepted, 0 rejected or failed, 200 previews, 576.7 s, queue and DLQ 0 |
| Throughput photo cleanup | P3-STAGE3-CLEANUP-2026-12-06 | 100 photos bulk-deleted and purged (four runs of 25) |
| 10k–50k measurement | — | Waived for now by owner decision ([P3-020](../../tasks/P3-020.yaml)) |
| Restore-drill RDS instance | P3-STAGE3-RESTORE-DELETE-2026-12-07 | Deleted; final snapshot `marathonphotodev-restore-20261206-final` kept |
| Cleanup schedule | Owner decision "turn on the cleanup" | Rule enabled at rate(5 minutes); first run 1 invocation, 0 errors |
| OCR live run | P3-STAGE3-OCR-2026-12-07 (real_participant_data), extended to OCR Test 2 by nabilazahraa's statement | Owner's consenting photos processed and reviewed; scoring deferred ([P3-019](../../tasks/P3-019.yaml)) |
| API redeploy for bib search | P3-API-REDEPLOY-PR70-2026-12-07 (production_aws) | Change set `stage3-api-c9902be1c898`; API task revision 3; owner verified |

## Dashboard changes shipped during Stage 3

- PR #67, #68: match review photo previews with an in-page enlarge pop-up; review page
  sized to the API admission limits ([P3-017](../../tasks/P3-017.yaml)).
- PR #69: delete selected photos and delete all photos in an event ([P3-021](../../tasks/P3-021.yaml)).
- PR #70: keep the page and scroll position after review actions, optional review reason,
  and bib search backed by a new `registrationId` match filter (OpenAPI v0.16).

## Deadlines and follow-ups

- **14 December 2026:** delete both OCR events' photos and the local dataset under the OCR
  approval, then record the deletion.
- The web uploader sends three uploads at once against a per-organization upload admission
  limit of two, which causes avoidable 503s.
- MPO photos are rejected as unsupported (87 of 1,153 in the OCR dataset).
- The branding upload returns 503.
- The HostedRuntime stack has drifted from the code; releases use the previous template
  with only the image digest changed.
- Gen3Deploy access for nabila-admin (frontend deploys currently use another profile).
- Low test gap from the PR #70 review: a foreign registration id returning no matches.
