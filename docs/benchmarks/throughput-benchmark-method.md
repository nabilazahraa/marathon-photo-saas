# P3-020 throughput benchmark method

Code: `scripts/throughput_benchmark.py` (load driver, report and projection) and
`apps/api/tests/test_load_smoke.py` (`uv run --project apps/api pytest -q apps/api/tests -k load_smoke`).
Only synthetic images are used: noise, a gradient and a drawn index, with no people.

## Local run (built now)

The smoke test sends synthetic uploads through the real pieces of the pipeline:

- API upload completion, which writes the durable validation intent
- `PipelineWorker` with the real validation, `PreviewProcessor` and `BibOCRProcessor`
- `batch_handler`, the retry and backoff logic, and the DLQ reconcile entry point
- restricted PostgreSQL 17 LOGINs

Only the transports are synthetic: the test-only `LocalQueue`, S3 and DetectText. The
`LocalQueue` clock follows wall time, so backoff and visibility timeouts are real waits.
Its `maxReceiveCount` of 20 matches `infra/lib/messaging-stack.ts`.

**Injected failures:**

- a corrupt JPEG, which is rejected and not billed
- a byte-identical duplicate, which is not billed and whose original is removed by cleanup
- one transient S3 read failure during validation
- two transient DetectText failures
- one image whose DetectText call always fails, so its OCR job is dead-lettered by the
  worker and then reaches the DLQ handler
- a replay of every message sent

**Checked:**

- accepted, rejected and duplicate counts
- usage equals accepted photos
- two variants for each photo
- OCR candidates are never approved automatically
- replay leaves the database unchanged and makes no new provider calls
- the other tenant's data is untouched
- the report contains no object keys or ids

**Scaling the run:**

- `MARATHON_LOAD_PHOTOS` sets the number of photos (default 24).
- `MARATHON_LOAD_IMAGE_SIZE` sets the image size (default `800x533`).
- `MARATHON_LOAD_REPORT=<path>` writes the aggregate report.
- The test needs the disposable `marathon_photo_test_*` database harness.
- A local run of 10,000 photos is possible, but it measures one laptop with a single
  sequential consumer, not AWS.

**Report fields:**

- throughput in photos per minute and processing seconds
- upload completion seconds
- count, mean, p50, p95 and max per stage (`validation`, `preview`, `bib_ocr`, `cleanup`)
- `short_circuit` deliveries that reached no stage, such as lease waits, terminal replays
  and redelivered dead letters, kept separate so they do not dilute the stage means
- retry overhead
- peak queue and DLQ depth
- a downsampled queue-depth timeline

Local smoke result from 3 December 2026: 24 photos at 800×533 plus 3 fault images
processed in about 42 s, roughly 33 photos per minute on one sequential consumer.
DetectText was synthetic and took close to 0 s. These numbers only show that the harness
works. They are not a performance claim.

## Projection to 50,000 photos in 6 hours (NFR-PER-02)

`throughput_benchmark.py project` combines observed stage means with stated assumptions.
The result is always labelled `basis: extrapolated`.

    seconds_per_photo = (sum(stage means) × compute_scale + DetectText latency) × (1 + retry_overhead)
    throughput        = min(min(Lambda concurrency, DB connections) / seconds_per_photo, DetectText TPS quota)
    hours             = photos / throughput / 3600

Each photo is one validation, one preview and one bib OCR message, and makes exactly one
DetectText call. Rematches reuse stored evidence.

- The clock starts when the originals are queued, so upload time is excluded.
- The DetectText TPS quota, its latency and the Lambda concurrency are inputs. Confirm
  them in Service Quotas and from the measured AWS run.
- The current dev worker is configured with `reservedConcurrentExecutions: 2`,
  `maxConcurrency: 2` and `batchSize: 1` (`infra/lib/dev-stack.ts` on `main`; PR #54 may
  change this). Those settings fix the ceiling of any dev-account measurement.
- Production-scale validation belongs to Phase 6.

## Live AWS run (not built yet; needs approval)

Acceptance requires at least 10,000 synthetic images through the hosted pipeline. That
needs a live driver:

1. Upload through the hosted API as an assigned photographer: batches, sessions, signed
   parts, then completion.
2. Sample `ApproximateNumberOfMessagesVisible/NotVisible` on the processing queue and the
   DLQ, plus Lambda duration, concurrency, errors and throttles, from CloudWatch.
3. Inject faults with a few corrupt and duplicate files and a controlled replay.
4. Write the same report schema with `environment` set to `aws-dev`.

**Before building or running it:**

- the reviewed runtime (PR #54) is merged and deployed
- worker activation is approved
- Shaheer and the owner have agreed the budget, run limits and cleanup
- the owner has recorded `production_aws` approval

The live run must use synthetic images only, no real participant data.
