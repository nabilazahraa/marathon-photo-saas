# Phase 3 demo — script and results (dev AWS)

This is the Phase 3 exit demo of the photo pipeline on the restricted dev stack (account
089296488629, us-east-1). Results come from recorded hosted runs between 6 and 7 December
2026. Private evidence lives under `.storage/stage3-handover-20261206/` and is not committed.
Participant login and personal galleries are Phase 4 and are not part of this demo.

- Dashboard: `https://marathon-photo-dev-web.amplify.app`
- API: `https://avz7w6ob2i.execute-api.us-east-1.amazonaws.com`, ECS task revision 3,
  image built from main `30c2888`

## Script

| # | Step | Who | How |
|---|---|---|---|
| 1 | Organizer creates an event, imports the roster and assigns a photographer | Organizer | Dashboard: events, roster import, event staff |
| 2 | Event upload window opened | Organizer | Dashboard or API |
| 3 | Photographer uploads a batch | Photographer | Dashboard upload page; files go straight to private S3 with signed multipart uploads |
| 4 | Each completed upload queues validation; the SQS-triggered worker validates, deduplicates, makes watermarked previews and reads bibs with DetectText | System | Worker Lambda, at most 8 concurrent |
| 5 | Bib reads matched against the roster as candidates | System | Exact bib equality |
| 6 | Organizer reviews candidates with photo previews, approves or rejects, corrects bibs and searches by bib | Organizer | Dashboard match review |
| 7 | Organizer publishes photos | Organizer | Dashboard photos page |
| 8 | Failed jobs reviewed and retried | Platform admin | Dashboard Admin > Jobs |
| 9 | Photos deleted; originals and previews purged | Organizer, system | Photos page delete; cleanup Lambda every five minutes |

## Results

| Step | Result | Source |
|---|---|---|
| 1–2 | Done in Stage 1 and again for the OCR events | [Phase 3 status, 6 Dec](phase-3-current-status-2026-12-06.md); OCR approval record |
| 3–4 | Pilot: 16 worker invocations, 0 errors, 5 DetectText reads, queue and DLQ 0 | P3-STAGE3-PILOT-2026-12-06 |
| 3–4 | Throughput trial: 100/100 accepted, 0 rejected or failed, 200 previews, 576.7 s, queue and DLQ 0 | P3-STAGE3-THROUGHPUT-2026-12-06 |
| 3–6 | OCR live run on the owner's consenting photos: bib reads matched and reviewed by the owner; owner observed accurate results (not yet scored) | P3-STAGE3-OCR-2026-12-07, [P3-019](../../tasks/P3-019.yaml) |
| 6 | Bib search, kept position and optional reason verified by the owner after the PR #70 release | P3-API-REDEPLOY-PR70-2026-12-07 |
| 7 | Owner published a photo from the photos page (7 Dec 2026) | Owner statement |
| 8 | Owner saw Retry re-run a failed job; closed by owner decision | [P3-022](../../tasks/P3-022.yaml) |
| 9 | Deletion test and 100-photo bulk delete purged originals and variants; usage reversed once | [P3-021](../../tasks/P3-021.yaml) |

## Contract check

On 7 December 2026 the running API's `/openapi.json` was compared with
[OpenAPI v0.16](../api/marathon_photo_openapi_v0_16.yaml). All 67 operations marked implemented
are live, and nothing live is undocumented. The 18 documented-only operations are all marked
future-phase, and query parameters match. Three test-only and two placeholder Phase 2 stubs are
also served; they are the documented participant-auth and orders stubs, and none of them mints
sessions from client identity fields.

## Not demonstrated on the hosted stack

- Deduplicated usage from a repeated upload, and a replayed queue notification. Both are covered
  by the PostgreSQL test suite in hosted CI.
- 10k–50k scale: waived for now by owner decision ([P3-020](../../tasks/P3-020.yaml)).
- Bib benchmark score: deferred by owner decision ([P3-019](../../tasks/P3-019.yaml)).
