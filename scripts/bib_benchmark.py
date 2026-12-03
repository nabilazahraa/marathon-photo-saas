"""P3-019 bib recognition benchmark harness (aggregate output only).

Scores the existing bib pipeline (recognition_image -> DetectText -> event rules ->
active roster) against a labeled manifest. It does not add a model or touch the
database, queue or storage. Run with the API environment from the repository root:

  uv run --project apps/api python scripts/bib_benchmark.py \
      --manifest /private/path/manifest.json --dataset-root /private/path/images \
      --responses /private/path/responses --output docs/benchmarks/run.json

Providers:
  --responses DIR   offline: score saved DetectText responses (<image id>.json).
  --live            calls Rekognition DetectText once per image. It needs
                    --approval-record and --region. Only run it after the owner has
                    recorded real_participant_data, production_aws and
                    retention_deletion approval (tasks/P3-019.yaml).

The manifest, images and responses must be outside the repository. The report
contains counts and ratios only: no bibs, image ids, paths, OCR text or URLs.
Methodology: docs/benchmarks/bib-ocr-benchmark-method.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from marathon_api.worker.bib_ocr import BibRules, recognition_image
from marathon_api.worker.recognition import (
    Detection,
    RecognitionError,
    RekognitionRecognition,
    parse_detections,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "marathon-photo/bib-benchmark/v1"
MAX_IMAGES = 5000
MAX_MANIFEST_BYTES = 20 * 1024 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_IMAGE_FILE_BYTES = 50 * 1024 * 1024  # validate_original's own limit
MAX_PRICE_PER_1000 = Decimal(1000)
_APPROVAL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._:/#-]{0,199}")
_REGION = re.compile(r"[a-z]{2}(-[a-z]+)+-[0-9]")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
DISCLAIMER = (
    "Benchmark candidate for the D-03 sign-off, measured on this sample only. "
    "It is not an accuracy guarantee for any event."
)


class ManifestError(ValueError):
    pass


@dataclass(frozen=True, repr=False)
class Entry:
    id: str
    path: PurePosixPath
    bibs: frozenset[str]


@dataclass(frozen=True, repr=False)
class Manifest:
    rules: BibRules
    roster: frozenset[str]
    entries: tuple[Entry, ...]


def _strings(value: Any, what: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ManifestError(f"{what} must be a list of strings")
    if len(set(value)) != len(value):
        raise ManifestError(f"{what} contains duplicates")
    return list(value)


def load_manifest(data: Any) -> Manifest:
    """Validate a manifest. Errors never echo bibs, ids or paths."""
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ManifestError("manifest version must be 1")
    raw_rules = data.get("bib_rules")
    if not isinstance(raw_rules, dict) or set(raw_rules) != {
        "allowed_characters",
        "min_length",
        "max_length",
        "prefix",
    }:
        raise ManifestError("bib_rules must have exactly its four fields")
    try:
        rules = BibRules(**raw_rules)
    except TypeError:
        raise ManifestError("bib_rules is invalid") from None
    if (
        not isinstance(rules.allowed_characters, str)
        or not rules.allowed_characters
        or type(rules.min_length) is not int
        or type(rules.max_length) is not int
        or not 1 <= rules.min_length <= rules.max_length
        or not (rules.prefix is None or isinstance(rules.prefix, str))
    ):
        raise ManifestError("bib_rules is invalid")
    roster = frozenset(_strings(data.get("roster"), "roster"))
    if not all(rules.accepts(b) for b in roster):
        raise ManifestError("roster contains a bib the rules reject")
    images = data.get("images")
    if not isinstance(images, list) or not 0 < len(images) <= MAX_IMAGES:
        raise ManifestError(f"images must list 1..{MAX_IMAGES} entries")
    entries: list[Entry] = []
    seen: set[str] = set()
    paths: set[str] = set()
    for index, item in enumerate(images):
        if not isinstance(item, dict) or set(item) != {"id", "path", "bibs"}:
            raise ManifestError(f"image #{index} must have exactly id, path and bibs")
        image_id, raw_path = item["id"], item["path"]
        # Case-insensitive: ids name response files on case-insensitive filesystems.
        if (
            not isinstance(image_id, str)
            or not _ID.fullmatch(image_id)
            or image_id.casefold() in seen
        ):
            raise ManifestError(f"image #{index} id is invalid or duplicated")
        seen.add(image_id.casefold())
        if not isinstance(raw_path, str) or "\\" in raw_path or "\x00" in raw_path:
            raise ManifestError(f"image #{index} path is invalid")
        path = PurePosixPath(raw_path)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ManifestError(f"image #{index} path must stay inside the dataset root")
        if str(path).casefold() in paths:
            raise ManifestError(f"image #{index} path is duplicated")
        paths.add(str(path).casefold())
        bibs = frozenset(_strings(item["bibs"], f"image #{index} bibs"))
        if not bibs <= roster:
            raise ManifestError(f"image #{index} labels a bib that is not on the roster")
        entries.append(Entry(image_id, path, bibs))
    return Manifest(rules, roster, tuple(entries))


def select_bibs(
    detections: Iterable[Detection], rules: BibRules, roster: frozenset[str]
) -> tuple[frozenset[str], frozenset[str]]:
    """Mirror BibOCRProcessor's selection: raw DetectedText (WORD and LINE) must pass
    the event rules literally (no stripping, case folding or int conversion); one
    candidate per bib; only active roster bibs become candidates.

    Returns (rule-accepted bibs, roster candidates). Keep in step with bib_ocr.py.
    """
    accepted = frozenset(d.text for d in detections if rules.accepts(d.text))
    return accepted, accepted & roster


@dataclass
class Tally:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, predicted: frozenset[str], truth: frozenset[str]) -> None:
        self.tp += len(predicted & truth)
        self.fp += len(predicted - truth)
        self.fn += len(truth - predicted)

    def report(self) -> dict[str, Any]:
        p = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
        r = self.tp / (self.tp + self.fn) if self.tp + self.fn else None
        f1 = 2 * p * r / (p + r) if p is not None and r is not None and p + r else None
        return dict(
            true_positives=self.tp,
            false_positives=self.fp,
            false_negatives=self.fn,
            precision=None if p is None else round(p, 4),
            recall=None if r is None else round(r, 4),
            f1=None if f1 is None else round(f1, 4),
        )


@dataclass
class Result:
    images: int = 0
    scored: int = 0
    labeled: int = 0
    unlabeled: int = 0
    calls: int = 0
    errors: Counter[str] = field(default_factory=Counter)
    candidates: Tally = field(default_factory=Tally)
    accepted: Tally = field(default_factory=Tally)
    exact_images: int = 0
    images_with_fp: int = 0
    unlabeled_with_fp: int = 0
    detections: int = 0
    duplicate_detections: int = 0
    excluded_labeled_bibs: int = 0


class Provider(Protocol):
    name: str

    def detect(self, entry: Entry, image: bytes) -> tuple[Detection, ...]: ...


def _inside_repository(path: Path) -> bool:
    """True if path (after resolving symlinks) is the repository or inside it.

    Compares file identity, not spelling, so case-insensitive (APFS) paths and
    symlinks cannot slip a location inside the repository past the check.
    """
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        return True
    for candidate in (resolved, *resolved.parents):
        try:
            if candidate.exists() and os.path.samefile(candidate, ROOT):
                return True
        except OSError:
            return True
    return False


def _read_bounded(path: Path, limit: int) -> bytes:
    """Read a regular file outside the repository, refusing FIFOs, devices and oversize.

    The type and size are checked on the opened descriptor (opened non-blocking and
    without following a final symlink), so a file swapped after the path checks cannot
    hang the run or redirect the read.
    """
    if _inside_repository(path):
        raise OSError("unreadable")
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise OSError("unreadable")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            data = handle.read(limit + 1)
    finally:
        os.close(fd)
    if len(data) > limit:
        raise OSError("unreadable")
    return data


class RecordedResponses:
    """Offline provider: <dir>/<image id>.json holds a raw DetectText response."""

    name = "recorded-detect-text-responses"

    def __init__(self, directory: Path):
        self.directory = directory

    def detect(self, entry: Entry, image: bytes) -> tuple[Detection, ...]:
        try:
            raw = _read_bounded(self.directory / f"{entry.id}.json", MAX_RESPONSE_BYTES)
            response = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, RecursionError):
            raise RecognitionError() from None
        return parse_detections(response)


class LiveDetectText:
    """Existing DetectText adapter. One call per image and nothing else."""

    name = "rekognition-detect-text"

    def __init__(self, client: Any):
        self.recognition = RekognitionRecognition(client)

    def detect(self, entry: Entry, image: bytes) -> tuple[Detection, ...]:
        return self.recognition.detect(image)


def run(manifest: Manifest, dataset_root: Path, provider: Provider) -> Result:
    result = Result()
    for entry in manifest.entries:
        result.images += 1
        try:
            original = _read_bounded(dataset_root / entry.path, MAX_IMAGE_FILE_BYTES)
        except OSError:
            result.errors["image_unreadable"] += 1
            result.excluded_labeled_bibs += len(entry.bibs)
            continue
        try:
            image = recognition_image(original)
        except Exception:
            result.errors["invalid_image"] += 1
            result.excluded_labeled_bibs += len(entry.bibs)
            continue
        result.calls += 1
        try:
            detections = provider.detect(entry, image)
        except RecognitionError:
            # In the worker this photo's bibs would be missed until a retry succeeds.
            result.errors["recognition_unavailable"] += 1
            result.excluded_labeled_bibs += len(entry.bibs)
            continue
        accepted, predicted = select_bibs(detections, manifest.rules, manifest.roster)
        texts = [d.text for d in detections if manifest.rules.accepts(d.text)]
        result.detections += len(detections)
        result.duplicate_detections += len(texts) - len(set(texts))
        result.scored += 1
        result.candidates.add(predicted, entry.bibs)
        result.accepted.add(accepted, entry.bibs)
        if entry.bibs:
            result.labeled += 1
        else:
            result.unlabeled += 1
            result.unlabeled_with_fp += bool(predicted)
        result.exact_images += predicted == entry.bibs
        result.images_with_fp += bool(predicted - entry.bibs)
    return result


def _money(value: Decimal, places: str) -> str:
    return str(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def build_report(
    result: Result,
    *,
    provider: str,
    manifest_sha256: str,
    price_per_1000: Decimal | None,
    approval_record: str | None,
    generated_at: datetime,
) -> dict[str, Any]:
    cost: dict[str, Any] = dict(
        detect_text_calls=result.calls,
        calls_billed_in_this_run=result.calls if provider == LiveDetectText.name else 0,
        price_per_1000_images_usd=None,
        estimated_total_usd=None,
        estimated_per_image_usd=None,
        basis=(
            "One DetectText call per image that passes recognition_image, as in the "
            "worker (rematches reuse stored evidence). Failed calls are counted as "
            "billed, a conservative assumption. Price is an input: confirm the "
            "current regional AWS price on the run date."
        ),
    )
    if price_per_1000 is not None:
        total = price_per_1000 * result.calls / 1000
        cost.update(
            price_per_1000_images_usd=str(price_per_1000),
            estimated_total_usd=_money(total, "0.0001"),
            estimated_per_image_usd=(
                _money(total / result.images, "0.000001") if result.images else None
            ),
        )
    candidates = result.candidates.report()
    tally = result.candidates
    conservative = tally.tp + tally.fn + result.excluded_labeled_bibs
    candidates.update(
        excluded_labeled_bibs=result.excluded_labeled_bibs,
        recall_counting_excluded_as_missed=(
            round(tally.tp / conservative, 4) if conservative else None
        ),
        exact_image_rate=round(result.exact_images / result.scored, 4) if result.scored else None,
        images_with_false_positive=result.images_with_fp,
        unlabeled_images_with_false_positive=result.unlabeled_with_fp,
    )
    return dict(
        schema=SCHEMA,
        status="benchmark_candidate",
        disclaimer=DISCLAIMER,
        generated_at=generated_at.isoformat(timespec="seconds"),
        provider=provider,
        approval_record=approval_record,
        manifest_sha256=manifest_sha256,
        images=dict(
            total=result.images,
            scored=result.scored,
            labeled=result.labeled,
            unlabeled=result.unlabeled,
            excluded_errors=dict(sorted(result.errors.items())),
        ),
        roster_candidates=candidates,
        rule_accepted_before_roster=result.accepted.report(),
        detections=dict(
            text_detections=result.detections,
            duplicate_rule_accepted_detections_collapsed=result.duplicate_detections,
        ),
        cost=cost,
        method="docs/benchmarks/bib-ocr-benchmark-method.md",
    )


def _outside_repository(path: Path, what: str) -> Path:
    if _inside_repository(path):
        raise SystemExit(f"{what} must be outside the repository")
    return path.resolve()


def _output_path(path: Path) -> Path:
    """Aggregate reports may go outside the repository or to docs/benchmarks/*.json."""
    if not _inside_repository(path):
        return path.resolve()
    benchmarks = ROOT / "docs" / "benchmarks"
    resolved = path.resolve()
    if (
        resolved.suffix == ".json"
        and resolved.parent.exists()
        and os.path.samefile(resolved.parent, benchmarks)
    ):
        return resolved
    raise SystemExit("--output must be outside the repository or docs/benchmarks/*.json")


def _price(value: str) -> Decimal:
    try:
        price = Decimal(value)
    except ArithmeticError:
        raise argparse.ArgumentTypeError("must be a number") from None
    if not price.is_finite() or not 0 <= price <= MAX_PRICE_PER_1000:
        raise argparse.ArgumentTypeError(f"must be between 0 and {MAX_PRICE_PER_1000}")
    return price


def main(argv: list[str] | None = None, *, client_factory: Any = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--responses", type=Path)
    source.add_argument("--live", action="store_true")
    parser.add_argument(
        "--approval-record",
        help="reference to where the owner's approvals are recorded; not verified here",
    )
    parser.add_argument("--region")
    parser.add_argument("--price-per-1000-usd", type=_price)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    manifest_path = _outside_repository(args.manifest, "--manifest")
    dataset_root = _outside_repository(args.dataset_root, "--dataset-root")
    output = _output_path(args.output)
    if args.live and (
        not _APPROVAL.fullmatch(args.approval_record or "")
        or not _REGION.fullmatch(args.region or "")
    ):
        raise SystemExit("--live needs --approval-record (a short reference) and --region")
    responses = None if args.live else _outside_repository(args.responses, "--responses")
    # Validate the whole manifest before any provider client is created.
    try:
        raw = _read_bounded(manifest_path, MAX_MANIFEST_BYTES)
    except OSError:
        raise SystemExit("manifest rejected: not a readable file outside the repository") from None
    try:
        manifest = load_manifest(json.loads(raw))
    except ManifestError as error:
        raise SystemExit(f"manifest rejected: {error}") from None
    except (ValueError, RecursionError):
        raise SystemExit("manifest rejected: not valid JSON") from None
    if responses is not None:
        provider: Provider = RecordedResponses(responses)
    else:
        if client_factory is None:
            import boto3  # type: ignore[import-untyped]

            client_factory = boto3.client
        provider = LiveDetectText(client_factory("rekognition", region_name=args.region))
    result = run(manifest, dataset_root, provider)
    report = build_report(
        result,
        provider=provider.name,
        manifest_sha256=hashlib.sha256(raw).hexdigest(),
        price_per_1000=args.price_per_1000_usd,
        approval_record=args.approval_record if args.live else None,
        generated_at=datetime.now(UTC),
    )
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except OSError:
        raise SystemExit("--output could not be written") from None
    print(f"scored {result.scored}/{result.images} images; report written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
