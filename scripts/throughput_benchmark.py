"""P3-020 throughput benchmark: synthetic load driver and 50k-in-6h projection.

The driver feeds the existing worker (PipelineWorker, batch_handler, retries, DLQ
reconcile) from a queue. It adds no processing framework of its own. The local run is
apps/api/tests/test_load_smoke.py: real restricted PostgreSQL LOGINs, the test-only
LocalQueue, synthetic S3 and synthetic DetectText. Size it with MARATHON_LOAD_PHOTOS
and write its aggregate report with MARATHON_LOAD_REPORT.

Project an observed report to 50,000 originals (NFR-PER-02):

  uv run --project apps/api python scripts/throughput_benchmark.py project \
      --observed docs/benchmarks/local-load.json --lambda-concurrency 50 \
      --detect-text-tps 50 --detect-text-latency-seconds 0.6 --output projection.json

Every projection input is an assumption, so check quotas in Service Quotas first. A
live AWS load needs the hosted pipeline, an agreed budget and run limits, and the
owner's production_aws approval. Method: docs/benchmarks/throughput-benchmark-method.md.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Protocol

from PIL import Image, ImageDraw

from marathon_api.worker.contracts import Job, Outcome, ProcessingMessage
from marathon_api.worker.lambda_handler import batch_handler
from marathon_api.worker.runtime import ApplyResult

SCHEMA = "marathon-photo/throughput-benchmark/v1"
POISON = (255, 0, 255)
STAGES = ("validation", "preview", "bib_ocr")
_stage: ContextVar[str | None] = ContextVar("stage", default=None)


def synthetic_jpeg(
    index: int, *, width: int = 1600, height: int = 1067, poison: bool = False
) -> bytes:
    """Unique, photo-like synthetic JPEG: noise texture plus a drawn index. No people."""
    if not (16 <= width <= 8000 and 16 <= height <= 8000) or index < 0:
        raise ValueError("invalid_synthetic_image")
    noise = Image.effect_noise((width, height), 48)
    base = Image.linear_gradient("L").resize((width, height))
    image = Image.merge("RGB", (noise, base, Image.blend(noise, base, 0.5)))
    draw = ImageDraw.Draw(image)
    draw.rectangle((width // 3, height // 3, width // 3 + 120, height // 3 + 40), fill="white")
    draw.text((width // 3 + 8, height // 3 + 12), f"SYN {index:06d}", fill="black")
    if poison:
        draw.rectangle((0, 0, min(31, width - 1), min(31, height - 1)), fill=POISON)
    out = BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def is_poison(image: bytes) -> bool:
    """Test hook: recognise the poison marker after recognition_image re-encoding."""
    with Image.open(BytesIO(image)) as decoded:
        r, g, b = decoded.convert("RGB").getpixel((3, 3))  # type: ignore[misc]
    return bool(r > 220 and g < 40 and b > 220)


class Processor(Protocol):
    def prepare(self, job: Job) -> ApplyResult: ...


class Consumer(Protocol):
    def process(self, message: ProcessingMessage) -> Outcome: ...
    def reconcile_dead_letter(self, message: ProcessingMessage) -> Outcome: ...


class LoadQueue(Protocol):
    messages: list[Any]
    dead_letters: list[Any]

    def advance(self, seconds: float) -> None: ...
    def receive(self, limit: int = 10) -> dict[str, list[dict[str, object]]]: ...
    def settle(self, event: dict[str, Any], response: Any) -> None: ...
    def defer(self, receipt_handle: str, seconds: int) -> None: ...
    def send(self, message: ProcessingMessage) -> None: ...


class TimedProcessor:
    """Labels the stage of the message being processed; behaviour is unchanged."""

    def __init__(self, stage: str, inner: Processor):
        self.stage, self.inner = stage, inner

    def prepare(self, job: Job) -> ApplyResult:
        _stage.set(self.stage)
        return self.inner.prepare(job)


def timed_processors(processors: Mapping[str, Processor]) -> dict[str, Processor]:
    return {kind: TimedProcessor(kind, p) for kind, p in processors.items()}


@dataclass
class Recorder:
    clock: Callable[[], float] = time.monotonic
    durations: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    outcomes: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    depth: list[tuple[float, int, int]] = field(default_factory=list)
    started: float | None = None
    finished: float | None = None
    dead_letter_deliveries: int = 0
    dead_letter_reconcile_failures: int = 0

    def begin(self) -> None:
        self.started = self.clock()

    def end(self) -> None:
        self.finished = self.clock()

    def sample(self, depth: int, dead_letters: int) -> None:
        assert self.started is not None
        self.depth.append((self.clock() - self.started, depth, dead_letters))

    def elapsed(self) -> float:
        assert self.started is not None and self.finished is not None
        return self.finished - self.started


def _label_method(worker: object, name: str, stage: str) -> None:
    """Shadow PipelineWorker.validate/cleanup on this instance to label the stage.
    Behaviour is unchanged; repeated drains do not wrap twice."""
    inner = getattr(worker, name, None)
    if inner is None or getattr(inner, "_load_stage", None):
        return

    def labelled(*args: Any, **kwargs: Any) -> Any:
        _stage.set(stage)
        return inner(*args, **kwargs)

    labelled._load_stage = stage  # type: ignore[attr-defined]
    setattr(worker, name, labelled)


class TimedConsumer:
    """Times each worker.process call and attributes it to its stage. Deliveries that
    reach no stage (lease waits, terminal replays, redelivered dead letters) are
    "short_circuit", so they never dilute stage means."""

    def __init__(self, worker: Consumer, recorder: Recorder):
        self.worker, self.recorder = worker, recorder
        for name, stage in (("validate", "validation"), ("cleanup", "cleanup")):
            _label_method(worker, name, stage)

    def process(self, message: ProcessingMessage) -> Outcome:
        token = _stage.set(None)
        start = self.recorder.clock()
        try:
            outcome = self.worker.process(message)
        finally:
            stage = _stage.get() or "short_circuit"
            _stage.reset(token)
        self.recorder.durations[stage].append(self.recorder.clock() - start)
        self.recorder.outcomes[stage][outcome.state] += 1
        return outcome

    def reconcile_dead_letter(self, message: ProcessingMessage) -> Outcome:
        self.recorder.dead_letter_deliveries += 1
        return self.worker.reconcile_dead_letter(message)


def drain(
    queue: LoadQueue,
    worker: Consumer,
    recorder: Recorder,
    *,
    source_arn: str,
    batch_size: int = 10,
    max_seconds: float = 3600,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Consume until the main queue and DLQ are empty. LocalQueue's clock follows
    wall time, so retry backoff and visibility are real waits, not skipped."""
    # batch_handler is typed for Worker; TimedConsumer provides the two methods it calls.
    consumer: Any = TimedConsumer(worker, recorder)
    recorder.begin()
    last = recorder.clock()
    while True:
        now = recorder.clock()
        queue.advance(now - last)
        last = now
        if now - (recorder.started or now) > max_seconds:
            raise TimeoutError("load_drain_timeout")
        recorder.sample(len(queue.messages), len(queue.dead_letters))
        event = queue.receive(batch_size)
        # Sample again after receive: it is receive that moves exhausted messages to the DLQ.
        recorder.sample(len(queue.messages), len(queue.dead_letters))
        if event["Records"]:
            response = batch_handler(event, consumer, queue, source_arn=source_arn)
            queue.settle(event, response)
            continue
        if queue.dead_letters:
            letters, queue.dead_letters[:] = list(queue.dead_letters), []
            records = [
                dict(
                    messageId=item.message_id,
                    receiptHandle=item.receipt_handle or item.message_id,
                    body=item.body,
                    eventSource="aws:sqs",
                    eventSourceARN=source_arn,
                )
                for item in letters
            ]
            response = batch_handler(
                {"Records": records},
                consumer,
                queue,
                source_arn=source_arn,
                dead_letter=True,
            )
            recorder.dead_letter_reconcile_failures += len(response["batchItemFailures"])
            continue
        if not queue.messages:
            break
        wait = min(item.visible_at for item in queue.messages) - queue_now(queue)
        sleep(max(0.05, min(wait, 5.0)))
    recorder.sample(0, 0)
    recorder.end()


def queue_now(queue: LoadQueue) -> float:
    return float(getattr(queue, "now", 0.0))


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return dict(count=0)
    ordered = sorted(values)

    def pct(p: float) -> float:
        return round(ordered[min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1)], 4)

    return dict(
        count=len(values),
        mean_seconds=round(statistics.fmean(values), 4),
        p50_seconds=pct(0.5),
        p95_seconds=pct(0.95),
        max_seconds=round(ordered[-1], 4),
    )


def summarize(
    recorder: Recorder,
    *,
    photos_submitted: int,
    outcomes: Mapping[str, int],
    image_size: tuple[int, int],
    upload_seconds: float,
    injected: Mapping[str, int],
    environment: str,
) -> dict[str, Any]:
    """Aggregate report. Synthetic counts and timings only; no keys, ids or bytes."""
    elapsed = recorder.elapsed()
    processed = int(outcomes.get("fully_processed", 0))
    messages = sum(len(v) for v in recorder.durations.values())
    work = sum(sum(v) for v in recorder.durations.values())
    retries = sum(c["retry"] for c in recorder.outcomes.values())
    step = max(1, len(recorder.depth) // 200)
    timeline = recorder.depth[::step]
    if recorder.depth and timeline[-1] != recorder.depth[-1]:
        timeline.append(recorder.depth[-1])
    return dict(
        schema=SCHEMA,
        basis="observed",
        environment=environment,
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        photos_submitted=photos_submitted,
        image_size=list(image_size),
        injected_failures=dict(injected),
        outcomes=dict(outcomes),
        upload_completion_seconds=round(upload_seconds, 3),
        processing_seconds=round(elapsed, 3),
        # Wall time includes backoff waits and the dead-letter tail of injected failures;
        # work time is the sum of worker.process durations on the single consumer.
        wall_throughput_photos_per_minute=(round(processed / elapsed * 60, 2) if elapsed else None),
        stage_work_seconds=round(work, 3),
        work_throughput_photos_per_minute=round(processed / work * 60, 2) if work else None,
        messages_processed=messages,
        retry_outcomes=retries,
        retry_overhead=round(retries / messages, 4) if messages else 0.0,
        dead_letter_deliveries=recorder.dead_letter_deliveries,
        dead_letter_reconcile_failures=recorder.dead_letter_reconcile_failures,
        peak_queue_depth=max((d for _, d, _ in recorder.depth), default=0),
        peak_dead_letter_depth=max((d for _, _, d in recorder.depth), default=0),
        stages={
            stage: {
                **_stats(recorder.durations.get(stage, [])),
                "outcomes": dict(recorder.outcomes.get(stage, {})),
            }
            for stage in (*STAGES, "cleanup", "short_circuit")
        },
        queue_depth_timeline=[
            dict(t=round(t, 2), depth=d, dead_letters=dl) for t, d, dl in timeline
        ],
    )


def project(
    stage_seconds: Mapping[str, float],
    *,
    lambda_concurrency: int,
    detect_text_tps: float,
    detect_text_latency_seconds: float,
    photos: int = 50_000,
    target_hours: float = 6.0,
    db_connections: int | None = None,
    compute_scale: float = 1.0,
    retry_overhead: float = 0.0,
) -> dict[str, Any]:
    """Steady-state capacity model. Each photo is one validation, one preview and one
    bib_ocr message, and makes exactly one DetectText call. Throughput is the lower of
    worker capacity (concurrency / seconds per photo) and the DetectText TPS quota."""
    missing = [s for s in STAGES if s not in stage_seconds]
    if missing:
        raise ValueError("missing stage timings: " + ",".join(missing))
    if any(not math.isfinite(stage_seconds[s]) or stage_seconds[s] < 0 for s in STAGES):
        raise ValueError("stage seconds must be finite and non-negative")
    numbers = [lambda_concurrency, detect_text_tps, photos, target_hours, compute_scale]
    if any(not math.isfinite(n) or n <= 0 for n in numbers) or not (
        math.isfinite(detect_text_latency_seconds) and detect_text_latency_seconds >= 0
    ):
        raise ValueError("projection inputs must be positive and finite")
    if not 0 <= retry_overhead < 10 or (db_connections is not None and db_connections <= 0):
        raise ValueError("projection inputs must be positive and finite")
    compute = sum(stage_seconds[s] for s in STAGES) * compute_scale
    per_photo = (compute + detect_text_latency_seconds) * (1 + retry_overhead)
    if per_photo <= 0:
        raise ValueError("seconds per photo must be positive")
    concurrency = min(lambda_concurrency, db_connections or lambda_concurrency)
    worker_rate = concurrency / per_photo
    rate = min(worker_rate, detect_text_tps)
    hours = photos / rate / 3600
    target_seconds = target_hours * 3600
    if detect_text_tps < worker_rate:
        bottleneck = "detect_text_tps"
    elif db_connections is not None and db_connections < lambda_concurrency:
        bottleneck = "database_connections"
    else:
        bottleneck = "worker_concurrency"
    return dict(
        schema=SCHEMA,
        basis="extrapolated",
        photos=photos,
        target_hours=target_hours,
        projected_hours=round(hours, 2),
        meets_target=hours <= target_hours,
        throughput_photos_per_second=round(rate, 3),
        bottleneck=bottleneck,
        seconds_per_photo=round(per_photo, 4),
        required_concurrency_for_target=math.ceil(photos * per_photo / target_seconds),
        required_detect_text_tps_for_target=round(photos / target_seconds, 3),
        assumptions=dict(
            stage_seconds={s: stage_seconds[s] for s in STAGES},
            compute_scale=compute_scale,
            detect_text_latency_seconds=detect_text_latency_seconds,
            lambda_concurrency=lambda_concurrency,
            db_connections=db_connections,
            detect_text_tps_quota=detect_text_tps,
            retry_overhead=retry_overhead,
            notes=[
                "Clock starts when all originals are in S3 and queued; upload time excluded.",
                "Steady state: Lambda cold starts, SQS polling ramp-up and S3 latency are "
                "folded into stage seconds only as far as the observed run included them.",
                "One DetectText call per photo; rematches reuse stored evidence.",
                "Quotas and concurrency are inputs; confirm them in Service Quotas.",
                "If stage seconds come from a run with real DetectText, set the latency "
                "input to 0 so it is not counted twice.",
                "Face indexing is excluded (biometrics disabled). Database contention under "
                "parallel consumers is not modelled.",
            ],
        ),
    )


def _stage_args(values: list[str]) -> dict[str, float]:
    result: dict[str, float] = {}
    for value in values:
        name, separator, number = value.partition("=")
        if not separator or name not in STAGES:
            raise SystemExit("--stage-seconds must be STAGE=SECONDS with a known stage")
        try:
            result[name] = float(number)
        except ValueError:
            raise SystemExit("--stage-seconds value must be a number") from None
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("project", help="project an observed run to the 50k/6h target")
    p.add_argument("--observed", type=Path, help="report from test_load_smoke")
    p.add_argument("--stage-seconds", action="append", default=[], metavar="STAGE=SECONDS")
    p.add_argument("--lambda-concurrency", type=int, required=True)
    p.add_argument("--detect-text-tps", type=float, required=True)
    p.add_argument("--detect-text-latency-seconds", type=float, required=True)
    p.add_argument("--db-connections", type=int)
    p.add_argument("--compute-scale", type=float, default=1.0)
    p.add_argument("--photos", type=int, default=50_000)
    p.add_argument("--target-hours", type=float, default=6.0)
    p.add_argument(
        "--retry-overhead",
        type=float,
        default=0.0,
        help="extra share of messages retried (default 0; fault-injected runs overstate it)",
    )
    p.add_argument(
        "--use-observed-retry-overhead",
        action="store_true",
        help="use the observed report's retry_overhead instead of --retry-overhead",
    )
    p.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    stages: dict[str, float] = {}
    retry_overhead = args.retry_overhead
    if args.use_observed_retry_overhead and not args.observed:
        raise SystemExit("--use-observed-retry-overhead needs --observed")
    if args.observed:
        try:
            observed = json.loads(args.observed.read_text("utf-8"))
            if observed.get("schema") != SCHEMA or observed.get("basis") != "observed":
                raise SystemExit("--observed is not an observed throughput report")
            stages = {
                s: float(observed["stages"][s]["mean_seconds"])
                for s in STAGES
                if observed["stages"].get(s, {}).get("count")
            }
            if args.use_observed_retry_overhead:
                retry_overhead = float(observed.get("retry_overhead", 0.0))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise SystemExit("--observed could not be read as a throughput report") from None
    stages.update(_stage_args(args.stage_seconds))
    try:
        result = project(
            stages,
            lambda_concurrency=args.lambda_concurrency,
            detect_text_tps=args.detect_text_tps,
            detect_text_latency_seconds=args.detect_text_latency_seconds,
            photos=args.photos,
            target_hours=args.target_hours,
            db_connections=args.db_connections,
            compute_scale=args.compute_scale,
            retry_overhead=retry_overhead,
        )
    except ValueError as error:
        raise SystemExit(str(error)) from None
    result["observed_source"] = str(args.observed) if args.observed else None
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text, encoding="utf-8")
        except OSError:
            raise SystemExit("--output could not be written") from None
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
